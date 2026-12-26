import { Wallet } from 'lucide-react';
import type { MonthlyBreakdownRow } from '../lib/types';
import { fmtMoney, fmtPct } from '../lib/format';
import { MASK, amountsFor } from '../lib/mask';
import { usePalette } from '../lib/usePalette';
import { MonthsChart } from './MonthsChart';

const total = (months: MonthlyBreakdownRow[]) => months.reduce((sum, r) => sum + r.income, 0);

/** What came in, month by month or year by year. */
export function IncomeChart({ rows, revealed, focus, height }: { rows: MonthlyBreakdownRow[] | undefined; revealed: boolean; focus?: string | null; height?: number | string }) {
  const palette = usePalette();
  if (!rows?.some((r) => r.income > 0)) return null;
  return (
    <MonthsChart
      title={<><Wallet className="size-4 text-primary" /> Income</>}
      rows={rows} value={total} format={amountsFor(revealed).money} axis={amountsFor(revealed).axis} colors={{ up: palette.income, down: palette.income }} focus={focus} height={height}
      summary={(months, before, when) => {
        const now = total(months) / months.length, then = before ? total(before) / before.length : 0;
        const by = then ? now / then - 1 : null;
        return (
          <>
            <span className="font-semibold text-foreground">{revealed ? fmtMoney(now) : MASK}</span> a month on average
            {by !== null && (Math.abs(by) < 0.0005 ? `, the same as ${when}` : `, ${fmtPct(Math.abs(by))} ${by > 0 ? 'more' : 'less'} than ${when}`)}
          </>
        );
      }}
    />
  );
}
