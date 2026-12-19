import ReactECharts from 'echarts-for-react';
import { useMemo, type ReactNode } from 'react';
import type { EChartsOption } from 'echarts';
import { Link } from 'react-router-dom';
import { fmtMoney, fmtPct } from '../lib/format';
import type { Forecast, SavingsGoalProgress, Totals } from '../lib/types';
import { MASK } from '../lib/mask';
import { useCapabilities } from '../lib/useCapabilities';
import { usePalette } from '../lib/usePalette';
import { useIsDark } from '@/lib/useIsDark';
import { chartTheme } from '@/lib/chartTheme';
import { Card } from '@/components/ui/card';
import { cn } from '@/lib/utils';

type Ready = Extract<Forecast, { ready: true }>;
const ROUGH = 0.25; // off by more than this share of the forecast, and it says so
const SHOWN_CATEGORIES = 4;

interface Part { id: string; label: string; value: number; color: string; hatched?: boolean; notes: ReactNode[] }

const fill = (p: Part) => (p.hatched
  ? { backgroundImage: `repeating-linear-gradient(135deg, ${p.color} 0 3px, transparent 3px 7px)` }
  : { backgroundColor: p.color });

/** The period at a glance: what is left after savings, and where the income
 * went. With a forecast (the running month) also what is still expected. */
export function OverviewCard({ summary: s, forecast, when, goal, goalWhen, revealed }: {
  summary: Totals | undefined;
  /** Only for the running month. */
  forecast: Forecast | undefined;
  /** "this month", "in November 2026"; nothing for all time. */
  when: string;
  goal: SavingsGoalProgress | undefined;
  goalWhen: string;
  revealed: boolean;
}) {
  const { has } = useCapabilities();
  const palette = usePalette();
  if (!s) return <Card className="mb-4 h-64" aria-hidden />;

  const money = (v: number) => (revealed ? fmtMoney(v) : MASK);
  const f = forecast?.ready && forecast.days_left > 0 ? forecast : null;
  const aside = s.groups.filter((g) => !g.counts_as_expense);
  const saved = aside.reduce((sum, g) => sum + g.total, 0);
  const savedIn = aside.flatMap((g) => g.categories).sort((a, b) => b.total - a.total);
  const left = s.income - s.expenses - saved;
  // Adds up the same way as `left`, with everything still expected in it.
  const income = f ? f.income : s.income;
  const likely = f ? f.income - f.expenses - f.set_aside : left;

  const parts: Part[] = [
    {
      id: 'spent', label: f ? 'Spent so far' : 'Spent', value: s.expenses, color: palette.expenses,
      notes: [s.income > 0 && <>{revealed ? fmtPct(s.expenses / s.income) : MASK} of {money(s.income)} income</>],
    },
    ...(f ? [{
      id: 'expected', label: 'Still expected', value: f.bills + f.everyday_total, color: palette.expenses, hatched: true,
      notes: [
        <span title={f.bills_due.map((b) => b.name).join(', ')}>bills {money(f.bills)}, everyday {money(f.everyday_total)}</span>,
        has('recurring') && <Link to="/recurring" className="underline underline-offset-2">What repeats</Link>,
      ],
    }] : []),
    {
      id: 'saved', label: 'Saved and invested', value: f ? f.set_aside : saved, color: palette.cashSavings,
      notes: [
        ...savedIn.slice(0, SHOWN_CATEGORIES).map((c) => <>{c.name} {money(c.total)}</>),
        savedIn.length > SHOWN_CATEGORIES && <>and {savedIn.length - SHOWN_CATEGORIES} more</>,
        !!f?.set_aside_due && <>{money(f.set_aside_due)} of it still to come</>,
      ],
    },
    {
      id: 'left', label: likely < 0 ? (f ? 'Likely short' : 'Short') : f ? 'Likely left' : 'Left', value: Math.abs(likely), color: 'var(--left)',
      notes: [
        f?.accuracy && <span title={accuracyText(f, money)}>usually within {money(f.accuracy.within)}</span>,
        !!f?.income_due && <>counts on {money(f.income_due)} income still to come</>,
      ],
    },
  ];
  const inBar = parts.filter((p) => p.value > 0 && (p.id !== 'left' || likely > 0));
  const lastDay = f && new Date(Number(f.month.slice(0, 4)), Number(f.month.slice(5)), 0).toLocaleDateString(undefined, { day: 'numeric', month: 'long' });

  return (
    <Card className="mb-4 gap-0 px-5 py-5" role="region" aria-label="Overview">
      <div className={cn('grid items-end gap-x-8 gap-y-4', f && 'lg:grid-cols-[minmax(0,5fr)_minmax(0,6fr)]')}>
        <div>
          <div className="text-sm text-muted-foreground">
            {left < 0 ? `Short${when && ` ${when}`}, after savings` : `Left${when && ` ${when}`}, after savings`}
          </div>
          <div className="text-3xl font-semibold tracking-tight tabular-nums sm:text-[40px] sm:leading-tight">{money(Math.abs(left))}</div>
          {f && (
            <p className="mt-1 text-sm text-muted-foreground">
              About <b className="font-semibold text-foreground">{money(Math.abs(likely))}</b> likely {likely < 0 ? 'short' : 'left'} on {lastDay}
            </p>
          )}
          {!!goal?.goal && (
            <p className="mt-1 text-sm text-muted-foreground">
              Net savings are{' '}
              <span className={cn(
                goal.status === 'met' && 'text-emerald-700 dark:text-emerald-400',
                goal.status === 'behind' && 'text-destructive',
              )}>
                {revealed ? `${((goal.pct ?? 0) * 100).toFixed(0)}%` : MASK}
              </span>{' '}
              of your {money(goal.goal)} goal {goalWhen}
            </p>
          )}
        </div>
        {f && <RunningTotal f={f} revealed={revealed} />}
      </div>
      {/* The split would give the shares away while numbers are hidden. */}
      {revealed && inBar.length > 0 && (
        <div className="mt-5 flex h-4 gap-0.5 overflow-hidden rounded" aria-hidden>
          {inBar.map((p) => <div key={p.id} className="min-w-0.5" style={{ flex: p.value, ...fill(p) }} />)}
        </div>
      )}
      <dl className={cn('mt-4 grid grid-cols-2 gap-x-4 gap-y-4', f ? 'md:grid-cols-4' : 'md:grid-cols-3')}>
        {parts.map((p) => (
          <div key={p.id} className="min-w-0">
            <dt className="flex items-center gap-1.5 text-xs text-muted-foreground">
              <span aria-hidden className="size-2.5 shrink-0 rounded-[3px]" style={fill(p)} />{p.label}
            </dt>
            <dd className="text-lg font-semibold tabular-nums">{money(p.value)}</dd>
            {p.notes.filter(Boolean).map((note, i) => <dd key={i} className="text-xs text-muted-foreground">{note}</dd>)}
          </div>
        ))}
      </dl>
      {forecast && !forecast.ready && (
        <p className="mt-4 text-xs text-muted-foreground">Where the month is heading is shown once there are two full months of transactions to learn from.</p>
      )}
      {f && income > 0 && !f.accuracy && <p className="mt-3 text-xs text-muted-foreground">{accuracyText(f, money)}</p>}
      {f?.accuracy && f.accuracy.within > ROUGH * f.expenses && <p className="mt-3 text-xs text-muted-foreground">{accuracyText(f, money)}</p>}
    </Card>
  );
}

function accuracyText(f: Ready, money: (v: number) => string): string {
  if (!f.accuracy) return 'Not enough months yet to say how close the forecast usually is.';
  const { within, times, checked } = f.accuracy;
  const measured = `By this day, ${times} of your last ${checked} months ended within ${money(within)} of the forecast.`;
  return within > ROUGH * f.expenses ? `A rough guess: your months differ a lot. ${measured}` : measured;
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
      grid: { left: 0, right: 12, top: 28, bottom: 0, containLabel: true },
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
        { ...line, name: 'Expected', data: [...blank, ...expected], lineStyle: { width: 2, type: 'dashed' as const } },
      ],
    };
  }, [f, revealed, isDark, palette.expenses]);
  return <ReactECharts option={option} className="w-full min-w-0" style={{ height: 160 }} notMerge />;
}
