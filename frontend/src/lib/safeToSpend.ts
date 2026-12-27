/** "Left" on the Overview card: income minus spending minus what was set
 *  aside (savings, investments), plus what came in from the account's other
 *  profiles minus what went out to them. "Likely left" is the same sum with
 *  the month's forecast in it: income still expected, bills still due and the
 *  everyday spending of the days left. */
export function leftOver(income: number, spending: number, setAside: number, movedIn: number, movedOut: number) {
  return income - spending - setAside + movedIn - movedOut;
}

/** "Safe to spend today": what is left for everyday spending once the bills
 *  and savings still expected this month are paid, shared over the days left,
 *  today included. `likely` is the card's "likely left" (it already takes out
 *  the everyday spending the forecast expects), so adding that back gives the
 *  money free for everyday spending. Nothing is safe once it is used up:
 *  per day = (likely left + everyday spending expected) / (days left + 1). */
export function safeToSpend(likely: number, everydayExpected: number, daysAfterToday: number) {
  const total = likely + everydayExpected;
  const days = daysAfterToday + 1;
  return { total, days, perDay: total > 0 ? total / days : 0 };
}
