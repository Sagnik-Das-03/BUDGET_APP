// Each tab keeps the profile it opened, and the account it logged into
// (backend/app/security/one_login.py, TAB_HEADER and ACCOUNT_HEADER): the
// tokens ride in sessionStorage, which is per tab, and go with every /api/
// call. Without them, opening a profile or logging into another account in
// one tab moved every other tab there the next time it refetched.
import { markLoginGatePassed } from './loginGate';

const PROFILE = { key: 'budget_tracker.tabProfile', header: 'X-Profile-Token' };
const ACCOUNT = { key: 'budget_tracker.tabAccount', header: 'X-Account-Token' };
// A link opening a new tab leaves this tab's account here for it, once.
const HANDOFF = 'budget_tracker.handoff.';

type Slot = typeof PROFILE;

function store(slot: Slot, token: string | null | undefined): void {
  try {
    if (token) sessionStorage.setItem(slot.key, token);
    else sessionStorage.removeItem(slot.key);
  } catch {
    // blocked storage: the tab follows the browser's own profile and login
  }
}

function read(slot: Slot): string | null {
  try {
    return sessionStorage.getItem(slot.key);
  } catch {
    return null;
  }
}

export const setTabToken = (token: string | null | undefined) => store(PROFILE, token);

/** This tab's tokens, for a call that doesn't go through fetch (an upload with progress). */
export function tabHeaders(): [string, string][] {
  return [PROFILE, ACCOUNT].map((slot) => [slot.header, read(slot)] as [string, string | null])
    .filter((pair): pair is [string, string] => !!pair[1]);
}
export const setTabAccount = (token: string | null | undefined) => store(ACCOUNT, token);

function isApi(input: RequestInfo | URL): boolean {
  const url = new URL(input instanceof Request ? input.url : String(input), window.location.href);
  return url.origin === window.location.origin && url.pathname.startsWith('/api/');
}

const OPEN_PARAM = 'open';
const FROM_PARAM = 'from';

/** A link that opens the app in a new tab, in that profile. */
export function openInNewTabUrl(profile: string): string {
  return `/?${OPEN_PARAM}=${encodeURIComponent(profile)}`;
}

/** Just before such a link opens: leaves this tab's account login for the
 *  new tab (a new tab starts with empty sessionStorage), and says where. */
export function handOver(link: HTMLAnchorElement): void {
  const account = read(ACCOUNT);
  const url = new URL(link.href);
  url.searchParams.delete(FROM_PARAM);
  if (account) {
    const id = crypto.randomUUID();
    try {
      localStorage.setItem(HANDOFF + id, account);
      url.searchParams.set(FROM_PARAM, id);
    } catch {
      // blocked storage: the new tab uses the browser's own login
    }
  }
  link.href = url.pathname + url.search;
}

function takeOver(id: string | null): void {
  if (!id) return;
  try {
    const account = localStorage.getItem(HANDOFF + id);
    localStorage.removeItem(HANDOFF + id);
    if (account) store(ACCOUNT, account);
  } catch {
    // blocked storage: nothing was left
  }
}

/** Adds this tab's tokens to every /api/ call, then pins a fresh tab to the
 *  account and profile it shows now, or to the ones its link asked for
 *  (openInNewTabUrl). Call once, before the app renders. */
export async function startTabProfile(): Promise<void> {
  const fetchNow = window.fetch.bind(window);
  window.fetch = (input, init) => {
    const tokens = [PROFILE, ACCOUNT].map((slot) => [slot.header, read(slot)] as const).filter(([, t]) => t);
    if (!tokens.length || !isApi(input)) return fetchNow(input, init);
    const headers = new Headers(init?.headers ?? (input instanceof Request ? input.headers : undefined));
    for (const [header, token] of tokens) headers.set(header, token!);
    return fetchNow(input, { ...init, headers });
  };
  const url = new URL(window.location.href);
  const wanted = url.searchParams.get(OPEN_PARAM);
  takeOver(url.searchParams.get(FROM_PARAM));
  if (wanted || url.searchParams.has(FROM_PARAM)) {
    url.searchParams.delete(OPEN_PARAM);
    url.searchParams.delete(FROM_PARAM);
    window.history.replaceState(null, '', url.pathname + url.search + url.hash);
  }
  if (!read(ACCOUNT)) {
    try {
      const res = await window.fetch('/api/account/tab');
      if (res.ok) store(ACCOUNT, (await res.json()).token);
    } catch {
      // not logged in, or the server isn't up yet: the browser's login counts
    }
  }
  if (wanted) {
    try {
      const res = await window.fetch(`/api/users/${encodeURIComponent(wanted)}/activate`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}',
      });
      if (res.ok) {
        store(PROFILE, (await res.json()).tab_token);
        // Opened with the login of the tab it came from: no login screen again.
        markLoginGatePassed();
        return;
      }
    } catch {
      // fall through: the tab shows the profile open here, the switcher can open it
    }
  }
  if (read(PROFILE)) return;
  try {
    const res = await window.fetch('/api/users/tab');
    if (res.ok) store(PROFILE, (await res.json()).token);
  } catch {
    // server not up yet: the tab follows the open profile until it opens one
  }
}
