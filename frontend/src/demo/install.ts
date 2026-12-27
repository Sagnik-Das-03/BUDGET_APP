/**
 * The demo on the project's website (built with `--mode demo`): the real pages,
 * answered from recorded data instead of a server.
 *
 * scripts/record_demo.py drives the app on a throwaway copy with made-up data
 * and saves each answer the pages asked for (public/demo-api.json at build
 * time). Here, fetch answers /api/ from that file, and the clock is stopped at
 * the moment it was recorded, so "this month" always matches the data. Nothing
 * can change: a save says this is a demo.
 */
import { setNumbersShown } from '../lib/numbers';

interface Recording {
  recorded_at: string;
  /** "GET /api/transactions?month=12&year=2026" → the answer's status and JSON body. */
  answers: Record<string, { status: number; body: unknown }>;
}

const READ_ONLY = 'This is a demo with made-up data: nothing can be changed here. Download the app to try it for real.';

/** Query parameters decoded and in a fixed order, so the same question always
 *  has the same key: the same as key_of() in scripts/record_demo.py. */
export function keyOf(method: string, url: URL): string {
  const byCode = (a: string, b: string) => (a < b ? -1 : a > b ? 1 : 0);
  const query = [...url.searchParams.entries()]
    .sort(([a, x], [b, y]) => byCode(a, b) || byCode(x, y))
    .map(([k, v]) => `${k}=${v}`)
    .join('&');
  return `${method.toUpperCase()} ${url.pathname}${query ? `?${query}` : ''}`;
}

/** The recorded answer, or the closest one for the same path (a filter that wasn't recorded). */
export function answerFor(rec: Recording, method: string, url: URL): { status: number; body: unknown } {
  if (method.toUpperCase() !== 'GET') return { status: 403, body: { detail: READ_ONLY } };
  const exact = rec.answers[keyOf(method, url)];
  if (exact) return exact;
  const prefix = `GET ${url.pathname}`;
  const near = Object.keys(rec.answers).find((k) => k === prefix || k.startsWith(`${prefix}?`));
  return near ? rec.answers[near] : { status: 404, body: { detail: 'Not part of the demo.' } };
}

/** "Now" stays at the recording, moving on only as the page stays open. */
function stopTheClock(at: number) {
  const RealDate = Date;
  const started = RealDate.now();
  const now = () => at + (RealDate.now() - started);
  class DemoDate extends RealDate {
    constructor(...args: unknown[]) {
      if (args.length === 0) super(now());
      else super(...(args as [string]));
    }
    static now() { return now(); }
  }
  globalThis.Date = DemoDate as DateConstructor;
}

function banner() {
  const bar = document.createElement('div');
  bar.setAttribute('role', 'note');
  bar.style.cssText = 'position:fixed;right:16px;bottom:16px;z-index:60;padding:6px 14px;border-radius:999px;'
    + 'background:#0d652d;color:#fff;font:500 13px system-ui,sans-serif;box-shadow:0 2px 8px rgba(0,0,0,.25);white-space:nowrap';
  const site = import.meta.env.BASE_URL.replace(/demo\/?$/, '');
  bar.innerHTML = `Demo with made-up data · <a href="${site}" style="color:#fff;text-decoration:underline">Download the app</a>`;
  document.body.appendChild(bar);
}

export async function install() {
  const rec: Recording = await fetch(`${import.meta.env.BASE_URL}demo-api.json`).then((r) => r.json());
  stopTheClock(new Date(rec.recorded_at).getTime());
  // As if logged in, with amounts shown: there is no one to log in, and nothing private.
  sessionStorage.setItem('budget_tracker.loginGatePassed', '1');
  if (localStorage.getItem('shared:numbers.shown') === null) setNumbersShown(true);
  const realFetch = window.fetch.bind(window);
  window.fetch = async (input, init) => {
    const url = new URL(typeof input === 'string' ? input : input instanceof URL ? input.href : input.url, location.origin);
    if (!url.pathname.startsWith('/api/')) return realFetch(input, init);
    const method = init?.method ?? (input instanceof Request ? input.method : 'GET');
    const { status, body } = answerFor(rec, method, url);
    return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });
  };
  banner();
}
