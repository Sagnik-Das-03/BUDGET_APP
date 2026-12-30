import { yearlyCosts } from '../lib/billsCalendar';
import { fmtMoney } from '../lib/format';
import type { OccasionalPayment, RecurringPayment } from '../lib/types';
import { Card } from '@/components/ui/card';

const EVERY = { 1: 'monthly', 3: 'every 3 months', 12: 'yearly' } as const;

/** Every bill and subscription by what it costs in a year, most first: where
 *  cancelling one would save the most. */
export function BillsByCost({ monthly, occasional }: { monthly: RecurringPayment[]; occasional: OccasionalPayment[] }) {
  const rows = yearlyCosts(monthly, occasional);
  if (rows.length < 2) return null;
  const total = rows.reduce((t, r) => t + r.yearly, 0);
  return (
    <Card className="gap-3 px-5 py-4" role="region" aria-label="What your bills cost a year">
      <div className="flex flex-wrap items-baseline justify-between gap-x-4">
        <h2 className="text-sm font-semibold">What your bills cost a year</h2>
        <p className="text-sm tabular-nums"><span className="font-semibold">{fmtMoney(total)}</span> <span className="text-muted-foreground">a year in all</span></p>
      </div>
      <ol className="flex flex-col gap-2.5">
        {rows.map((r) => (
          <li key={r.key} className="text-sm">
            <div className="flex items-baseline justify-between gap-3">
              <span className="min-w-0 truncate">{r.name} <span className="text-xs text-muted-foreground">{r.category}, {EVERY[r.every]}</span></span>
              <span className="shrink-0 tabular-nums">{fmtMoney(r.yearly)} <span className="text-xs text-muted-foreground">{Math.round(r.share * 100)}%</span></span>
            </div>
            <div className="mt-1 h-1.5 overflow-hidden rounded-full bg-muted" aria-hidden>
              <div className="h-full rounded-full bg-primary/70" style={{ width: `${Math.max(r.share * 100, 1)}%` }} />
            </div>
          </li>
        ))}
      </ol>
    </Card>
  );
}
