// @vitest-environment jsdom
// Each tab keeps its own profile and account: the tokens go on /api/ calls
// to this app only, and a link to a new tab hands the account over once.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

let tab: typeof import('../lib/tabProfile');
const sent: { url: string; headers: Headers }[] = [];
const answers: Record<string, unknown> = {};

beforeEach(async () => {
  vi.resetModules();
  sessionStorage.clear(); localStorage.clear(); sent.length = 0;
  for (const k of Object.keys(answers)) delete answers[k];
  window.history.replaceState(null, '', '/');
  window.fetch = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    sent.push({ url, headers: new Headers(init?.headers) });
    const path = new URL(url, window.location.href).pathname;
    return path in answers ? new Response(JSON.stringify(answers[path]), { status: 200 }) : new Response('', { status: 401 });
  }) as typeof fetch;
  tab = await import('../lib/tabProfile');
});
afterEach(() => vi.restoreAllMocks());

describe('per-tab profile and account', () => {
  it('pins a fresh tab to the account and profile open now, and sends them on /api/ calls only', async () => {
    answers['/api/account/tab'] = { token: 'acct-1' };
    answers['/api/users/tab'] = { token: 'prof-1' };
    await tab.startTabProfile();
    await window.fetch('/api/transactions');
    await window.fetch('https://example.com/api/x');
    await window.fetch('/docs/versions.json');
    const [mine, other, page] = sent.slice(-3);
    expect(mine.headers.get('X-Account-Token')).toBe('acct-1');
    expect(mine.headers.get('X-Profile-Token')).toBe('prof-1');
    expect(other.headers.get('X-Account-Token')).toBeNull();
    expect(page.headers.get('X-Profile-Token')).toBeNull();
    expect(tab.tabHeaders()).toEqual([['X-Profile-Token', 'prof-1'], ['X-Account-Token', 'acct-1']]);
  });

  it('keeps what the tab already has', async () => {
    tab.setTabAccount('mine'); tab.setTabToken('my-profile');
    await tab.startTabProfile();
    expect(sent.some((s) => s.url.includes('/api/account/tab') || s.url.includes('/api/users/tab'))).toBe(false);
  });

  it('hands the account over to a new tab once, which opens the profile asked for', async () => {
    tab.setTabAccount('acct-9');
    const link = document.createElement('a');
    link.href = tab.openInNewTabUrl('Work Stuff');
    tab.handOver(link);
    const from = new URL(link.href, window.location.href).searchParams.get('from');
    expect(from).toBeTruthy();
    expect(localStorage.getItem('budget_tracker.handoff.' + from)).toBe('acct-9');

    // The new tab: empty sessionStorage, opened on that link.
    sessionStorage.clear();
    window.history.replaceState(null, '', link.href);
    answers['/api/users/Work%20Stuff/activate'] = { tab_token: 'work-token' };
    await tab.startTabProfile();
    expect(tab.tabHeaders()).toEqual([['X-Profile-Token', 'work-token'], ['X-Account-Token', 'acct-9']]);
    expect(localStorage.getItem('budget_tracker.handoff.' + from)).toBeNull();  // only once
    expect(window.location.search).toBe('');  // the address is tidied
    const activate = sent.find((s) => s.url.includes('/activate'))!;
    expect(activate.headers.get('X-Account-Token')).toBe('acct-9');
  });

  it('forgets a token set to nothing', () => {
    tab.setTabToken('p'); tab.setTabToken(null);
    expect(tab.tabHeaders()).toEqual([]);
  });
});
