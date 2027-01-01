/** Dashboard figures: totals, trends, budgets, envelopes, recurring payments, insights. */
import type { GroupTotal } from './categories';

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

export type RangeKey = 'this_week' | 'this_month' | 'this_year' | 'this_fy' | 'all_time';

export interface MonthlyBreakdownRow {
  period_key: string;
  income: number;
  expenses: number;
  sip: number;
  cash_savings: number;
  /** Set aside in a group of your own (Insurance, Gold...). */
  other: number;
  /** From and to the account's other profiles; net and the rate count them. */
  moved_in?: number;
  moved_out?: number;
  net: number;
  savings_rate: number;
}
