/** "due this month", "due next month", "due in 5 months" (Yearly costs). */
export function dueIn(monthsLeft: number): string {
  if (monthsLeft <= 0) return 'due this month';
  return monthsLeft === 1 ? 'due next month' : `due in ${monthsLeft} months`;
}
