import type { Category } from './types';

/** What a category's goal is, for the split on Settings > Budgets: spending
 *  marked essential or discretionary (Settings > Categories), or money kept
 *  (Savings, SIP: their group doesn't count as spending). */
export type GoalKind = 'essential' | 'discretionary' | 'kept';

export function goalKind(c: Pick<Category, 'counts_as_expense' | 'is_essential'>): GoalKind {
  if (!c.counts_as_expense) return 'kept';
  return c.is_essential ? 'essential' : 'discretionary';
}

// Each kind's name and colours, in the table, the bar and its labels.
export const KIND_LABEL: Record<GoalKind, string> = { essential: 'Essential', discretionary: 'Discretionary', kept: 'Saved & invested' };
export const KIND_TEXT: Record<GoalKind, string> = {
  essential: 'text-emerald-700 dark:text-emerald-400', discretionary: 'text-amber-700 dark:text-amber-400', kept: 'text-sky-700 dark:text-sky-400',
};
export const KIND_BAR: Record<GoalKind, string> = { essential: 'bg-emerald-600', discretionary: 'bg-amber-500', kept: 'bg-sky-600' };

export interface SplitPart { kind: GoalKind; amount: number; share: number }

/** The saved monthly goals added up by kind. `share` is the part of the
 *  monthly budget (0-1); without a budget, the part of what is planned. */
export function budgetSplit(categories: Category[], goals: Record<string, number>, base: number | null): SplitPart[] {
  const sums: Record<GoalKind, number> = { essential: 0, discretionary: 0, kept: 0 };
  for (const c of categories) {
    const goal = goals[c.name];
    if (goal > 0 && !c.is_income && !c.is_transfer) sums[goalKind(c)] += goal;
  }
  const planned = sums.essential + sums.discretionary + sums.kept;
  const whole = base || planned;
  return (['essential', 'discretionary', 'kept'] as const).map((kind) => ({
    kind, amount: sums[kind], share: whole ? sums[kind] / whole : 0,
  }));
}
