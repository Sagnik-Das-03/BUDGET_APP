import { CalendarDays, Receipt, TrendingDown, TrendingUp, Trophy } from 'lucide-react';
import type { Highlights } from '../lib/types';
import { fmtMoney, fmtMoneySigned } from '../lib/format';
import { SortableGrid, type SortableGridItem } from './SortableGrid';
import { Card, CardContent } from '@/components/ui/card';
import { cn } from '@/lib/utils';

function MetricChip({
  icon,
  label,
  value,
}: {
  icon: React.ReactNode;
  label: string;
  value: React.ReactNode;
}) {
  return (
    <Card className="h-full flex-1 py-0 sm:min-w-[190px]">
      <CardContent className="flex items-center gap-2.5 px-3 py-3 sm:gap-3 sm:px-4">
        <div className="flex max-sm:hidden size-9 shrink-0 items-center justify-center rounded-full bg-accent text-accent-foreground">
          {icon}
        </div>
        <div className="min-w-0">
          <div className="text-[11px] font-semibold tracking-wide text-muted-foreground uppercase">{label}</div>
          <div className="truncate text-sm font-semibold">{value}</div>
        </div>
      </CardContent>
    </Card>
  );
}

/** `extra` items join the same draggable row (e.g. the AI Explain chip). */
export function MetricsRow({ highlights, extra = [] }: { highlights: Highlights | undefined; extra?: SortableGridItem[] }) {
  const comparison = highlights?.comparison;
  // A rupee difference, not a percentage: Net can be zero or negative (a
  // losing week is a valid state), so a PERCENTAGE change against a
  // near-zero or negative baseline blows up into a meaningless number (a
  // previous net of -Rs 1,000 swinging to +Rs 58,000 isn't a "5,939%
  // increase" - it's a swing from a loss to a gain). The rupee delta reads
  // sensibly no matter the sign of either side.
  const delta = comparison?.net_delta_abs;

  const items: SortableGridItem[] = [
    {
      id: 'top-category',
      node: (
        <MetricChip
          icon={<Trophy className="size-4" />}
          label="Top Category"
          value={
            highlights?.top_category
              ? `${highlights.top_category.category} (${fmtMoney(highlights.top_category.total)})`
              : '—'
          }
        />
      ),
    },
    {
      id: 'transactions',
      node: (
        <MetricChip
          icon={<Receipt className="size-4" />}
          label="Transactions"
          value={highlights?.transaction_count ?? '—'}
        />
      ),
    },
    {
      id: 'avg-daily-spend',
      node: (
        <MetricChip
          icon={<CalendarDays className="size-4" />}
          label="Avg Daily Spend"
          value={highlights ? `${fmtMoney(highlights.avg_daily_spend)} / day` : '—'}
        />
      ),
    },
    {
      id: 'vs-previous-period',
      node: (
        <MetricChip
          icon={delta !== null && delta !== undefined && delta < 0 ? <TrendingDown className="size-4" /> : <TrendingUp className="size-4" />}
          label="vs Same Days Before"
          value={
            !comparison || delta === undefined ? '—' : (
              <span className={cn(delta >= 0 ? 'text-emerald-600 dark:text-emerald-400' : 'text-destructive')}>
                {delta >= 0 ? '▲' : '▼'} {fmtMoneySigned(delta)} net
              </span>
            )
          }
        />
      ),
    },
  ];

  return <SortableGrid storageKey="dashboard.metricsOrder" items={[...items, ...extra]} className="mb-5 grid grid-cols-2 gap-2 sm:flex sm:flex-wrap sm:gap-3" />;
}
