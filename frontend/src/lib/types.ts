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
  tasks: { task: string; name: string; chosen: string | null }[];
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

export interface Category {
  id: number;
  name: string;
  color_hex: string;
  is_active: boolean;
  counts_as_expense: boolean;
  is_essential: boolean;
  is_income: boolean;
  /** The built-in Transfer category: in no total, set only by Mark as transfer. */
  is_transfer: boolean;
  group_id: number | null;
  /** Money in under it is a refund: taken off its spending, not counted as income. */
  refunds?: boolean;
}

/** A money bucket categories belong to (Expenses, Savings, Investments, or one
 * you added in Settings). `key` is its name in KPI formulas. */
export interface CategoryGroup {
  id: number;
  key: string;
  name: string;
  color_hex: string;
  counts_as_expense: boolean;
  built_in: boolean;
  category_count: number;
}

export interface GroupTotal {
  key: string;
  name: string;
  color_hex: string;
  counts_as_expense: boolean;
  built_in: boolean;
  total: number;
  /** Categories in this group with any money this period, largest first. */
  categories: { name: string; color_hex: string; total: number }[];
}

/** `percent`: the formula is a share already, like savings / expenses. */
export type KpiFormat = 'money' | 'pct_of_income' | 'percent';

export interface KpiDefinition {
  id: number;
  name: string;
  formula: string;
  format: KpiFormat;
  description: string | null;
}

export interface KpiResult {
  value: number | null;
  error: string | null;
}

export type KpiValue = KpiDefinition & KpiResult;

export interface KpiPreview {
  is_share: boolean;
  this_month: KpiResult;
  last_month: KpiResult;
}

export interface KpiVariable {
  name: string;
  label: string;
  kind: 'total' | 'group';
  hint: string;
}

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

export interface Insight {
  insight: string;
  range: string;
}

export interface AskRow {
  date: string;
  description: string;
  amount: number;
  transaction_type: string;
  category: string;
}

export interface AskResponse {
  answer: string;
  amount: number | null;
  count: number | null;
  category: string | null;
  transaction_type: string | null;
  range: string;
  thread_id: number | null;
  duration_sec: number | null;
  rows: AskRow[];
  message_id: number | null;
  confidence: 'high' | 'medium' | 'low';
  confidence_reasons: string[];
}

export interface ChatThread {
  id: number;
  title: string;
  updated_at: string;
}

export interface ChatMessage {
  id: number;
  question: string;
  answer: string;
  duration_sec: number | null;
  feedback: 'up' | 'down' | null;
  created_at: string;
}

/** What another profile did with shared rules: words it lacked were added,
 *  words it knew kept their meaning, a category it lacks was skipped. */
export interface RulesTaken {
  added: number;
  kept: number;
  skipped: { words: string; category: string }[];
}

export interface LlmStatus {
  available: boolean;
  reason: string | null;
  models: Record<string, string>;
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

export interface TrainingWord {
  text: string;
  key: string;
  /** The category it was written for. */
  group: string;
  meant: string;
  /** What the model said when asked again, if something else. */
  other?: string | null;
  state: 'written' | 'checking' | 'known' | 'learned' | 'unsure' | 'answered';
  answer: string | null;
}

export interface TrainingState {
  running: boolean;
  /** The server's clock, in seconds, like answer_by. */
  now: number;
  elsewhere?: boolean;
  round?: number;
  rounds?: number;
  step?: 'write' | 'check' | 'weigh' | 'ask' | null;
  words?: TrainingWord[];
  log?: { at: number; text: string; good: boolean | null }[];
  answer_by?: number | null;
  error?: string | null;
}

export interface AiRule {
  id: number;
  phrase: string;
  category: string;
  color: string;
  weight: number;
  used: boolean;
  said: boolean | null;
  uses: number;
  /** For and against. */
  model: [number, number];
  transactions: [number, number];
}

export interface Training {
  state: TrainingState;
  categories: string[];
  rules: AiRule[];
  rounds: { id: number; at: string; words: number; before: number; after: number; seconds: number }[];
}

export interface SearchParseResult {
  date_from: string | null;
  date_to: string | null;
  amount_min: number | null;
  amount_max: number | null;
  used_model: boolean;
  /** Spelling slips: "zomto" was read as "zomato". */
  read_as: Record<string, string>;
  category: string[];
  category_exclude: boolean;
  account: string[];
  account_exclude: boolean;
  type: string;
  search: string;
}

export interface Totals {
  income: number;
  expenses: number;
  sip: number;
  cash_savings: number;
  net: number;
  savings_rate: number;
  groups: GroupTotal[];
  /** Money moved from and to this account's other profiles: neither income nor spending. */
  moved_in?: number;
  moved_out?: number;
}

export interface CategoryTotal {
  category: string;
  total: number;
  color: string;
}

export interface CategoryDrilldownChild {
  name: string;
  value: number;
  date: string;
  transaction_id: string;
}

export interface CategoryDrilldownNode {
  name: string;
  color: string;
  value: number;
  /** How many transactions there are; `children` can be only the largest. */
  count: number;
  children: CategoryDrilldownChild[];
}

export interface Highlights {
  top_category: CategoryTotal | null;
  transaction_count: number;
  avg_daily_spend: number;
  days: number;
  comparison: {
    income_delta_pct: number | null;
    expenses_delta_pct: number | null;
    net_delta_pct: number | null;
    net_delta_abs: number;
    previous_range: { date_from: string; date_to: string };
  } | null;
}

export interface TrendRow {
  period_key?: string;
  week_key?: string;
  day?: string;
  year?: string;
  label?: string;
  income: number;
  expenses: number;
  net: number;
}

export interface TrendForRange {
  granularity: 'daily' | 'weekly' | 'monthly' | 'yearly';
  rows: TrendRow[];
}

/** "cap" = a spending budget (over is bad); "target" = a savings/investment
 * goal (reaching it is good) - decided by the category's group. */
export type BudgetKind = 'cap' | 'target';

export interface BudgetVsActual {
  category: string;
  goal: number;
  actual: number;
  kind: BudgetKind;
}

export interface BudgetAlert {
  category: string;
  goal: number;
  actual: number;
  pct: number;
  status: 'warning' | 'critical' | 'met';
  kind: BudgetKind;
}

/** A set of envelope goals: category -> percent of the monthly budget (backend/app/dashboard/envelope_sets.py). */
export interface EnvelopeSet { name: string; goals: Record<string, number> }

export type EnvelopeSetSource = 'current' | 'spending' | 'profile' | 'saved';

/** What applying a set would do. */
export interface EnvelopeSetPreview {
  rows: { category: string; now: number | null; after: number | null; amount: number | null }[];
  /** Categories of the set this profile doesn't have: left out. */
  missing: string[];
  total_percent: number;
}

/** A monthly budget for one category from its last few full months. */
export interface BudgetSuggestion {
  category: string;
  suggested: number;
  typical: number;
  months_with_spending: number;
  months: number;
  current_goal: number | null;
}

export interface Budget {
  category: string;
  period_key: string | null;
  /** What it comes to this month. */
  goal_amount: number;
  /** Of the monthly budget; null while there isn't one (an amount goal). */
  goal_percent: number | null;
  /** A fixed amount, whatever the income: goal_percent is null. */
  fixed?: boolean;
}

/** The monthly budget: the median income of the 6 full months before. */
export interface IncomeBase {
  median: number;
  average: number;
  months: { period_key: string; income: number }[];
}

export interface BudgetList {
  /** Null until 3 of the 6 months have anything in them. */
  base: IncomeBase | null;
  goals: Budget[];
}

export interface Envelope {
  category: string;
  color: string | null;
  /** cap: spending, going over is bad. target: money set aside, reaching it is good. */
  kind: 'cap' | 'target';
  percent: number | null;
  goal: number;
  spent: number;
  left: number;
  /** What's left shared over the days left, today included; caps only. */
  per_day: number | null;
  last_month: { goal: number; spent: number; left: number } | null;
}

export interface Envelopes {
  period_key: string;
  base: IncomeBase | null;
  days_left: number;
  envelopes: Envelope[];
  goals_total: number;
  assigned_percent: number | null;
  unassigned: number | null;
  safe_to_spend: number;
  safe_per_day: number;
  /** What the spending envelopes have left together, overspent ones taken off: below 0, over in all. */
  net_left?: number;
  unplanned_spent: number;
  /** The last 12 full months: what the spending envelopes had left, and how far the others went over. */
  unspent: { period_key: string; unspent: number; over: number }[];
  unspent_total: number;
}

export interface CategoryTrend {
  category: string;
  current: number;
  previous: number;
  delta_abs: number;
  delta_pct: number | null;
}

export interface RecurringPayment {
  key: string;
  kind: 'bill' | 'set_aside' | 'income';
  name: string;
  category: string;
  amount: number;
  /** What it was before the latest payment, if a fixed price changed. */
  was: number | null;
  day: number;
  status: 'paid' | 'due' | 'missing';
  last_date: string;
  months: number;
}

/** Paid every three months or once a year: insurance, a yearly subscription. */
export interface OccasionalPayment {
  key: string;
  kind: 'bill' | 'set_aside';
  name: string;
  category: string;
  amount: number;
  every: 3 | 12;
  next_date: string;
  status: 'paid' | 'upcoming' | 'due' | 'missing';
  last_date: string;
  times: number;
}

/** Quick add's favourites: entered the same way three times or more lately. */
export interface FrequentEntry {
  description: string;
  transaction_type: string;
  category: string;
  account: string;
  amount: number;
  times: number;
}

export interface RecurringList {
  items: RecurringPayment[];
  occasional?: OccasionalPayment[];
  ignored: { key: string; name: string; amount: number }[];
}

export interface SpendingDay {
  date: string;
  spent: number;
  /** Monthly bills, not in `spent`. */
  bills: number;
  items: { name: string; category: string; amount: number; bill: boolean }[];
}

export interface SpendingDays {
  today: string;
  /** The first day anything was spent. */
  first: string;
  /** A usual day on which something is spent; null without any. */
  usual: number | null;
  usual_with_bills: number | null;
  days: SpendingDay[];
  due: { date: string; name: string; amount: number }[];
}

export type Forecast = { ready: false } | {
  ready: true;
  month: string;
  days_left: number;
  spent: number;
  bills: number;
  everyday_total: number;
  expenses: number;
  income: number;
  income_due: number;
  set_aside: number;
  set_aside_due: number;
  savings_rate: number | null;
  bills_due: { key: string; name: string; category: string; amount: number; day: number }[];
  /** In `times` of the last `checked` months it was this close. */
  accuracy: { within: number; times: number; checked: number } | null;
  /** Running totals per day: up to today, then from today to the last day. */
  line: { spent: number[]; expected: number[] };
  over_budget: { category: string; goal: number; actual: number; heading: number }[];
};

export interface CategoryVolatility {
  category: string;
  months_observed: number;
  avg_monthly: number;
  stdev: number;
  coefficient_of_variation: number;
  status: 'stable' | 'moderate' | 'volatile';
}

export interface SpendingPatternRow {
  day?: string;
  label?: string;
  total: number;
  pct: number;
}

export interface SpendingPattern {
  by_day_of_week: SpendingPatternRow[];
  by_month_third: SpendingPatternRow[];
}

export interface EssentialSplitCategory {
  category: string;
  total: number;
}

export interface EssentialSplit {
  essential: number;
  discretionary: number;
  essential_pct: number;
  discretionary_pct: number;
  essential_categories: EssentialSplitCategory[];
  discretionary_categories: EssentialSplitCategory[];
}

export interface SavingsStreak {
  current_streak_months: number;
  best_streak_months: number;
  months_observed: number;
}

export interface SpendConcentration {
  top_n: number;
  top_sum: number;
  total: number;
  pct: number;
  transaction_count: number;
}

export interface SavingsGoalProgress {
  goal: number | null;
  actual?: number;
  pct?: number;
  status?: 'met' | 'warning' | 'behind';
}

/** The daily backup to a drive (backend/app/backup.py). */
export interface BackupStatus {
  folder: string | null;
  drive_found: boolean;
  last_at: string | null;
  last_error: string;
  /** Since the last good backup; null: never. */
  days_since: number | null;
  /** Day folders on the drive, newest first. */
  kept: string[];
  keep: number;
  /** USB drives plugged in now (admin only). */
  drives?: string[];
  /** Newest first: each backup, failure, and a day skipped because the drive wasn't connected. */
  log: { at: string; result: 'ok' | 'skipped' | 'failed'; message: string }[];
  /** Backups are locked with this public key ("age1…"); the private key is never kept. */
  public_key: string | null;
  /** The private key was pasted back once: until then backups wait. */
  key_checked: boolean;
  key_made_at: string | null;
  /** Day folders on the drive from before the key: anyone with the drive can read them. */
  unlocked_days: number;
}

export interface SyncStatus {
  state: 'not_configured' | 'off' | 'idle' | 'syncing' | 'error' | 'rate_limited';
  off: boolean; // switched off for this profile: it finishes a round already running
  started_at: string | null;
  transactions_synced_at: string | null; // the rest of a cycle only redraws the Sheet's report tabs
  last_synced_at: string | null; // when the last whole cycle ended
  steps: SyncStep[]; // of the cycle running now, or the last one
  google_wait_seconds: number; // >0 while held back by Google's calls-per-minute limit
  waiting: number; // changes not sent yet
  conflicts: number;
  last_summary: Record<string, unknown> | null;
  last_error: string | null;
}

export interface SyncStep {
  key: 'pull' | 'push' | 'tidy' | 'months' | 'reports' | 'tab_order';
  state: 'waiting' | 'running' | 'done' | 'skipped' | 'failed';
  error?: string;
  done?: number; // report tabs, or rows when there are many to send
  total?: number;
  paused?: boolean;
  created?: number; // pull
  updated?: number;
  pushed?: number; // push
}

export interface SyncLogEntry {
  timestamp: string;
  level: 'info' | 'warn' | 'error';
  message: string;
}

export interface ConflictRow {
  transaction_id: string;
  app_value: {
    date: string; description: string; amount: number; transaction_type: string;
    category: string; account: string; notes: string | null;
  };
  sheet_value: {
    date: string; description: string; amount: number; transaction_type: string;
    category: string; account: string; notes: string | null; deleted?: boolean;
  } | null;
}

export type RangeKey = 'this_week' | 'this_month' | 'this_year' | 'this_fy' | 'all_time';

export interface ImportRowPreview {
  row_key: string;
  date: string;
  description: string;
  /** The bank's narration shortened for lists; "" when it can't be (app/core/descriptions.py). */
  short_description?: string;
  amount: number;
  transaction_type: 'Income' | 'Expense';
  category_guess: string;
  is_duplicate: boolean;
  duplicate_of: string | null;
  /** Why this row starts unticked though it's no duplicate, e.g. "UPI Lite top-up"; "" otherwise. */
  leave_out?: string;
}

export interface ImportPreviewResult {
  rows: ImportRowPreview[];
  skipped_rows: number;
  detected_columns: Record<string, number>;
  /** Which kind of statement (a bank's PDF, or a CSV's headings), to remember its account. */
  kind: string;
  /** The account the last statement of this kind went into. */
  account: string | null;
}

export interface ImportRowIn {
  date: string;
  description: string;
  amount: number;
  transaction_type: 'Income' | 'Expense';
  category: string;
  account: string;
}

export interface ImportCommitResult {
  created_count: number;
  transaction_ids: string[];
}

/** One row of the import being reviewed, as kept in the profile. */
export interface ImportDraftRow {
  row: ImportRowPreview;
  selected: boolean;
  category: string;
  /** The AI may still change its category. */
  guessing: boolean;
}

/** The profile's import being reviewed (backend/app/imports/drafts.py). */
export interface ImportDraft {
  id: number;
  file_name: string;
  kind: string;
  account: string | null;
  /** Where the last statement of this kind went. */
  remembered: string | null;
  skipped_rows: number;
  total_rows: number;
  created_at: string;
  /** Rows still waiting for the AI's category. */
  guessing: number;
  rows: ImportDraftRow[];
  /** Transactions the last page added, which Undo takes back. */
  can_undo: number;
}

export interface Currency {
  code: string;
  symbol: string;
  /** The locale whose digit grouping it uses: 1,00,000 or 100,000. */
  grouping: string;
}

export interface CurrencySetting extends Currency {
  options: { code: string; name: string; symbol: string }[];
}

export interface ChartPalette {
  income: string;
  expenses: string;
  net: string;
  goal: string;
  sip: string;
  cash_savings: string;
}

export interface MonthlyBreakdownRow {
  period_key: string;
  income: number;
  expenses: number;
  sip: number;
  cash_savings: number;
  /** Set aside in a group of your own (Insurance, Gold...). */
  other: number;
  net: number;
  savings_rate: number;
}

export interface SyncConfig {
  credentials_configured: boolean;
  has_own_credentials: boolean;
  credentials_client_email: string | null;
  // The key the linked phone reads this profile's Sheet with.
  reader_client_email: string | null;
  /** The account's own keys (whose email), used by every profile of it in place of their own. */
  account_keys: { writer: string | null; reader: string | null };
  // The account this profile belongs to, if any.
  account: string | null;
  // The Sheet that lists the profiles for the phone: its own two keys.
  google_spreadsheet_id: string;
  sync_interval_seconds: number;
  sync_interval_default: number;
  sync_interval_min: number;
  sheet_sort_descending: boolean;
  period_tab_sort_descending: boolean;
  // true only on the phone's server: hides every editing control.
  read_only: boolean;
  // backend/app/core/features.yaml, already resolved for the host we're talking to.
  features: Record<Feature, boolean>;
}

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

interface QueuedTransaction {
  id: string;
  profile: string;
  date: string;
  description: string;
  amount: number;
  transaction_type: 'Income' | 'Expense';
  category: string;
  account: string | null;
  notes: string | null;
  /** Money moved from `profile` to this one: accepting it makes both sides. */
  to_profile?: string;
}

/** What a phone edit can change (backend/app/phone_link/changes.py). */
export interface ChangeFields { date: string; description: string; amount: number; category: string }

/** An edit or a delete asked for on the phone; the desktop always asks first. */
export interface PhoneChange {
  kind: 'edit' | 'delete';
  transaction_id: string;
  /** The row as the phone saw it. */
  before: ChangeFields;
  /** What it should be (edits only). */
  after?: ChangeFields;
}

/** The desktop's side of the phone queue (backend/app/phone_link/desktop.py). */
/** One linked phone, and the logged-in account's place on it. */
export interface LinkedPhone {
  id: string;
  name: string;
  nearby: boolean;
  error: string;
  on_phone: boolean;
  not_on_phone: string[];
}

export interface PhoneInbox {
  /** The first linked phone's name, or '' when none is linked. */
  phone: string;
  /** Every linked phone, oldest first. */
  phones: LinkedPhone[];
  looking: boolean;
  nearby: boolean;
  error: string;
  linking: { name: string; code: string } | null;
  /** Whether the logged-in account's profiles are on the linked phone. */
  on_phone: boolean;
  /** Its profiles the phone doesn't have yet (they go at the next link). */
  not_on_phone: string[];
  /** After an unlink: whether the phone heard it (if not, it keeps its profiles until unlinked there). */
  phone_told?: boolean;
  items: (QueuedTransaction & {
    received_at: number; profile_exists: boolean;
    /** One already in that profile that is probably the same purchase. */
    duplicate: { date: string; description: string } | null;
    /** Its profile's; null once that profile is gone. */
    currency: Currency | null;
    /** An edit or a delete instead of a new transaction (it then has none of the fields above). */
    change?: PhoneChange;
    /** The row here when it was changed since the phone saw it. */
    now?: ChangeFields | null;
    /** Why it can't be made (gone, a split, a transfer); '' when it can. */
    problem?: string;
  })[];
  categories: Record<string, string[]>;
}

export interface NearbyPhone { address: string; name: string }

export type QueueState = 'waiting' | 'sent' | 'delivered' | 'filed' | 'added' | 'declined';

/** The phone's side (backend/app/phone_link/queue.py). */
/** Account settings > Phone: the inbox Sheet the phone adds to (app/phone_link/inbox_sheet.py). */
export interface InboxSheet {
  google: 'key' | 'signin';
  sheet: string | null;
  url: string | null;
  auto: boolean;
  checked_at: number | null;
  error: string;
}

export interface PhoneQueue {
  link: { desktop: string; nearby: boolean; seconds_left: number };
  /** The desktop set up an inbox Sheet: Send goes over the internet. */
  inbox?: boolean;
  profiles: { name: string; currency: Currency; categories: { name: string; is_income: boolean }[]; accounts: string[] }[];
  items: (QueuedTransaction & { state: QueueState; created_at: number; change?: PhoneChange })[];
  /** Repeating payments due by today and not paid yet (backend/app/phone_link/entry.py). */
  due: { profile: string; key: string; description: string; amount: number; category: string;
    transaction_type: 'Income' | 'Expense'; day: number }[];
}

export type Feature =
  'transactions' | 'import' | 'conflicts' | 'compare' | 'trash' | 'settings' | 'sync_logs' | 'ai' | 'admin' | 'docs' |
  'account_view' | 'phone_inbox' | 'phone_queue' | 'recurring' | 'calendar' | 'transfers' | 'usage' | 'account_settings' | 'devices' | 'google_signin' | 'yearly';

/** A name kept by bulk rename (backend/app/money/renames.py): later rows named
 *  like `example` (other numbers, dates or months) get `description`. */
export interface RenameRule {
  id: number;
  example: string;
  description: string;
}
