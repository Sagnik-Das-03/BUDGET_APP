// What a brand-new profile's server answers: nothing in it yet. A call whose
// request<...> in lib/api.ts is a list answers [], the ones named in EMPTY
// answer that (type-checked against what api.ts says they return), any
// other call {}.
import { readFileSync } from 'node:fs';
import path from 'node:path';
import type { api as Api } from '../lib/api';

type Answers = { [K in keyof typeof Api]?: (typeof Api)[K] extends (...a: never[]) => Promise<infer R> ? R : never };

const NO_CURRENCY = { code: 'INR', symbol: '₹', grouping: 'en-IN' };
export const EMPTY_ANSWERS: Answers = {
  capabilities: { read_only: false, features: {}, here: true } as unknown as Answers['capabilities'],
  listBudgets: { base: null, goals: [] },
  recurring: { items: [], occasional: [], ignored: [] },
  training: { state: { running: false } as never, categories: [], rules: [], rounds: [] },
  getUserStats: { total_users: 0, total_size_bytes: 0, total_transactions: 0, users_with_password: 0, users: [] },
  getCurrency: { ...NO_CURRENCY, options: [] },
  balances: { accounts: [], total: null, series: [] },
  envelopes: { period_key: '2026-12', base: null, days_left: 1, envelopes: [], goals_total: 0, assigned_percent: 0,
    unassigned: 0, safe_to_spend: 0, safe_per_day: 0, unplanned_spent: 0, unspent: [], unspent_total: 0 },
  trendForRange: { granularity: 'monthly', rows: [] },
  summary: { income: 0, expenses: 0, sip: 0, cash_savings: 0, net: 0, savings_rate: 0, groups: [] },
};

const source = readFileSync(path.resolve(__dirname, '../lib/api.ts'), 'utf8');
const LISTS = new Set([...source.matchAll(/\n {2}(\w+): ((?:(?!\n {2}\w+: )[\s\S])*?)request<([^>(]+)>/g)]
  .filter((m) => m[3].trim().endsWith('[]')).map((m) => m[1]));

export const EMPTY = new Proxy({} as Record<string, unknown>, {
  get: (_t, name: string) => {
    if (name.endsWith('Url')) return '';
    if (name in EMPTY_ANSWERS) return async () => structuredClone(EMPTY_ANSWERS[name as keyof Answers]);
    return async () => (LISTS.has(name) ? [] : {});
  },
});
