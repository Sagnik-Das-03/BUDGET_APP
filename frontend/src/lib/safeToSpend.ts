/** "Safe to spend today": what is left for everyday spending once the bills
 *  and savings still expected this month are paid, shared over the days left,
 *  today included. `likely` is the card's "likely left" (it already takes out
 *  the everyday spending the forecast expects), so adding that back gives the
 *  money free for everyday spending. Nothing is safe once it is used up. */
export function safeToSpend(likely: number, everydayExpected: number, daysAfterToday: number) {
  const total = likely + everydayExpected;
  const days = daysAfterToday + 1;
  return { total, days, perDay: total > 0 ? total / days : 0 };
}
