// Each tab keeps the profile it opened (backend/app/security/one_login.py,
// TAB_HEADER): the token rides in sessionStorage, which is per tab, and goes
// with every /api/ call. Without it, opening a profile in one tab moved every
// other tab there the next time it refetched.
const KEY = 'budget_tracker.tabProfile';
const HEADER = 'X-Profile-Token';

export function setTabToken(token: string | null | undefined): void {
  try {
    if (token) sessionStorage.setItem(KEY, token);
    else sessionStorage.removeItem(KEY);
  } catch {
    // blocked storage: the tab follows the profile open on this computer
  }
}

function tabToken(): string | null {
  try {
    return sessionStorage.getItem(KEY);
  } catch {
    return null;
  }
}

function isApi(input: RequestInfo | URL): boolean {
  const url = new URL(input instanceof Request ? input.url : String(input), window.location.href);
  return url.origin === window.location.origin && url.pathname.startsWith('/api/');
}

const OPEN_PARAM = 'open';

/** A link that opens the app in a new tab, in that profile. */
export function openInNewTabUrl(profile: string): string {
  return `/?${OPEN_PARAM}=${encodeURIComponent(profile)}`;
}

/** Adds this tab's token to every /api/ call, then pins a fresh tab to the
 *  profile it shows now, or to the one its link asked for (openInNewTabUrl).
 *  Call once, before the app renders. */
export async function startTabProfile(): Promise<void> {
  const fetchNow = window.fetch.bind(window);
  window.fetch = (input, init) => {
    const token = tabToken();
    if (!token || !isApi(input)) return fetchNow(input, init);
    const headers = new Headers(init?.headers ?? (input instanceof Request ? input.headers : undefined));
    headers.set(HEADER, token);
    return fetchNow(input, { ...init, headers });
  };
  const url = new URL(window.location.href);
  const wanted = url.searchParams.get(OPEN_PARAM);
  if (wanted) {
    url.searchParams.delete(OPEN_PARAM);
    window.history.replaceState(null, '', url.pathname + url.search + url.hash);
    try {
      const res = await fetchNow(`/api/users/${encodeURIComponent(wanted)}/activate`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}',
      });
      if (res.ok) {
        setTabToken((await res.json()).tab_token);
        return;
      }
    } catch {
      // fall through: the tab shows the profile open here, the switcher can open it
    }
  }
  if (tabToken()) return;
  try {
    const res = await fetchNow('/api/users/tab');
    if (res.ok) setTabToken((await res.json()).token);
  } catch {
    // server not up yet: the tab follows the open profile until it opens one
  }
}
