// What the Transactions page and its pieces share: the rows being typed in,
// the row being edited, the filters sent to the server and the totals line.
import { todayValue } from './dates';
import type { Category, Transaction, ViewFilters } from './types';

export const SYNC_VARIANT: Record<string, 'default' | 'secondary' | 'destructive' | 'outline'> = {
  synced: 'default', pending: 'secondary', conflict: 'destructive', error: 'destructive',
};

/** A Select can't hold '', so "nothing chosen" is this. */
export const ANY = '__any__';
export const PAGE_SIZE_OPTIONS = [25, 50, 100];

const _now = new Date();
// Plain, non-zero-padded strings - matching what the Year input / month
// <Select> produce, not lib/dates.ts's thisMonthValue() "YYYY-MM" format.
export const CURRENT_YEAR = String(_now.getFullYear());
export const CURRENT_MONTH = String(_now.getMonth() + 1);

let nextRowId = 1;
export interface NewRow {
  id: number;
  date: string;
  description: string;
  amount: string;
  transaction_type: string;
  category: string;
  account: string;
  suggestion?: string;
  suggestionDurationSec?: number;
  categoryTouched?: boolean;
  amountTouched?: boolean;
  /** Quick add didn't know the words, so the model is asked meanwhile. */
  categoryThinking?: boolean;
}
export function emptyRow(): NewRow {
  return {
    id: nextRowId++, date: todayValue(), description: '', amount: '',
    transaction_type: 'Expense', category: '', account: '',  // blank = the default account (server decides)
  };
}

export interface EditDraft {
  date: string;
  description: string;
  amount: string;
  transaction_type: string;
  category: string;
  account: string;
}
export function toUpdate(draft: EditDraft) {
  return {
    date: draft.date, description: draft.description, amount: parseFloat(draft.amount),
    transaction_type: draft.transaction_type, category: draft.category, account: draft.account || null,
  };
}

export function draftFromTransaction(t: Transaction): EditDraft {
  return {
    date: t.date, description: t.description, amount: String(t.amount),
    transaction_type: t.transaction_type, category: t.category, account: t.account,
  };
}

export function buildQueryParams(f: ViewFilters) {
  return {
    year: f.year || undefined, month: f.month || undefined,
    category: f.category.length ? f.category : undefined, category_exclude: f.categoryExclude,
    account: f.account.length ? f.account : undefined, account_exclude: f.accountExclude,
    type: f.type || undefined, search: f.search || undefined,
    amount_min: f.amountMin || undefined, amount_max: f.amountMax || undefined,
  };
}

export type Totals = ReturnType<typeof computeTotals>;

// Same split as the dashboard: a category in the Investments group (SIP, FD,
// RD, ...) is Investments; any other category whose group isn't spending
// (Savings, or a custom set-aside group) is Savings. Categories in a spending
// group, or not loaded yet, count as expenses.
export function computeTotals(rows: Transaction[], cats: Map<string, Category>, investmentGroupId: number | undefined) {
  let income = 0;
  let expenses = 0;
  let savings = 0;
  let investments = 0;
  let movedIn = 0;
  let movedOut = 0;
  for (const t of rows) {
    const c = cats.get(t.category);
    if (c?.is_transfer) {  // money moved between your own profiles: its own line
      if (t.transaction_type === 'Income') movedIn += t.amount; else movedOut += t.amount;
      continue;
    }
    if (t.transaction_type === 'Income' && c?.refunds) expenses -= t.amount;  // a refund, as the server counts it
    else if (t.transaction_type === 'Income') income += t.amount;
    else if (c && !c.counts_as_expense && c.group_id === investmentGroupId) investments += t.amount;
    else if (c && !c.counts_as_expense) savings += t.amount;
    else expenses += t.amount;
  }
  return { count: rows.length, income, expenses, savings, investments, movedIn, movedOut, net: income - expenses - savings - investments };
}
