/** Transactions, bank accounts and balances, transfers, the bin, saved views. */
export interface Account {
  id: number;
  name: string;
  account_type: string;
  is_active: boolean;
  /** Where a transaction with no account goes - found by flag, not by name. */
  is_default: boolean;
}

/** Each tracked account now and at each month's end (the last point is today). */
export interface BalancesView {
  accounts: { account: string; balance: number; checked: { date: string; balance: number }; checks: number }[];
  total: number | null;
  series: { account: string; points: { date: string; month: string; balance: number }[] }[];
}

/** A balance typed in, and how far the app's own figure was from it. */
export interface BalanceRecorded {
  account: string;
  date: string;
  balance: number;
  expected: number | null;
  off: number | null;
  since: string | null;
}

/** Spending at one merchant (the words of its descriptions) in a period. */
export interface Merchant {
  /** What its rows are grouped by: the words of their descriptions. */
  key: string;
  merchant: string;
  total: number;
  visits: number;
  average: number;
  share: number;
  category: string;
  last: string;
}

export interface SplitPart {
  category: string;
  amount: number;
}

/** This month's spending far above what that merchant (or category) usually costs. */
export interface UnusualSpend {
  transaction_id: string;
  date: string;
  description: string;
  category: string;
  amount: number;
  usual: number;
  multiple: number;
  compared_with: 'merchant' | 'category';
  seen: number;
}

export interface Transaction {
  transaction_id: string;
  date: string;
  description: string;
  /** The bank's narration shortened for lists; "" when it can't be (app/core/descriptions.py). */
  short_description?: string;
  amount: number;
  transaction_type: 'Income' | 'Expense';
  category: string;
  account: string;
  period_key: string;
  notes: string | null;
  source: string;
  sync_status: 'pending' | 'synced' | 'conflict' | 'error';
  created_at: string;
  updated_at: string;
  /** The other profile, when this is one side of a transfer. */
  transfer_profile?: string | null;
  /** When this is part of a split: the original row, which part, how many, and their total. */
  split_of?: string | null;
  split_part?: number | null;
  split_parts?: number | null;
  split_total?: number | null;
}

/** One side of a transfer, as the transfer pages show it. */
export interface TransferSide {
  transaction_id: string;
  date: string;
  description: string;
  amount: number;
  transaction_type: 'Income' | 'Expense';
  category: string;
}

export interface TransferCandidates {
  transaction: TransferSide;
  currency: string;
  /** `why`: what makes each match likely, beyond amount and date ("says \"NEFT\""). */
  profiles: { profile: string; currency: string; same_currency: boolean; matches: (TransferSide & { why: string[] })[] }[];
}

export interface TransferSuggestion {
  transaction: TransferSide;
  other_profile: string;
  other: TransferSide;
  why: string[];
}

export interface TrashedTransaction extends Transaction {
  deleted_at: string;
  can_permanently_delete: boolean;
}

export interface RecurringIncomeSuggestion {
  amount: number;
  description: string;
  category: string;
  account: string;
  last_date: string;
  occurrences: number;
}

export interface ViewFilters {
  year: string;
  month: string;
  category: string[];
  categoryExclude: boolean;
  account: string[];
  accountExclude: boolean;
  type: string;
  search: string;
  /** Missing in a view saved before there was an amount filter. */
  amountMin?: string;
  amountMax?: string;
}

export interface SavedView {
  id: number;
  name: string;
  filters: ViewFilters;
  created_at: string;
}

export interface QuickAddResult {
  date: string;
  description: string;
  amount: number;
  transaction_type: string;
  category: string;
  account: string;
}
