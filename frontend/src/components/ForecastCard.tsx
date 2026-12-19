import ReactECharts from 'echarts-for-react';
import { useMemo } from 'react';
import { useQuery } from '@tanstack/react-query';
import type { EChartsOption } from 'echarts';
import { Link } from 'react-router-dom';
import { Telescope, TriangleAlert } from 'lucide-react';
import { api } from '../lib/api';
import { fmtMoney, fmtPct } from '../lib/format';
import type { Forecast } from '../lib/types';
import { MASK } from '../lib/mask';
import { useCapabilities } from '../lib/useCapabilities';
import { usePalette } from '../lib/usePalette';
import { useIsDark } from '@/lib/useIsDark';
import { chartTheme } from '@/lib/chartTheme';
import { Card } from '@/components/ui/card';

type Ready = Extract<Forecast, { ready: true }>;
const ROUGH = 0.25; // off by more than this share of the forecast, and it says so

type Money = (v: number) => string;
const inDays = (n: number) => `${n} day${n === 1 ? '' : 's'}`;

function Part({ label, value, note }: { label: string; value: string; note?: string }) {
  return (
    <div className="flex items-baseline justify-between gap-3">
      <dt className="min-w-0 text-muted-foreground">
        {label}
        {note && <span className="block truncate text-xs" title={note}>{note}</span>}
      </dt>
      <dd className="tabular-nums">{value}</dd>
    </div>
  );
}

function accuracyText(f: Ready, money: Money): string {
  if (!f.accuracy) return 'Not enough months yet to say how close this usually is.';
  const { within, times, checked } = f.accuracy;
  const measured = `By this day, ${times} of your last ${checked} months ended within ${money(within)} of it.`;
  return within > ROUGH * f.expenses ? `A rough guess: your months differ a lot. ${measured}` : measured;
}

/** Where this month is heading, worked out by the server (dashboard/forecast.py).
 * The amounts follow the Dashboard's "Hide numbers". */
export function ForecastCard({ revealed }: { revealed: boolean }) {
  const money: Money = (v) => (revealed ? fmtMoney(v) : MASK);
  const { has } = useCapabilities();
  const { data: f } = useQuery({ queryKey: ['forecast'], queryFn: api.forecast });
  if (!f) return null;
  return (
    <Card className="mb-5 gap-4 px-5 py-4" role="region" aria-label="Month-end forecast">
      <h2 className="flex items-center gap-2 text-sm font-semibold"><Telescope className="size-4 text-primary" /> Month-end forecast</h2>
      {!f.ready ? (
        <p className="text-sm text-muted-foreground">Shown once there are two full months of transactions to learn from.</p>
      ) : (
        <div className="grid gap-x-8 gap-y-4 lg:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]">
          <div className="flex flex-col gap-3 text-sm">
            <div>
              <div className="text-2xl font-semibold">{money(f.expenses)}</div>
              <div className="text-muted-foreground">
                {f.days_left ? 'spent by the end of the month' : 'spent this month'}
                {f.savings_rate !== null && `, ${(revealed ? fmtPct(f.savings_rate) : MASK)} of income saved`}
              </div>
            </div>
            <dl className="flex flex-col gap-1.5 border-t pt-3">
              <Part label="Spent so far" value={money(f.spent)} />
              {f.days_left > 0 && (
                <>
                  {f.bills > 0 && <Part label="Bills still to come" value={money(f.bills)} note={f.bills_due.map((b) => b.name).join(', ')} />}
                  <Part label={`Everyday spending, ${inDays(f.days_left)}`} value={money(f.everyday_total)} />
                </>
              )}
            </dl>
            {f.income_due > 0 && (
              <p className="text-xs text-muted-foreground">Counts on {money(f.income_due)} of income that usually comes and hasn't yet.</p>
            )}
            {f.set_aside_due > 0 && (
              <p className="text-xs text-muted-foreground">
                {money(f.set_aside_due)} more usually goes to savings and investments. That isn't spending, so it isn't in here.
              </p>
            )}
          </div>
          <div className="min-w-0">
            <RunningTotal f={f} revealed={revealed} />
            {f.days_left > 0 && <p className="mt-1 text-xs text-muted-foreground">{accuracyText(f, money)}</p>}
          </div>
          {f.over_budget.length > 0 && (
            <ul className="flex flex-col gap-1.5 border-t pt-3 text-sm lg:col-span-2">
              {f.over_budget.map((b) => (
                <li key={b.category} className="flex items-start gap-2">
                  <TriangleAlert className="mt-0.5 size-4 shrink-0 text-amber-600 dark:text-amber-400" />
                  <span>
                    <span className="font-semibold">{b.category}</span> is heading for {money(b.heading)} of its {money(b.goal)} budget.{' '}
                    <span className="text-muted-foreground">{money(b.goal - b.actual)} left for {inDays(f.days_left)}.</span>
                  </span>
                </li>
              ))}
            </ul>
          )}
          {has('recurring') && (
            <Link to="/recurring" className="text-xs font-medium underline underline-offset-2 lg:col-span-2">See what repeats every month</Link>
          )}
        </div>
      )}
    </Card>
  );
}

function RunningTotal({ f, revealed }: { f: Ready; revealed: boolean }) {
  const isDark = useIsDark();
  const palette = usePalette();
  const option = useMemo<EChartsOption>(() => {
    const t = chartTheme(isDark);
    const { spent, expected } = f.line;
    const days = Array.from({ length: spent.length + Math.max(expected.length - 1, 0) }, (_, i) => String(i + 1));
    const blank = Array<null>(spent.length - 1).fill(null);
    const month = new Date(`${f.month}-01T00:00:00`).toLocaleDateString(undefined, { month: 'short' });
    const line = { type: 'line' as const, color: palette.expenses, symbol: 'none' };
    return {
      backgroundColor: 'transparent',
      textStyle: { color: t.text },
      tooltip: {
        show: revealed,
        trigger: 'axis', confine: true, backgroundColor: t.tooltipBg, borderColor: t.tooltipBorder, textStyle: { color: t.text },
        // Today is on both lines; once is enough.
        formatter: (points: unknown) => {
          const at = (points as { seriesName: string; axisValue: string; value: number | null }[]).find((p) => p.value != null);
          return at ? `${at.axisValue} ${month}<br/>${at.seriesName}: <b>${fmtMoney(at.value)}</b>` : '';
        },
      },
      legend: { top: 0, right: 0, textStyle: { color: t.muted }, itemHeight: 8 },
      grid: { left: 0, right: 12, top: 30, bottom: 0, containLabel: true },
      xAxis: {
        type: 'category', data: days, boundaryGap: false,
        axisLine: { lineStyle: { color: t.grid } }, axisLabel: { color: t.muted, hideOverlap: true },
      },
      yAxis: {
        type: 'value', splitNumber: 3, splitLine: { lineStyle: { color: t.grid } },
        axisLabel: { show: revealed, color: t.muted, formatter: (v: number) => fmtMoney(v) },
      },
      series: [
        { ...line, name: 'Spent', data: spent, lineStyle: { width: 2 } },
        ...(expected.length ? [{ ...line, name: 'Expected', data: [...blank, ...expected], lineStyle: { width: 2, type: 'dashed' as const } }] : []),
      ],
    };
  }, [f, revealed, isDark, palette.expenses]);
  return <ReactECharts option={option} className="w-full" style={{ height: 190 }} notMerge />;
}
