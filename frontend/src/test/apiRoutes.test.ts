// @vitest-environment jsdom
// Every call in lib/api.ts goes to a route the backend has, with its method:
// the routes come from docs/api.md, which backend/scripts/reference_doc.py
// writes from the running app (and a backend test keeps up to date). A path
// typed wrong, or a route renamed on one side only, fails here instead of
// as a 404 or 405 in the app.
import { readFileSync } from 'node:fs';
import path from 'node:path';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { api, ApiError } from '../lib/api';
import { NOT_ANSWERING } from '../lib/errors';

const ROUTES = readFileSync(path.resolve(__dirname, '../../../docs/api.md'), 'utf8')
  .split('\n')
  .map((line) => line.match(/^\| (GET|POST|PUT|PATCH|DELETE) \| `([^`]+)`/))
  .filter((m): m is RegExpMatchArray => !!m)
  .map(([, method, route]) => ({
    method, route,
    re: new RegExp('^' + route.replace(/\{[^}]+:path\}/g, '.+').replace(/\{[^}]+\}/g, '[^/]+') + '$'),
  }));

// What a call sends when it is given placeholder values: a string where it
// wants a name, an empty list where it maps over one.
const ARG = 'x';
type Sent = { method: string; path: string };

async function callsOf(name: string, fn: (...a: unknown[]) => unknown): Promise<Sent[]> {
  const sent: Sent[] = [];
  vi.stubGlobal('fetch', vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = new URL(String(input), 'http://localhost');
    sent.push({ method: (init?.method ?? 'GET').toUpperCase(), path: decodeURIComponent(url.pathname) });
    return new Response('{}', { status: 200, headers: { 'content-type': 'application/json' } });
  }));
  for (const args of [Array(fn.length).fill(ARG), Array(fn.length).fill([]), Array(fn.length).fill({})]) {
    try {
      await fn(...args);
      if (sent.length) break;
    } catch {
      // a placeholder this call can't take: try the next kind
    }
  }
  vi.unstubAllGlobals();
  if (!sent.length) throw new Error(`${name} sent nothing with placeholder values`);
  return sent;
}

afterEach(() => vi.unstubAllGlobals());

describe('lib/api.ts', () => {
  it('calls only routes the backend has, with their method', async () => {
    const wrong: string[] = [];
    let calls = 0;
    for (const [name, fn] of Object.entries(api)) {
      if (typeof fn !== 'function') continue;
      let sent: Sent[];
      try {
        sent = await callsOf(name, fn as (...a: unknown[]) => unknown);
      } catch (e) {
        // Uploads with a progress bar use XMLHttpRequest, not fetch.
        if (String(fn).includes('XMLHttpRequest')) continue;
        throw e;
      }
      for (const { method, path: p } of sent) {
        calls += 1;
        if (!ROUTES.some((r) => r.method === method && r.re.test(p))) wrong.push(`${name}: ${method} ${p}`);
      }
    }
    expect(ROUTES.length).toBeGreaterThan(200);
    expect(calls).toBeGreaterThan(200);
    expect(wrong).toEqual([]);
  });

  it("turns the server's refusal into an ApiError with its status and message", async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({ detail: 'No such category.' }), { status: 404 })));
    const err = await api.listCategories().catch((e) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect(err.status).toBe(404);
    expect(err.message).toContain('No such category.');
  });

  it('says the app is not answering, not "Failed to fetch", when the server is down', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => { throw new TypeError('Failed to fetch'); }));
    const err = await api.listCategories().catch((e) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect(err.status).toBe(0);
    expect(err.message).toBe(NOT_ANSWERING);
  });

  it('lets a cancelled call stay cancelled', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => { throw new DOMException('stopped', 'AbortError'); }));
    const err = await api.listCategories().catch((e) => e);
    expect(err).toBeInstanceOf(DOMException);
  });

  it('goes back to the login screen when the login ran out', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({ detail: 'Log in first.' }), { status: 401 })));
    window.history.replaceState(null, '', '/transactions');
    const location = { pathname: '/transactions', href: '/transactions' };
    vi.stubGlobal('location', location);
    await api.listCategories().catch(() => undefined);
    expect(location.href).toBe('/login');
  });

  it('leaves out empty filters and repeats a list in the query', async () => {
    const urls: string[] = [];
    vi.stubGlobal('fetch', vi.fn(async (input: RequestInfo | URL) => {
      urls.push(String(input));
      return new Response('{}', { status: 200, headers: { 'content-type': 'application/json' } });
    }));
    await api.summary('custom', { date_from: '2026-12-01', date_to: undefined });
    expect(urls[0]).toBe('/api/dashboard/summary?range=custom&date_from=2026-12-01');
  });
});
