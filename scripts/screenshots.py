"""Screenshots of the app for the README and pull requests, taken from a
throwaway copy with made-up data, never from the app you use.

    python scripts/screenshots.py <out folder> [page ...]
    python scripts/screenshots.py <out folder> --compare <git ref>
    add --phone for a phone's width (390 px), --dark for dark mode,
    --a11y to also check each page for accessibility problems (axe-core),
    --ai-model=<a .litertlm file> to give the copy that model for Ask: the chat
    page then shows a real answer (none is built in: you name the file)

Needs Playwright (backend/requirements-dev.txt) and Chrome. Pages: dashboard,
transactions, recurring, chat, import, settings, account, training and admin
(all of them if none are named).

--compare is what a pull request's check runs. It takes the pages the change
can show on (pages_for below), first from this checkout, then from <ref> (its
own copy, built in a temp folder), compares them pixel by pixel (compare) and
keeps only the pages that look different: <out>/<page>.png after,
<out>/before/<page>.png before, and <out>/comment.md for the pull request.

The guards are code, not good intentions (tests/test_screenshots_guard.py):
- the data folder is a NEW empty folder this script makes in the system's
  temp folder: never backend/data, never a folder that already has anything;
- its own copy of the app on its own port, never 8000 (the app you use);
- no Google settings reach it: no .env, and every GOOGLE_*/SHEET variable
  is left out of its environment;
- the only account is `demo`, made here with a random one-time password,
  with one profile of made-up data; before every screenshot the app is asked
  again, and anything else (another account, a logged-in user other than
  demo, a profile open other than those two) stops the run;
- the Admin page is shown from this copy's own `admin` profile, which a new
  copy starts with; it is given a random one-time password first;
- a fresh browser with no cookies or sign-ins of yours.
"""
from contextlib import contextmanager
import base64
import json
import os
import re
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from http.cookiejar import CookieJar
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
REAL_HOME = BACKEND  # where the app you use keeps data/ and .env
# The installed app's own (scripts/copy_data_out.py puts the data there): never used either.
INSTALLED_HOME = Path(os.environ["LOCALAPPDATA"]) / "BudgetTracker" if os.environ.get("LOCALAPPDATA") else None
REAL_PORT = 8000
PORT = 8765
ACCOUNT = "demo"
PROFILE = "Household"
ADMIN = "admin"  # every new copy has this profile (backend/app/security/user_registry.py)
# name: (address, profile it is shown from, its file in frontend/src/pages)
PAGES = {
    "dashboard": ("/", PROFILE, "Dashboard.tsx"),
    "transactions": ("/transactions", PROFILE, "Transactions.tsx"),
    "recurring": ("/recurring", PROFILE, "Recurring.tsx"),
    "chat": ("/chat", PROFILE, "Chat.tsx"),
    "import": ("/import", PROFILE, "Import.tsx"),
    "settings": ("/settings", PROFILE, "Settings.tsx"),
    "account": ("/account", PROFILE, "AccountView.tsx"),
    "account_settings": ("/account-settings", PROFILE, "AccountSettings.tsx"),
    "training": ("/training", PROFILE, "Training.tsx"),
    "admin": ("/admin", ADMIN, "Admin.tsx"),
}
FULL_PAGE = {"account", "account_settings", "admin", "chat"}  # their lower cards matter too
CHAT_QUESTION = "How much did I spend in the last 3 months?"  # asked when the copy has an AI model
LEFT_OUT = ("GOOGLE", "SHEET", "SPREADSHEET", "BUDGET_TRACKER_HOME", "APP_PORT", "AUTH_", "FEATURES_")


class Refused(RuntimeError):
    """A guard said no: nothing was started or nothing more is shown."""


def pages_for(changed: list[str], root: Path = ROOT) -> list[str]:
    """The pages a change can be seen on, from the files it changes:
    - a page's own file: that page;
    - a component: the pages whose file imports it; one no page imports
      directly (used by another component, say) counts for all of them;
    - anything else in frontend/ (lib, styles, App.tsx, packages) or this
      script or its workflow: all of them;
    - nothing in frontend/: none.
    shortcut: follows a component one step only, not through the components
    that import it; when unsure it takes every page, never fewer."""
    pick: set[str] = set()
    by_file = {f: name for name, (_, _, f) in PAGES.items()}
    for path in changed:
        path = path.replace("\\", "/")
        if path in ("scripts/screenshots.py", ".github/workflows/pr-screenshots.yml"):
            return list(PAGES)
        if not path.startswith("frontend/"):
            continue
        if path.startswith("frontend/src/pages/"):
            name = by_file.get(path.rsplit("/", 1)[1])
            if name:
                pick.add(name)
            continue  # a page not in PAGES has no picture
        m = re.fullmatch(r"frontend/src/components/(?!ui/)(.+)\.tsx", path)
        users = [name for name, (_, _, f) in PAGES.items()
                 if m and re.search(rf"components/{re.escape(m[1])}['\"]",
                                    (root / "frontend/src/pages" / f).read_text(encoding="utf-8"))]
        if not users:
            return list(PAGES)
        pick.update(users)
    return [name for name in PAGES if name in pick]


def changed_since(ref: str) -> list[str]:
    out = subprocess.run(["git", "diff", "--name-only", f"{ref}...HEAD"], cwd=ROOT,
                         capture_output=True, text=True, check=True).stdout
    return out.split()


def version_label(root: Path = ROOT) -> str:
    """The label next to the app's name, as frontend/vite.config.ts makes it."""
    try:
        tag = subprocess.run(["git", "describe", "--tags", "--match", "v*"], cwd=root,
                             capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return ""
    return re.sub(r"-(\d+)-g[0-9a-f]+$", r"+\1", tag)


# Below this many differing pixels two pictures count as the same: the same
# build on the same data draws the same pixels, so this only absorbs a stray one.
SAME_BELOW = 100


CELL = 32  # changed pixels this close together share one box
MARK = (230, 0, 126)  # the boxes' colour: no part of the app uses it


# The pictures are compared and drawn on in a browser page (Chrome, as the
# pictures themselves are taken): no picture library needed.
_LOAD = """const load = async (data) => { const i = new Image(); i.src = 'data:image/png;base64,' + data; await i.decode(); return i; };
const canvas = (w, h) => { const c = document.createElement('canvas'); c.width = w; c.height = h; return [c, c.getContext('2d')]; };
const png = (c) => c.toDataURL('image/png').split(',')[1];"""
_browser = None


def _page():
    """An empty page of a browser kept for this run's pictures."""
    global _browser
    if _browser is None:
        import atexit
        from playwright.sync_api import sync_playwright
        p = sync_playwright().start()
        _browser = (p, p.chromium.launch(channel="chrome", headless=True))
        atexit.register(close_browser)
    return _browser[1].new_page()


def close_browser() -> None:
    """Once done with pictures: until then its event loop holds this thread,
    and nothing else here could run one."""
    global _browser
    if _browser is not None:
        p, browser = _browser
        _browser = None
        browser.close()
        p.stop()


def _in_browser(script: str, *pictures: Path, args=None):
    """Runs `script` (the body of an async function of `pictures`, as Image
    objects, and `args`). If it returns {"png": ...}, that is saved over the
    first picture."""
    page = _page()
    try:
        data = [base64.b64encode(p.read_bytes()).decode() for p in pictures]
        out = page.evaluate(f"async ([data, args]) => {{ {_LOAD}\n const pics = await Promise.all(data.map(load));\n {script} }}",
                            [data, args])
    finally:
        page.close()
    if isinstance(out, dict) and "png" in out:
        pictures[0].write_bytes(base64.b64decode(out["png"]))
    return out


def changed_boxes(before: Path, after: Path) -> list[tuple[int, int, int, int]] | None:
    """Where the two pictures differ, as boxes; [] when they look the same,
    None when one is missing. A full-page picture that grew or shrank is
    padded with its own background first: what moved down counts as changed."""
    if not before.exists() or not after.exists():
        return None
    found = _in_browser("""
        const [cell, limit] = args, w = Math.max(...pics.map(p => p.width)), h = Math.max(...pics.map(p => p.height));
        const [a, b] = pics.map(p => {
            const [c, x] = canvas(w, h);
            x.drawImage(p, 0, 0);
            const [r, g, bl] = x.getImageData(p.width - 1, p.height - 1, 1, 1).data;
            x.fillStyle = `rgb(${r},${g},${bl})`;
            x.fillRect(p.width, 0, w - p.width, h);
            x.fillRect(0, p.height, p.width, h - p.height);
            return x.getImageData(0, 0, w, h).data;
        });
        let count = 0; const cells = new Map();
        for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
            const i = (y * w + x) * 4;
            // As grey, the way the eye weighs the three colours.
            const grey = (Math.abs(a[i] - b[i]) * 299 + Math.abs(a[i + 1] - b[i + 1]) * 587 + Math.abs(a[i + 2] - b[i + 2]) * 114) / 1000;
            if (grey <= limit) continue;
            count++;
            const key = Math.floor(x / cell) + ',' + Math.floor(y / cell), box = cells.get(key);
            if (!box) cells.set(key, [x, y, x + 1, y + 1]);
            else { box[0] = Math.min(box[0], x); box[1] = Math.min(box[1], y); box[2] = Math.max(box[2], x + 1); box[3] = Math.max(box[3], y + 1); }
        }
        return {count, cells: [...cells].map(([k, box]) => [...k.split(',').map(Number), ...box])};
    """, before, after, args=[CELL, 24])
    if found["count"] < SAME_BELOW:
        return []
    hot = {(c[0], c[1]): tuple(c[2:]) for c in found["cells"]}
    boxes = []
    while hot:  # cells touching (or one cell apart) make one area
        first = next(iter(hot))
        todo, area = [first], [hot.pop(first)]
        while todo:
            x, y = todo.pop()
            for near in [(x + dx, y + dy) for dx in range(-2, 3) for dy in range(-2, 3)]:
                if near in hot:
                    area.append(hot.pop(near))
                    todo.append(near)
        boxes.append((min(b[0] for b in area), min(b[1] for b in area), max(b[2] for b in area), max(b[3] for b in area)))
    return sorted(boxes, key=lambda b: (b[1], b[0]))


def title(picture: Path, text: str) -> None:
    """A strip above the picture saying where it is from: added after the
    comparison, and above the page, so it covers nothing."""
    _in_browser("""
        const [p] = pics, [c, x] = canvas(p.width, p.height + 40);
        x.fillStyle = 'rgb(32,33,36)'; x.fillRect(0, 0, c.width, 40);
        x.drawImage(p, 0, 40);
        x.fillStyle = 'white'; x.font = '20px sans-serif'; x.textBaseline = 'top';
        x.fillText(args, 16, 9);
        return {png: png(c)};
    """, picture, args=text)


def pixel(picture: Path, x: int, y: int) -> tuple[int, int, int]:
    """One pixel's colour (for the tests)."""
    return tuple(_in_browser("""
        const [p] = pics, [c, ctx] = canvas(p.width, p.height);
        ctx.drawImage(p, 0, 0);
        return [...ctx.getImageData(args[0], args[1], 1, 1).data.slice(0, 3)];
    """, picture, args=[x, y]))


def size(picture: Path) -> tuple[int, int]:
    return tuple(_in_browser("return [pics[0].width, pics[0].height];", picture))


def where(ref: str | None = None) -> str:
    """'master (abc1234)': the branch, and the commit it was at. In a pull
    request's check GitHub names the branches (GITHUB_BASE_REF, GITHUB_HEAD_REF)."""
    name = os.environ.get("GITHUB_BASE_REF" if ref else "GITHUB_HEAD_REF") or ref
    if not name:
        name = subprocess.run(["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=ROOT,
                              capture_output=True, text=True).stdout.strip()
    sha = os.environ.get("PR_HEAD_SHA", "") if not ref else ""
    sha = sha or subprocess.run(["git", "rev-parse", f"{ref or 'HEAD'}^{{commit}}"], cwd=ROOT,
                                capture_output=True, text=True).stdout.strip()
    return f"{name} ({sha[:7]})" if sha else name


def compare(before: Path, after: Path) -> bool:
    """True when the two pictures look different (or can't be compared)."""
    return changed_boxes(before, after) != []


def mark(picture: Path, boxes: list[tuple[int, int, int, int]]) -> None:
    """Draws a box around each changed area, a little outside it."""
    _in_browser("""
        const [p] = pics, [c, x] = canvas(p.width, p.height), [boxes, colour] = args;
        x.drawImage(p, 0, 0);
        x.strokeStyle = `rgb(${colour})`; x.lineWidth = 3;
        for (const [l, t, r, b] of boxes) {
            // 3 pixels wide, on whole pixels: from just outside the change, in.
            const left = Math.max(l - 6, 0), top = Math.max(t - 6, 0);
            const right = Math.min(r + 6, p.width - 1), bottom = Math.min(b + 6, p.height - 1);
            x.strokeRect(left + 1.5, top + 1.5, right - left - 2, bottom - top - 2);
        }
        return {png: png(c)};
    """, picture, args=[[list(b) for b in boxes], ",".join(map(str, MARK))])


def comment(changed: list[str], new: list[str], same: list[str], before_ok: bool) -> str:
    """The pull request's comment; RAW/ stands for where the pictures end up."""
    lines = ["Screenshots of this change (demo data, throwaway copy).", ""]
    if not before_ok:
        lines += ["master couldn't be shown here, so there's nothing to compare: these are the pages the change can show on.", ""]
    elif not changed and not new:
        lines += ["No page looks different from master."]
    for name in changed:
        # One above the other: side by side, each is too narrow to read.
        lines += [f"**{name}**", "", "Before (master):", "", f"![{name} before](RAW/before/{name}.png)", "",
                  "After (this pull request):", "", f"![{name} after](RAW/{name}.png)", ""]
    if changed:
        lines += ["Boxes mark what changed.", ""]
    for name in new:
        lines += [f"**{name}**" + (" (new page)" if before_ok else ""), "", f"![{name}](RAW/{name}.png)", ""]
    if same:
        lines += [f"Looks the same as on master: {', '.join(same)}."]
    return "\n".join(lines).rstrip() + "\n"


def check_home(home: Path) -> None:
    home = home.resolve()
    temp = Path(tempfile.gettempdir()).resolve()
    for real in (REAL_HOME, INSTALLED_HOME):
        if real and (home == real.resolve() or real.resolve() in home.parents or home in real.resolve().parents):
            raise Refused(f"{home} is the real app's folder.")
    if temp not in home.parents:
        raise Refused(f"{home} isn't inside the temp folder {temp}.")
    if home.exists() and any(home.iterdir()):
        raise Refused(f"{home} already holds files: only a new, empty folder is used.")


def check_port(port: int) -> None:
    if port == REAL_PORT:
        raise Refused(f"Port {REAL_PORT} is the app you use.")
    with socket.socket() as s:
        if s.connect_ex(("127.0.0.1", port)) == 0:
            raise Refused(f"Something already answers on port {port}: not ours, so not used.")


def clean_env(home: Path, port: int) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(LEFT_OUT)}
    env.update(BUDGET_TRACKER_HOME=str(home), APP_PORT=str(port), PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1")
    return env


def check_only_demo(accounts: list[str], logged_in: str | None, profile: str | None = PROFILE) -> None:
    if set(accounts) != {ACCOUNT}:
        raise Refused(f"Accounts other than {ACCOUNT} are here: {sorted(set(accounts) - {ACCOUNT})}.")
    if logged_in != ACCOUNT:
        raise Refused(f"Logged in as {logged_in!r}, not {ACCOUNT}.")
    if profile not in (PROFILE, ADMIN):
        raise Refused(f"Profile {profile!r} is open, not {PROFILE} or {ADMIN}.")


class Api:
    """Talks to the throwaway copy only: the port is fixed at the start."""

    def __init__(self, port: int):
        self.base = f"http://127.0.0.1:{port}"
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CookieJar()))

    def call(self, method: str, path: str, body: dict | None = None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.base + path, data=data, method=method, headers={"Content-Type": "application/json"})
        try:
            with self.opener.open(req, timeout=30) as r:
                return json.loads(r.read() or b"null")
        except urllib.error.HTTPError as e:
            raise RuntimeError(f"{method} {path}: {e.code} {e.read().decode(errors='replace')[:300]}") from None

    def wait(self, seconds: int = 60) -> None:
        end = time.time() + seconds
        while time.time() < end:
            try:
                self.call("GET", "/api/account")
                return
            except OSError:
                time.sleep(0.5)
        raise RuntimeError("The throwaway copy didn't start.")

    def check(self) -> None:
        accounts = [a["username"] for a in self.call("GET", "/api/account")]
        try:
            me = self.call("GET", "/api/account/me")["username"]
        except OSError:
            me = None
        active = [u["username"] for u in self.call("GET", "/api/users") if u.get("is_active")]
        check_only_demo(accounts, me, active[0] if len(active) == 1 else None)


PHONE = {"width": 390, "height": 844}
# What sticks out past a phone's screen, outside anything that scrolls sideways:
# the whole page then gets wider and the browser lays it out too wide.
WIDER_THAN_THE_SCREEN = """() => {
  const out = [], w = document.documentElement.clientWidth;
  for (const el of document.querySelectorAll('body *')) {
    const r = el.getBoundingClientRect();
    if (r.right <= w + 1 || r.width === 0) continue;
    let p = el.parentElement, scrolls = false;
    while (p) { const s = getComputedStyle(p); if (/auto|scroll|hidden/.test(s.overflowX)) { scrolls = true; break; } p = p.parentElement; }
    if (scrolls) continue;
    const kids = [...el.children].some(c => c.getBoundingClientRect().right > w + 1);
    if (!kids) out.push(`${el.tagName.toLowerCase()}.${[...el.classList].slice(0, 4).join('.')} (${Math.round(r.right)}px)`);
  }
  return out.slice(0, 8);
}"""
DESKTOP = {"width": 1400, "height": 900}


def _model_key(file_name: str) -> str:
    """As backend/app/llm/models_store.py key_for names a model's folder."""
    return re.sub(r"[^a-z0-9]+", "_", Path(file_name).stem.lower()).strip("_")[:60] or "model"


@contextmanager
def throwaway(server_python: Path, app: Path = ROOT, platform: str | None = None, ai_model: Path | None = None):
    """A copy of the app with its own new temp folder, its own port, no Google
    settings and made-up data in the demo account only; gone afterwards.
    Gives its Api and the two passwords, made now and never stored.
    `platform`: which column of features.yaml it follows (the desktop's if None).
    `ai_model`: a model file, copied into the copy's own models folder and
    chosen for Ask; the file itself is only read."""
    home = Path(tempfile.mkdtemp(prefix="budget-screenshots-"))
    check_home(home)
    check_port(PORT)
    env = clean_env(home, PORT) | ({"FEATURES_PLATFORM": platform} if platform else {})
    key = None
    if ai_model is not None:
        if not ai_model.is_file() or ai_model.suffix != ".litertlm":
            raise Refused(f"Not a .litertlm model file: {ai_model}")
        key = _model_key(ai_model.name)
        folder = home / "models" / key
        folder.mkdir(parents=True)
        shutil.copy2(ai_model, folder / ai_model.name)  # a copy: nothing here can touch the file named
        env["LITE_LLM_MODELS_DIR"] = str(home / "models")
    server = subprocess.Popen([str(server_python), "-m", "app"], cwd=app / "backend", env=env,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        api = Api(PORT)
        api.wait()
        password = secrets.token_urlsafe(16)  # made now, used once, never stored
        api.call("POST", "/api/account", {"username": ACCOUNT})
        api.call("POST", f"/api/account/{ACCOUNT}/set_password", {"new_password": password})
        api.call("POST", "/api/account/login", {"username": ACCOUNT, "password": password})
        api.call("POST", f"/api/account/{ACCOUNT}/tenants", {"username": PROFILE, "seed_demo_data": True})
        admin_password = secrets.token_urlsafe(16)  # the same: made now, used once
        api.call("POST", f"/api/users/{ADMIN}/set_password", {"new_password": admin_password})
        if key:  # models are chosen by the admin profile (backend/app/api/llm.py)
            api.call("POST", f"/api/users/{ADMIN}/activate", {"password": admin_password})
            for task in ("query_parse", "summarize"):
                api.call("PUT", f"/api/llm/tasks/{task}", {"model": key})
        api.call("POST", f"/api/users/{PROFILE}/activate", {})
        api.check()
        yield api, password, admin_password
    finally:
        server.terminate()
        try:
            server.wait(timeout=15)
        except subprocess.TimeoutExpired:
            server.kill()
        shutil.rmtree(home, ignore_errors=True)


def accessibility(page) -> list[str]:
    """What axe-core (frontend's dev packages) finds wrong in the page as shown."""
    page.add_script_tag(path=str(ROOT / "frontend" / "node_modules" / "axe-core" / "axe.min.js"))
    found = page.evaluate("axe.run(document, {resultTypes: ['violations']}).then(r => r.violations)")
    return [f"[{v['impact']}] {v['id']}: {v['help']} - {', '.join(str(n['target'][0]) for n in v['nodes'][:3])}"
            for v in found]


def run(out: Path, pages: list[str], server_python: Path, app: Path = ROOT, label: str | None = None,
        phone: bool = False, dark: bool = False, problems: list[str] | None = None,
        ai_model: Path | None = None) -> list[Path]:
    """Pictures of `pages` from the app in `app` (this checkout, or the one
    --compare builds); `label` replaces the version label so both match.
    With `problems`, each page's accessibility problems are added to it."""
    from playwright.sync_api import sync_playwright  # only needed here

    saved = []
    with throwaway(server_python, app, ai_model=ai_model) as (api, password, admin_password):
        out.mkdir(parents=True, exist_ok=True)
        with sync_playwright() as p:
            browser = p.chromium.launch(channel="chrome", headless=True)
            context = browser.new_context(viewport=PHONE if phone else DESKTOP, device_scale_factor=1,
                                          color_scheme="dark" if dark else "light", is_mobile=phone, has_touch=phone,
                                          bypass_csp=problems is not None)  # to add axe-core to the page
            page = context.new_page()
            # Errors in the page (a script or style the browser refused, say) are printed.
            page.on("console", lambda m: m.type == "error" and print(f"page error: {m.text}", file=sys.stderr))
            page.on("pageerror", lambda e: print(f"page error: {e}", file=sys.stderr))
            # The browser's own login cookie and profile, in this fresh browser only.
            context.request.post(f"{api.base}/api/account/login", data={"username": ACCOUNT, "password": password})
            page.add_init_script("sessionStorage.setItem('budget_tracker.loginGatePassed', '1');"
                                 # Amounts shown: they're all made up (frontend/src/lib/numbers.ts).
                                 "localStorage.setItem('shared:numbers.shown', 'true')")
            shown_as = None
            for name in pages:
                address, profile, _ = PAGES[name]
                if profile != shown_as:
                    body = {"password": admin_password} if profile == ADMIN else {}
                    reply = context.request.post(f"{api.base}/api/users/{profile}/activate", data=body)
                    if not reply.ok:
                        raise RuntimeError(f"Opening {profile}: {reply.status} {reply.text()[:300]}")
                    if page.url.startswith(api.base):
                        # The tab keeps the profile it first saw (frontend/src/lib/tabProfile.ts):
                        # forgotten, it takes the one just opened.
                        page.evaluate("sessionStorage.removeItem('budget_tracker.tabProfile')")
                    shown_as = profile
                api.check()  # before every picture
                page.goto(api.base + address, wait_until="networkidle")
                page.wait_for_timeout(1500)  # charts animate in
                if name == "chat" and ai_model is not None:
                    page.get_by_label("Your question").fill(CHAT_QUESTION)
                    page.get_by_role("button", name="Ask", exact=True).click(timeout=120_000)  # once the model is loaded
                    page.get_by_text("Answered in").first.wait_for(timeout=180_000)
                    page.wait_for_timeout(1000)
                if label is not None:  # "v1.62" on master, "v1.62+3" here: not a change to show
                    page.evaluate("""label => { for (const el of document.querySelectorAll('body *'))
                        if (!el.children.length && /^v\\d+\\.\\d+(\\+\\d+)?$/.test(el.textContent.trim())) el.textContent = label; }""", label)
                if phone:
                    for wide in page.evaluate(WIDER_THAN_THE_SCREEN):
                        print(f"{name}: wider than a phone: {wide}", file=sys.stderr)
                if problems is not None:
                    problems += [f"{name}: {p}" for p in accessibility(page)]
                path = out / f"{name}.png"
                page.screenshot(path=str(path), full_page=name in FULL_PAGE)
                saved.append(path)
            browser.close()
    return saved


def build_at(ref: str, folder: Path) -> Path:
    """`ref` checked out in its own folder (a git worktree), its pages built."""
    subprocess.run(["git", "worktree", "add", "-q", "--detach", str(folder), ref], cwd=ROOT, check=True)
    npm = shutil.which("npm") or "npm"
    subprocess.run([npm, "ci", "--no-audit", "--no-fund"], cwd=folder / "frontend", check=True, stdout=subprocess.DEVNULL)
    subprocess.run([npm, "exec", "--", "vite", "build"], cwd=folder / "frontend", check=True, stdout=subprocess.DEVNULL)
    return folder


def compare_with(ref: str, out: Path, server_python: Path) -> None:
    pages = pages_for(changed_since(ref))
    if not pages:
        print("No page shows this change: no pictures needed.")
        return
    label = version_label()
    run(out, pages, server_python, label=label)
    other = Path(tempfile.mkdtemp(prefix="budget-screenshots-base-")) / "app"
    before_ok = True
    try:
        run(out / "before", pages, server_python, app=build_at(ref, other), label=label)
    except (subprocess.CalledProcessError, RuntimeError) as e:
        print(f"{ref} couldn't be shown: {e}", file=sys.stderr)
        before_ok = False
    finally:
        subprocess.run(["git", "worktree", "remove", "--force", str(other)], cwd=ROOT, capture_output=True)
        shutil.rmtree(other.parent, ignore_errors=True)
    changed, new, same = [], [], []
    for name in pages:
        before, after = out / "before" / f"{name}.png", out / f"{name}.png"
        if not before_ok or not before.exists():
            new.append(name)
        elif (boxes := changed_boxes(before, after)) != []:
            changed.append(name)
            for picture in (before, after):
                mark(picture, boxes or [])
            title(before, f"Before: {where(ref)}")
        else:
            same.append(name)
            before.unlink()
            after.unlink()
    for name in changed + new:
        title(out / f"{name}.png", f"After: {where()}")
    close_browser()
    (out / "comment.md").write_text(comment(changed, new, same, before_ok), encoding="utf-8")
    print(f"Different: {changed + new or 'none'}; the same: {same or 'none'}")


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    venv = BACKEND / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if sys.argv[2:3] == ["--compare"] and len(sys.argv) == 4:
        try:
            compare_with(sys.argv[3], Path(sys.argv[1]), venv)
        except Refused as e:
            print(f"Refused: {e}")
            return 1
        return 0
    flags = {"--phone", "--dark", "--a11y"}
    model = next((a.split("=", 1)[1] for a in sys.argv[2:] if a.startswith("--ai-model=")), None)
    pages = [a for a in sys.argv[2:] if a not in flags and not a.startswith("--ai-model=")] or list(PAGES)
    unknown = [p for p in pages if p not in PAGES]
    if unknown:
        print(f"Unknown page(s): {', '.join(unknown)}. Known: {', '.join(PAGES)}")
        return 2
    problems = [] if "--a11y" in sys.argv else None
    try:
        for path in run(Path(sys.argv[1]), pages, venv, phone="--phone" in sys.argv, dark="--dark" in sys.argv,
                        problems=problems, ai_model=Path(model) if model else None):
            print(path)
    except Refused as e:
        print(f"Refused: {e}")
        return 1
    for problem in problems or []:
        print(problem)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
