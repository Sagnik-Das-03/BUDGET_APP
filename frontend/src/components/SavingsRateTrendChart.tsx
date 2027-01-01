import { PiggyBank } from 'lucide-react';
import type { MonthlyBreakdownRow } from '../lib/types';
import { fmtMoney, fmtPct } from '../lib/format';
import { MASK, amountsFor } from '../lib/mask';
import { usePalette } from '../lib/usePalette';
import { useLocalStorage } from '../lib/useLocalStorage';
import { ChartTypeToggle } from './ChartTypeToggle';
import { MonthsChart } from './MonthsChart';

const sum = (months: MonthlyBreakdownRow[], key: 'net' | 'income' | 'moved_in') => months.reduce((total, r) => total + (r[key] ?? 0), 0);
const amount = (months: MonthlyBreakdownRow[]) => sum(months, 'net');
/** Of all of it together: in an average of rates, a month with hardly any
 * income would count as much as a full one. What came in is income plus money
 * moved in from the account's other profiles, as net counts both. */
const rate = (months: MonthlyBreakdownRow[]) => {
  const cameIn = sum(months, 'income') + sum(months, 'moved_in');
  return cameIn > 0 ? sum(months, 'net') / cameIn : null;
};
const axisPct = (v: number) => `${Math.round(v * 100)}%`;

/** Net savings month by month or year by year, as a share of income or as an
 * amount: a share says little in a month with a tiny income. */
export function SavingsRateTrendChart({ rows, revealed, focus, height }: { rows: MonthlyBreakdownRow[] | undefined; revealed: boolean; focus?: string | null; height?: number | string }) {
  const palette = usePalette();
  const [raw, setRaw] = useLocalStorage('dashboard.savingsRateTrend.raw', false);
  if (!rows || rows.length < 2) return null;
  return (
    <MonthsChart
      title={<><PiggyBank className="size-4 text-primary" /> {raw ? 'Net savings' : 'Savings rate'}</>}
      controls={(
        <ChartTypeToggle
          value={raw ? 'amount' : 'rate'} onChange={(v) => setRaw(v === 'amount')}
          options={[{ type: 'rate', label: 'Rate' }, { type: 'amount', label: 'Amount' }]}
        />
      )}
      rows={rows} value={raw ? amount : rate} format={raw ? amountsFor(revealed).money : fmtPct} axis={raw ? amountsFor(revealed).axis : axisPct}
      colors={{ up: palette.net, down: palette.expenses }} floor={raw ? undefined : -1} focus={focus} height={height}
      summary={(months, before, when) => {
        if (raw) {
          return <><span className="font-semibold text-foreground">{revealed ? fmtMoney(amount(months) / months.length) : MASK}</span> a month on average</>;
        }
        const now = rate(months), then = before && rate(before);
        if (now === null) return null;
        const points = then === null ? null : Math.round((now - then) * 100);
        return (
          <>
            <span className="font-semibold text-foreground">{fmtPct(now)}</span> of income kept
            {points !== null && (points === 0 ? `, about the same as ${when}` : `, ${Math.abs(points)} point${Math.abs(points) === 1 ? '' : 's'} ${points > 0 ? 'more' : 'less'} than ${when}`)}
          </>
        );
      }}
    />
  );
}
