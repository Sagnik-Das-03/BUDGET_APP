/**
 * The demo on the project's website (built with `--mode demo`): the real pages,
 * answered from recorded data instead of a server.
 *
 * scripts/record_demo.py drives the app on a throwaway copy with made-up data
 * and saves each answer the pages asked for (public/demo-api.json at build
 * time). Here, fetch answers /api/ from that file, and the clock is stopped at
 * the moment it was recorded, so "this month" always matches the data.
 * Transactions can be added, edited, deleted and brought back from the Trash,
 * in this page only, until it is reloaded: the Transactions page shows it, the
 * Dashboard's figures stay as recorded. Any other change says this is a demo.
 */
import { setNumbersShown } from '../lib/numbers';
import type { Feature, Transaction, TrashedTransaction } from '../lib/types';

interface Recording {
  recorded_at: string;
  /** "GET /api/transactions?month=12&year=2026" → the answer's status and JSON body. */
  answers: Record<string, { status: number; body: unknown }>;
}

const READ_ONLY = 'This is a demo with made-up data: only transactions can be changed here, until you reload. Download the app to try the rest.';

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

/** What a handler can use: the page's own copy of the transactions, kept until it's reloaded. */
export interface DemoState {
  rows: Map<string, Transaction>;
  trash: Map<string, TrashedTransaction>;
  primary: string;
  today: () => Date;
  nextId: () => string;
}

/** One change the demo can make in the page: a method, the address it answers, what it does. */
interface Handler {
  method: 'GET' | 'POST' | 'PUT' | 'DELETE';
  path: RegExp;
  run: (s: DemoState, req: { url: URL; body: unknown; match: RegExpMatchArray }) => Answer;
}

const ok = (body: unknown): Answer => ({ status: 200, body });
const notFound: Answer = { status: 404, body: { detail: 'Not found.' } };
const ids = (body: unknown) => ((body as { transaction_ids?: string[] })?.transaction_ids ?? []);
const newestFirst = (a: Transaction, b: Transaction) => (a.date < b.date ? 1 : a.date > b.date ? -1 : 0);
const ID = '(?!bulk$|trash$|days$|frequent$|recurring_income$)([^/]+)';  // a transaction, not one of the fixed addresses

/** A row as the server would save it: from what the form sent, over what it was. */
function put(s: DemoState, row: Record<string, unknown>, before?: Transaction): Transaction {
  const now = s.today().toISOString();
  const date = String(row.date ?? before?.date);
  const t = {
    ...(before ?? { transaction_id: s.nextId(), source: 'app', created_at: now, notes: null }),
    date, description: String(row.description ?? before?.description ?? ''),
    amount: Number(row.amount ?? before?.amount), category: String(row.category ?? before?.category ?? ''),
    transaction_type: (row.transaction_type ?? before?.transaction_type) === 'Income' ? 'Income' : 'Expense',
    account: String(row.account || s.primary), period_key: date.slice(0, 7), sync_status: 'pending', updated_at: now,
  } as Transaction;
  s.rows.set(t.transaction_id, t);
  return t;
}
function toTrash(s: DemoState, id: string) {
  const t = s.rows.get(id);
  if (!t) return false;
  s.rows.delete(id);
  s.trash.set(id, { ...t, deleted_at: s.today().toISOString(), can_permanently_delete: true });
  return true;
}
function restore(s: DemoState, id: string) {
  const t = s.trash.get(id);
  if (!t) return false;
  s.trash.delete(id);
  const { deleted_at: _d, can_permanently_delete: _c, ...row } = t;
  s.rows.set(id, row);
  return true;
}

/**
 * The changes each feature can make in the demo, under its name in
 * backend/app/core/features.yaml. Only those with `demo: edit` there are used,
 * and a test checks that every `edit` has handlers here and nothing else does.
 * Anything without a handler gets the recorded answer, or "this is a demo".
 */
export const HANDLERS: Partial<Record<Feature, Handler[]>> = {
  transactions: [
    // Filtered here, so any search, filter or month works (the recording has every row once).
    { method: 'GET', path: /^\/api\/transactions$/, run: (s, { url }) => ok([...s.rows.values()].filter((t) => matches(t, url.searchParams)).sort(newestFirst)) },
    { method: 'POST', path: /^\/api\/transactions$/, run: (s, { body }) => ok(put(s, body as Record<string, unknown>)) },
    { method: 'POST', path: /^\/api\/transactions\/bulk$/, run: (s, { body }) => ok(((body as { transactions?: Record<string, unknown>[] })?.transactions ?? []).map((r) => put(s, r))) },
    { method: 'PUT', path: new RegExp(`^/api/transactions/${ID}$`), run: (s, { body, match }) => {
      const before = s.rows.get(decodeURIComponent(match[1]));
      return before ? ok(put(s, body as Record<string, unknown>, before)) : notFound;
    } },
    { method: 'DELETE', path: new RegExp(`^/api/transactions/${ID}$`), run: (s, { match }) => (toTrash(s, decodeURIComponent(match[1])) ? ok({ deleted: match[1] }) : notFound) },
    { method: 'POST', path: /^\/api\/transactions\/bulk_delete$/, run: (s, { body }) => ok({ deleted_count: ids(body).filter((i) => toTrash(s, i)).length }) },
  ],
  trash: [
    { method: 'GET', path: /^\/api\/transactions\/trash$/, run: (s) => ok([...s.trash.values()].reverse()) },
    { method: 'POST', path: new RegExp(`^/api/transactions/${ID}/restore$`), run: (s, { match }) => {
      const id = decodeURIComponent(match[1]);
      return restore(s, id) ? ok(s.rows.get(id)) : notFound;
    } },
    { method: 'POST', path: /^\/api\/transactions\/bulk_restore$/, run: (s, { body }) => ok({ restored_count: ids(body).filter((i) => restore(s, i)).length }) },
    { method: 'DELETE', path: new RegExp(`^/api/transactions/${ID}/permanent$`), run: (s, { match }) => (s.trash.delete(decodeURIComponent(match[1])) ? ok({ deleted: match[1] }) : notFound) },
    { method: 'POST', path: /^\/api\/transactions\/bulk_permanent_delete$/, run: (s, { body }) => {
      const gone = ids(body).filter((i) => s.trash.delete(i)).length;
      return ok({ deleted: gone, blocked: 0, not_found: ids(body).length - gone });
    } },
  ],
};

/** The demo's answers, with the handlers of each feature features.yaml lets it change. */
export function demoServer(rec: Recording, today: () => Date) {
  const capabilities = rec.answers['GET /api/capabilities']?.body as { demo_edit?: Feature[] } | undefined;
  const accounts = (rec.answers['GET /api/accounts']?.body ?? []) as { name: string; is_default?: boolean }[];
  const recorded = (rec.answers['GET /api/transactions']?.body ?? []) as Transaction[];
  let next = 1;
  const state: DemoState = {
    rows: new Map(recorded.map((t) => [t.transaction_id, t])),
    trash: new Map(),
    primary: accounts.find((a) => a.is_default)?.name ?? accounts[0]?.name ?? 'Primary',
    today,
    nextId: () => `TXN-DEMO-${String(next++).padStart(6, '0')}`,
  };
  const live = (capabilities?.demo_edit ?? []).flatMap((f) => HANDLERS[f] ?? []);

  return (method: string, url: URL, body: unknown): Answer => {
    const m = method.toUpperCase();
    for (const h of live) {
      const match = h.method === m ? url.pathname.match(h.path) : null;
      if (match) return h.run(state, { url, body, match });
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
  const bar = document.createElement('aside');
  bar.setAttribute('aria-label', 'About this demo');
  bar.style.cssText = 'position:fixed;right:16px;bottom:16px;z-index:60;padding:6px 14px;border-radius:999px;'
    + 'background:#0d652d;color:#fff;font:500 13px system-ui,sans-serif;box-shadow:0 2px 8px rgba(0,0,0,.25);white-space:nowrap';
  const site = import.meta.env.BASE_URL.replace(/demo\/?$/, '');
  bar.innerHTML = `Demo with made-up data: your changes last until you reload · <a href="${site}" style="color:#fff;text-decoration:underline">Download the app</a>`;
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
