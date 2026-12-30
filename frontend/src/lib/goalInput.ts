/** A category goal typed on Settings > Budgets, as a percent of the monthly
 *  budget or as money. Money is turned into the percent that is saved, so the
 *  goal still follows the income. */
export type GoalUnit = 'percent' | 'money';

/** The percent saved for a typed value, or an error to show. `base` is the monthly budget. */
export function goalPercent(typed: number, unit: GoalUnit, base: number): { percent: number } | { error: string } {
  if (!(typed > 0)) return { error: unit === 'money' ? 'Enter an amount above 0' : 'Enter a percent above 0' };
  const exact = unit === 'money' ? (typed / base) * 100 : typed;
  if (exact > 100) return { error: unit === 'money' ? `Enter at most the monthly budget` : 'Enter at most 100%' };
  const percent = Math.round(exact * 100) / 100;  // percents are kept to 2 decimals
  if (percent < 0.01) return { error: 'That is less than 0.01% of the monthly budget' };
  return { percent };
}

/** What a saved goal looks like in the box for each unit. */
export function goalBoxText(unit: GoalUnit, percent: number | null | undefined, amount: number | undefined): string {
  if (unit === 'money') return amount ? String(Math.round(amount)) : '';
  return percent != null ? String(Math.round(percent * 100) / 100) : '';
}

/** A typed value carried over when the unit is switched, so nothing typed is lost. */
export function convertTyped(text: string, to: GoalUnit, base: number): string {
  const v = parseFloat(text);
  if (!(v > 0)) return text;
  return to === 'money' ? String(Math.round((v * base) / 100)) : String(Math.round((v / base) * 10000) / 100);
}
