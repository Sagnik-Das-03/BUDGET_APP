import { fmtMoney } from '@/lib/format';
import type { Totals } from '@/lib/transactionRows';

/** The one line of totals above the table, for every row the filters found. */
export function TotalsBar({ totals }: { totals: Totals }) {
  return (
    <div className="mb-4 flex flex-wrap items-center gap-x-5 gap-y-1 text-sm text-muted-foreground">
      <span>{totals.count} transaction{totals.count === 1 ? '' : 's'}</span>
      <span>Income <span className="font-semibold text-emerald-600 dark:text-emerald-400">{fmtMoney(totals.income)}</span></span>
      <span>Expenses <span className="font-semibold text-destructive">{fmtMoney(totals.expenses)}</span></span>
      <span>Savings <span className="font-semibold text-sky-600 dark:text-sky-400">{fmtMoney(totals.savings)}</span></span>
      <span>Investments <span className="font-semibold text-violet-600 dark:text-violet-400">{fmtMoney(totals.investments)}</span></span>
      {!!totals.movedIn && <span>Moved in <span className="font-semibold">{fmtMoney(totals.movedIn)}</span></span>}
      {!!totals.movedOut && <span>Moved out <span className="font-semibold">{fmtMoney(totals.movedOut)}</span></span>}
      <span>Net <span className={`font-semibold ${totals.net >= 0 ? 'text-emerald-600 dark:text-emerald-400' : 'text-destructive'}`}>{fmtMoney(totals.net)}</span></span>
    </div>
  );
}
