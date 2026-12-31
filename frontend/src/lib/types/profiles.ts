/** The account's profiles side by side, net worth, and keeping profiles. */
import type { Currency } from './sync';

export interface ProfileFigures {
  income: number;
  expenses: number;
  /** From and to the account's other profiles: neither income nor spending. */
  moved_in: number;
  moved_out: number;
  /** What it kept: income - expenses + moved in - moved out. */
  net: number;
  /** Of income and money moved in; null when nothing came in. */
  savings_rate: number | null;
  /** Money that is still yours: Investments, Savings, and the like. */
  groups: { key: string; name: string; total: number }[];
}

export interface ProfileOverview extends ProfileFigures {
  name: string;
  /** Set on the Admin page: Salary, Savings, and the like. */
  tags: string[];
  /** The colour picked for it (lib/profileColors.ts); null for the next free one. */
  color_slot: number | null;
  /** Picked in Settings > My profiles, "#RRGGBB"; null: automatic. */
  color?: string | null;
  currency: Currency;
  top_category: { name: string; total: number } | null;
  /** The same days of the previous period. */
  before: ProfileFigures | null;
  /** What its tracked accounts hold now; null when none is tracked. */
  balance: number | null;
  /** Bank + put into investments - owed, now; null without a tracked bank account. */
  net_worth?: NetWorth | null;
}

/** What needs a look in each of an account's profiles (GET /api/account_view/attention). */
export interface AccountAttention {
  profiles: {
    name: string;
    /** Repeating payments due within soon_days, or late; soonest first. */
    repeating: { name: string; amount: number; due: string; late: boolean }[];
    /** Spending budgets of this month at 90% or more; `over`: used up. */
    budgets: { category: string; goal: number; actual: number; over: boolean }[];
    last_transaction: string | null;
    /** No transaction for longer than stale_days. */
    stale: boolean;
    /** Changes not sent to its Sheet yet. */
    waiting: number;
    sync_state: string | null;
    sync_error: string;
    synced_at: string | null;
  }[];
  /** Entries from the phone waiting for an answer, for the whole account. */
  phone_waiting: number;
  soon_days: number;
  stale_days: number;
}

export interface NetWorth {
  total: number;
  bank: number;
  /** Paid into the Investments group over all time, not what it is worth now. */
  invested: number;
  owed: number;
}

/** A loan or card, for net worth (Settings → Money owed). */
export interface Debt {
  name: string;
  /** Expense rows here (an EMI, the card's bill) pay it down between amounts typed in. */
  category: string | null;
  owed: number | null;
  checked: { date: string; owed: number } | null;
}

export type TrendMetric = 'savings_rate' | 'income' | 'expenses' | 'net' | 'net_worth';

/** One value per month and profile; null where there is none. */
export interface ProfileTrends {
  months: string[];
  series: ({ profile: string } & Record<TrendMetric, (number | null)[]>)[];
}

export interface AccountViewData {
  account: string;
  profiles: ProfileOverview[];
  trend: ProfileTrends;
  /** Money moved between the profiles in the period, largest first. */
  transfers?: TransferFlow[];
}

export interface TransferFlow {
  from: string;
  to: string;
  total: number;
  count: number;
  /** In the sending profile's currency. */
  currency: Currency;
  /** The latest few. */
  items: { date: string; description: string; amount: number }[];
  /** Total per month: {"2026-06": 1200}. */
  months: Record<string, number>;
}

/** Admin page → Wi-Fi sharing (backend/app/core/wifi_sharing.py). */
export interface WifiSharing {
  /** How it runs now. */
  on: boolean;
  /** How it will run after the next start. */
  saved: boolean;
  /** The address for another device, while it's on and this computer is on a network. */
  address: string | null;
  /** The installed app restarts itself; a copy run from the code is restarted by hand. */
  can_restart: boolean;
  /** Who can log in from another device: an account or a profile of its own needs a real password. */
  who: { name: string; kind: 'account' | 'profile'; can: boolean }[];
}

/** "Sync and close" (backend/app/api/sync.py): each profile tried, and its error, or "" when sent. */
export interface CloseResult {
  closing: boolean;
  /** conflicts: rows changed both here and in the Sheet, kept for the Conflicts page. */
  profiles: { name: string; error: string; conflicts: number }[];
}

export interface ProfileSync {
  name: string;
  /** reports_left: its transactions went both ways; its report tabs come at its next turn. */
  state: 'not_configured' | 'off' | 'idle' | 'queued' | 'syncing' | 'error' | 'reports_left';
  /** Changes not in the Sheet yet. */
  waiting: number;
  /** Null when it isn't configured. */
  spreadsheet_id: string | null;
  synced_at: string | null;
  error: string;
  /** Whose writer and reader it uses: the account's, its own, or none. */
  keys: { writer: KeyOwner; reader: KeyOwner };
  /** How its account reaches Google: a service account key, or Sign in with Google. */
  google?: 'key' | 'signin';
}

export type KeyOwner = 'account' | 'own' | null;

/** A profile in its account's trash (Account settings). */
export interface TrashedProfile { name: string; trashed_at: string }
