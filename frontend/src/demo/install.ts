/**
 * The demo on the project's website (built with `--mode demo`): the real pages,
 * answered from recorded data instead of a server.
 *
 * scripts/record_demo.py drives the app on a throwaway copy with made-up data
 * and saves each answer the pages asked for (public/demo-api.json at build
 * time). Here, fetch answers /api/ from that file, and the clock is stopped at
 * the moment it was recorded, so "this month" always matches the data.
 * Transactions can be added and deleted again, in this page only, until it is
 * reloaded: they show in the Transactions list, not in the Dashboard's totals,
 * which are recorded. Any other change says this is a demo.
 */
import { setNumbersShown } from '../lib/numbers';
import type { Transaction } from '../lib/types';

interface Recording {
  recorded_at: string;
  /** "GET /api/transactions?month=12&year=2026" → the answer's status and JSON body. */
  answers: Record<string, { status: number; body: unknown }>;
}

const READ_ONLY = 'This is a demo with made-up data: only adding transactions works here. Download the app to try the rest.';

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

type Answer = { status: number; body: unknown };

/** The recorded answer, or the closest one for the same path (a filter that wasn't recorded). */
export function answerFor(rec: Recording, method: string, url: URL): Answer {
  if (method.toUpperCase() !== 'GET') return { status: 403, body: { detail: READ_ONLY } };
  const exact = rec.answers[keyOf(method, url)];
  if (exact) return exact;
  const prefix = `GET ${url.pathname}`;
  const near = Object.keys(rec.answers).find((k) => k === prefix || k.startsWith(`${prefix}?`));
  return near ? rec.answers[near] : { status: 404, body: { detail: 'Not part of the demo.' } };
}

/** Whether an added row belongs in a list asked for with these filters (api/transactions.py). */
export function matches(t: Transaction, q: URLSearchParams): boolean {
  const year = q.get('year'), month = q.get('month'), from = q.get('date_from'), to = q.get('date_to');
  if (year && Number(t.date.slice(0, 4)) !== Number(year)) return false;
  if (month && Number(t.date.slice(5, 7)) !== Number(month)) return false;
  if ((from && t.date < from) || (to && t.date > to)) return false;
  if (q.get('type') && q.get('type') !== t.transaction_type) return false;
  for (const [field, value] of [['category', t.category], ['account', t.account]] as const) {
    const picked = q.getAll(field);
    if (picked.length && picked.includes(value) === (q.get(`${field}_exclude`) === 'true')) return false;
  }
  const min = q.get('amount_min'), max = q.get('amount_max');
  if ((min && t.amount < Number(min)) || (max && t.amount > Number(max))) return false;
  const words = (q.get('search') ?? '').toLowerCase().split(/\s+/).filter(Boolean);
  const text = `${t.description} ${t.category} ${t.notes ?? ''}`.toLowerCase();
  return words.every((w) => text.includes(w));
}

/** The demo's answers, with the transactions added in this page on top. */
export function demoServer(rec: Recording, today: () => Date) {
  const added: Transaction[] = [];
  let next = 1;
  const accounts = (rec.answers['GET /api/accounts']?.body ?? []) as { name: string; is_default?: boolean }[];
  const primary = accounts.find((a) => a.is_default)?.name ?? accounts[0]?.name ?? 'Primary';
  const all = rec.answers['GET /api/transactions']?.body as Transaction[] | undefined;

  function add(row: Record<string, unknown>): Transaction {
    const date = String(row.date);
    const now = today().toISOString();
    const t: Transaction = {
      transaction_id: `TXN-DEMO-${String(next++).padStart(6, '0')}`,
      date, description: String(row.description ?? ''), amount: Number(row.amount),
      transaction_type: row.transaction_type === 'Income' ? 'Income' : 'Expense',
      category: String(row.category ?? ''), account: String(row.account || primary),
      period_key: date.slice(0, 7), notes: (row.notes as string | null) ?? null, source: 'app',
      sync_status: 'pending', created_at: now, updated_at: now,
    };
    added.push(t);
    return t;
  }

  return (method: string, url: URL, body: unknown): Answer => {
    const m = method.toUpperCase(), path = url.pathname;
    if (m === 'POST' && path === '/api/transactions/bulk') {
      return { status: 200, body: ((body as { transactions?: Record<string, unknown>[] })?.transactions ?? []).map(add) };
    }
    if (m === 'POST' && path === '/api/transactions') return { status: 200, body: add(body as Record<string, unknown>) };
    const own = path.match(/^\/api\/transactions\/(TXN-DEMO-\d+)$/);
    if (m === 'DELETE' && own) {
      const i = added.findIndex((t) => t.transaction_id === own[1]);
      if (i >= 0) added.splice(i, 1);
      return { status: 200, body: { deleted: own[1] } };
    }
    if (m === 'GET' && path === '/api/transactions' && all) {
      // Filtered here, so any search, filter or month works (the recording has every row once).
      const rows = [...added, ...all].filter((t) => matches(t, url.searchParams));
      rows.sort((a, b) => (a.date < b.date ? 1 : a.date > b.date ? -1 : 0));  // newest first, as the app sorts
      return { status: 200, body: rows };
    }
    return answerFor(rec, m, url);
  };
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
  bar.innerHTML = `Demo with made-up data: what you add stays until you reload · <a href="${site}" style="color:#fff;text-decoration:underline">Download the app</a>`;
  document.body.appendChild(bar);
}

export async function install() {
  const rec: Recording = await fetch(`${import.meta.env.BASE_URL}demo-api.json`).then((r) => r.json());
  stopTheClock(new Date(rec.recorded_at).getTime());
  // As if logged in, with amounts shown: there is no one to log in, and nothing private.
  sessionStorage.setItem('budget_tracker.loginGatePassed', '1');
  if (localStorage.getItem('shared:numbers.shown') === null) setNumbersShown(true);
  const answer = demoServer(rec, () => new Date());
  const realFetch = window.fetch.bind(window);
  window.fetch = async (input, init) => {
    const url = new URL(typeof input === 'string' ? input : input instanceof URL ? input.href : input.url, location.origin);
    if (!url.pathname.startsWith('/api/')) return realFetch(input, init);
    const method = init?.method ?? (input instanceof Request ? input.method : 'GET');
    let sent: unknown = null;
    try { sent = typeof init?.body === 'string' ? JSON.parse(init.body) : null; } catch { /* not JSON: nothing to add */ }
    const { status, body } = answer(method, url, sent);
    return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });
  };
  banner();
}
