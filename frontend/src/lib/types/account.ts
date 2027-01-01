/** Accounts, profiles, sign-in, devices, and the Admin page. */
/** The local AI's models (Admin page, backend/app/llm/models_store.py). */
export interface AiModel {
  key: string;
  /** Taken from its file name. */
  name: string;
  /** Null while it is still being worked out (a file put in the folder by hand). */
  sha256: string | null;
  /** The tasks it is set for on the Admin page. */
  tasks: string[];
  size: number;
  /** Where it runs: the processor or the graphics chip. Null while it is being added. */
  runs_on: 'cpu' | 'gpu' | null;
  here: boolean;
  file: string;
  busy: 'download' | 'upload' | null;
  done: number;
  error: string | null;
}

export interface AiModels {
  /** The AI runtime is installed: without it, no model can run. */
  runtime: boolean;
  models: AiModel[];
  /** chosen null: no model set, so the task's features are off. */
  /** same_as: a task that uses that one's model until it has its own (AI training uses Ask's). */
  tasks: { task: string; name: string; chosen: string | null; same_as?: string }[];
}

export interface UpdateStatus {
  current: string;
  latest: string | null;
  /** An installed copy with update checks on: "Check for updates" shows. */
  can_check?: boolean;
  step: 'idle' | 'downloading' | 'installing' | 'failed';
  progress: number;
  error: string | null;
}

export interface AppUser {
  username: string;
  is_active: boolean;
  db_size_bytes: number;
  has_password: boolean;
  tags: string[];
  // Opening a profile on this computer: this tab's own token (lib/tabProfile.ts).
  tab_token?: string | null;
  // Set when this tenant belongs to an Account (see lib/api.ts's account*
  // methods) - gated by that account's own login instead of its own
  // (now-unused) per-tenant password. Absent for admin and any other
  // account-less profile, which still uses has_password as before.
  account?: string | null;
  /** Set by the server - the frontend never compares usernames to "admin". */
  is_admin: boolean;
}

export interface AccountTenant {
  username: string;
  is_active: boolean;
  color?: string | null;
  color_slot?: number | null;
}

/** Settings > Most used pages; times in seconds since 1970. */
/** Speed and errors on the Admin page (backend/app/core/timings.py). */
export interface TimingRow {
  key: string;
  count: number;
  errors: number;
  refused: number;
  average_ms: number;
  typical_ms: number;
  slow_ms: number;
  max_ms: number;
  last_error: { at: number; what: string } | null;
}

export interface Timings {
  days: number;
  since: string | null;
  request: TimingRow[];
  sync: TimingRow[];
  ai: TimingRow[];
  /** What failed on each linked phone, sent over the link (backend/app/phone_link/errors.py). */
  phone?: TimingRow[];
}

export interface PageVisit {
  path: string;
  count: number;
  last: number | null;
  first: number | null;
}

export interface AccountInfo {
  username: string;
  has_password: boolean;
  tenants: AccountTenant[];
  /** How its profiles reach Google Sheets, chosen when admin made it. */
  google?: 'key' | 'signin';
  /** This computer: the tab's own login (lib/tabProfile.ts). */
  tab_token?: string | null;
}

/** One login of the account (Account settings > Signed-in devices). Times in seconds. */
export interface SignedInDevice {
  id: string;
  device: string;
  where: string;
  created: number;
  seen: number;
  current: boolean;
}

/** Account settings, signed in with Google (app/api/google_signin.py). */
export interface GoogleSignIn {
  account: string;
  configured: boolean;
  email: string | null;
  signed_in: boolean;
  without_sheet: string[];
  /** Sheets the view-only key (the phone's) can't read yet. */
  not_shared: string[];
  /** Other app accounts signed in with the same Google account: signing out ends theirs too. */
  same_google: string[];
}

/** A cost that comes once a year, spread over the months before it (app/money/yearly.py). */
export interface YearlyFund {
  key: string;
  name: string;
  amount: number;
  monthly: number;
  start: string;
  due: string;
  saved: number;
  months_left: number;
  /** target: a save-up target (app/money/yearly.py), once and not every year. */
  source: 'found' | 'added' | 'target';
}

export interface YearlyFunds {
  funds: YearlyFund[];
  monthly: number;
}

export interface SaveTargets {
  targets: YearlyFund[];
  monthly: number;
}

export interface UserStat {
  username: string;
  is_active: boolean;
  db_size_bytes: number;
  transaction_count: number;
  has_password: boolean;
  tags: string[];
  account?: string | null;
  is_admin: boolean;
}

export interface UserStats {
  total_users: number;
  total_size_bytes: number;
  total_transactions: number;
  users_with_password: number;
  users: UserStat[];
}

export type Feature =
  'transactions' | 'import' | 'conflicts' | 'compare' | 'trash' | 'settings' | 'sync_logs' | 'ai' | 'admin' | 'docs' |
  'account_view' | 'phone_inbox' | 'phone_queue' | 'recurring' | 'calendar' | 'transfers' | 'usage' | 'account_settings' | 'devices' | 'google_signin' | 'yearly';
