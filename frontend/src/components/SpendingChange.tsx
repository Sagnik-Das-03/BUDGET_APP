import { useQuery } from '@tanstack/react-query';
import { TrendingUpDown } from 'lucide-react';
import { api, type DateBounds } from '../lib/api';
import { fmtMoney, fmtMoneySigned } from '../lib/format';
import { ChangeBar } from './ChangeBar';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';

const BEFORE: Record<string, string> = {
  this_week: 'the same days of last week', this_month: 'the same days of last month', this_year: 'the same days of last year',
};
const SHOWN = 6;

/** Why spending is up or down: the categories that made the difference, adding
 * up to all of it. There is nothing to compare All Time or a chosen month
 * with, and then this isn't there. */
export function SpendingChange({ range, dateBounds }: { range: string; dateBounds?: DateBounds }) {
  const trends = useQuery({
    queryKey: ['categoryTrends', range, dateBounds?.date_from, dateBounds?.date_to],
    queryFn: () => api.categoryTrends(range, 'Expense', dateBounds),
  });
  if (!BEFORE[range] || !trends.data?.length) return null;

  const changed = trends.data.filter((r) => Math.abs(r.delta_abs) >= 0.5);
  const total = changed.reduce((sum, r) => sum + r.delta_abs, 0);
  const rows = changed.slice(0, SHOWN).map((r) => ({
    name: r.category, by: r.delta_abs, title: `${fmtMoney(r.previous)} → ${fmtMoney(r.current)}`,
  }));
  const rest = changed.slice(SHOWN);
  if (rest.length) {
    rows.push({
      name: `${rest.length} more`, by: rest.reduce((sum, r) => sum + r.delta_abs, 0),
      title: rest.map((r) => `${r.category} ${fmtMoneySigned(r.delta_abs)}`).join(', '),
    });
  }
  const widest = Math.max(...rows.map((r) => Math.abs(r.by)), 1);

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2 text-sm font-semibold">
          <TrendingUpDown className="size-4 text-primary" /> What changed
        </CardTitle>
        <p className="text-sm">
          {Math.abs(total) < 0.5 ? `You spent as much as in ${BEFORE[range]}.` : (
            <><span className="font-semibold">{fmtMoney(Math.abs(total))} {total > 0 ? 'more' : 'less'}</span> spent than in {BEFORE[range]}.</>
          )}
        </p>
      </CardHeader>
      <CardContent>
        <ul className="flex flex-col gap-2">
          {rows.map((r) => (
            <li key={r.name} title={r.title} className="grid grid-cols-[minmax(0,7.5rem)_1fr_5.5rem] items-center gap-3 text-sm">
              <span className="truncate">{r.name}</span>
              <ChangeBar by={r.by} widest={widest} />
              <span className="text-right tabular-nums">{fmtMoneySigned(r.by)}</span>
            </li>
          ))}
        </ul>
      </CardContent>
    </Card>
  );
}
