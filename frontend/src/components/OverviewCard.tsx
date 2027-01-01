import { leftOver, safeToSpend } from '../lib/safeToSpend';
import ReactECharts from '@/lib/echarts';
import { useQuery } from '@tanstack/react-query';
import { api } from '../lib/api';
import { useMemo, type ReactNode } from 'react';
import type { EChartsOption } from 'echarts';
import { Link } from 'react-router-dom';
import { Info } from 'lucide-react';
import { fmtMoney, fmtPct } from '../lib/format';
import type { Forecast, SavingsGoalProgress, Totals } from '../lib/types';
import { MASK } from '../lib/mask';
import { useCapabilities } from '../lib/useCapabilities';
import { usePalette } from '../lib/usePalette';
import { useIsDark } from '@/lib/useIsDark';
import { chartTheme } from '@/lib/chartTheme';
import { Card } from '@/components/ui/card';
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover';
import { cn } from '@/lib/utils';

type Ready = Extract<Forecast, { ready: true }>;
const ROUGH = 0.25; // off by more than this share of the forecast, and it says so
const SHOWN_CATEGORIES = 4;
const MOVED = '#64748B';  // the Transfer category's grey
const COLUMNS: Record<number, string> = { 3: 'md:grid-cols-3', 4: 'md:grid-cols-4', 5: 'md:grid-cols-5' };

interface Part { id: string; label: string; value: number; color: string; hatched?: boolean; notes: ReactNode[] }

const fill = (p: Part) => (p.hatched
  ? { backgroundImage: `repeating-linear-gradient(135deg, ${p.color} 0 3px, transparent 3px 7px)` }
  : { backgroundColor: p.color });

/** The period at a glance: what is left after savings, and where the income
 * went. With a forecast (the running month) also what is still expected. */
export function OverviewCard({ summary: s, forecast, when, goal, goalWhen, revealed, early = false }: {
  summary: Totals | undefined;
  /** Only for the running month. */
  forecast: Forecast | undefined;
  /** "this month", "in November 2026"; nothing for all time. */
  when: string;
  goal: SavingsGoalProgress | undefined;
  goalWhen: string;
  revealed: boolean;
  /** The period's first days: no share of the goal yet (lib/tooEarly.ts). */
  early?: boolean;
}) {
  const { has } = useCapabilities();
  const yearly = useQuery({ queryKey: ['yearly'], queryFn: api.yearly, enabled: has('yearly') });
  const palette = usePalette();
  if (!s) return <Card className="mb-4 h-64" aria-hidden />;

  const money = (v: number) => (revealed ? fmtMoney(v) : MASK);
  const f = forecast?.ready && forecast.days_left > 0 ? forecast : null;
  const aside = s.groups.filter((g) => !g.counts_as_expense);
  const saved = aside.reduce((sum, g) => sum + g.total, 0);
  const savedIn = aside.flatMap((g) => g.categories).sort((a, b) => b.total - a.total);
  // Moved from and to the account's other profiles: not income or spending,
  // but the money did arrive or leave.
  const movedIn = s.moved_in ?? 0, movedOut = s.moved_out ?? 0;
  const left = leftOver(s.income, s.expenses, saved, movedIn, movedOut);
  const income = f ? f.income : s.income;
  const likely = f ? leftOver(f.income, f.expenses, f.set_aside, movedIn, movedOut) : left;
  const safe = f ? safeToSpend(likely, f.everyday_total, f.days_left) : null;

  const parts: Part[] = [
    {
      id: 'spent', label: f ? 'Spent so far' : 'Spent', value: s.expenses, color: palette.expenses,
      notes: [s.income > 0 && <>{revealed ? fmtPct(s.expenses / s.income) : MASK} of {money(s.income)} income</>],
    },
    ...(f ? [{
      id: 'expected', label: 'Still expected', value: f.bills + f.everyday_total, color: palette.expenses, hatched: true,
      notes: [
        <span key="bills" title={f.bills_due.map((b) => b.name).join(', ')}>bills {money(f.bills)}, everyday {money(f.everyday_total)}</span>,
        has('recurring') && <Link key="repeats" to="/recurring" className="underline underline-offset-2">What repeats</Link>,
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
    ...(movedOut > 0 ? [{
      id: 'moved', label: 'Moved out', value: movedOut, color: MOVED,
      notes: [<>to your other profiles, not spent</>],
    }] : []),
    {
      id: 'left', label: likely < 0 ? (f ? 'Likely short' : 'Short') : f ? 'Likely left' : 'Left', value: Math.abs(likely), color: 'var(--left)',
      notes: [
        f?.accuracy && <span title={accuracyText(f, money)}>usually within {money(f.accuracy.within)}</span>,
        !!f?.income_due && <>counts on {money(f.income_due)} income still to come</>,
        movedIn > 0 && <>with {money(movedIn)} moved in from your other profiles</>,
      ],
    },
  ];
  const inBar = parts.filter((p) => p.value > 0 && (p.id !== 'left' || likely > 0));
  const lastDay = f && new Date(Number(f.month.slice(0, 4)), Number(f.month.slice(5)), 0).toLocaleDateString(undefined, { day: 'numeric', month: 'long' });

  return (
    <Card className="mb-4 gap-0 px-5 py-5" role="region" aria-label="Overview">
      <div className={cn('grid items-end gap-x-8 gap-y-4', f && 'lg:grid-cols-[minmax(0,5fr)_minmax(0,6fr)]')}>
        <div>
          <div className="flex items-center gap-1 text-sm text-muted-foreground">
            {left < 0 ? `Short${when && ` ${when}`}, after savings` : `Left${when && ` ${when}`}, after savings`}
            <HowItAddsUp s={s} f={f} saved={saved} left={left} likely={likely} hasGoal={!!goal?.goal} money={money} />
          </div>
          <div className="text-3xl font-semibold tracking-tight tabular-nums sm:text-[40px] sm:leading-tight">{money(Math.abs(left))}</div>
          {f && (
            <p className="mt-1 text-sm text-muted-foreground">
              About <b className="font-semibold text-foreground">{money(Math.abs(likely))}</b> likely {likely < 0 ? 'short' : 'left'} on {lastDay}
            </p>
          )}
          {safe && (
            <p className="mt-1 text-sm text-muted-foreground" title="Income this month, less what's spent, the bills and savings still expected, and money moved to your other profiles, shared over the days left, today included.">
              {safe.perDay > 0
                ? <>Safe to spend today: <b className="font-semibold text-foreground">{money(safe.perDay)}</b> a day ({money(safe.total)} over {safe.days} days, after bills and savings to come)</>
                : <>Nothing is safe to spend: the bills and savings still to come need {money(Math.abs(safe.total))} more than is left</>}
            </p>
          )}
          {safe && !!yearly.data?.monthly && (
            <p className="mt-1 text-sm text-muted-foreground">
              Put aside <b className="font-semibold text-foreground">{money(yearly.data.monthly)}</b> this month
              for <Link to="/recurring" className="underline underline-offset-2">yearly costs</Link>
            </p>
          )}
          {!!goal?.goal && early && (
            <p className="mt-1 text-sm text-muted-foreground">Too early to tell how your {money(goal.goal)} goal {goalWhen} is going</p>
          )}
          {!!goal?.goal && !early && (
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
      <dl className={cn('mt-4 grid grid-cols-2 gap-x-4 gap-y-4', COLUMNS[parts.length])}>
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

/** The same figures as a sum, for when the card raises the question of how one
 * can be short and still be saving. */
function HowItAddsUp({ s, f, saved, left, likely, hasGoal, money }: {
  s: Totals; f: Ready | null; saved: number; left: number; likely: number; hasGoal: boolean; money: (v: number) => string;
}) {
  const kept = s.income - s.expenses;
  const ends = (v: number) => `${money(Math.abs(v))} ${v < 0 ? 'short' : 'left'}`;
  const rows: { label: string; value: number; sign?: '+' | '−'; sum?: boolean }[] = [
    { label: f ? 'Income so far' : 'Income', value: s.income },
    { label: f ? 'Spent so far' : 'Spent', value: s.expenses, sign: '−' },
    { label: kept < 0 ? 'Spent more than came in' : 'Left after spending', value: kept, sum: true },
    { label: 'Saved and invested', value: saved, sign: '−' },
    ...(s.moved_in ? [{ label: 'Moved in from your other profiles', value: s.moved_in, sign: '+' as const }] : []),
    ...(s.moved_out ? [{ label: 'Moved out to your other profiles', value: s.moved_out, sign: '−' as const }] : []),
    { label: `${left < 0 ? 'Short' : 'Left'}${f ? ' today' : ''}`, value: left, sum: true },
    ...(f ? [
      { label: 'Spending still expected', value: f.bills + f.everyday_total, sign: '−' as const },
      ...(f.set_aside_due ? [{ label: 'Saving still to come', value: f.set_aside_due, sign: '−' as const }] : []),
      ...(f.income_due ? [{ label: 'Income still to come', value: f.income_due, sign: '+' as const }] : []),
      { label: `Likely ${likely < 0 ? 'short' : 'left'} at month end`, value: likely, sum: true },
    ] : []),
  ];
  return (
    <Popover>
      <PopoverTrigger asChild>
        <button type="button" aria-label="How this adds up" title="How this adds up" className="-my-1 rounded-full p-1.5 hover:text-foreground">
          <Info className="size-3.5" />
        </button>
      </PopoverTrigger>
      <PopoverContent align="start" collisionPadding={12} aria-label="How this adds up" className="max-h-(--radix-popover-content-available-height) w-80 max-w-[calc(100vw-24px)] overflow-y-auto text-xs">
        <div className="text-sm font-semibold">How this adds up</div>
        <dl className="mt-2">
          {rows.map((r) => (
            <div key={r.label} className={cn('flex justify-between gap-4 py-1', r.sum ? 'mb-1 border-t font-semibold' : 'text-muted-foreground')}>
              <dt>{r.label}</dt>
              <dd className="tabular-nums">{r.sign && `${r.sign} `}{money(Math.abs(r.value))}</dd>
            </div>
          ))}
        </dl>
        <div className="mt-1 flex flex-col gap-2 text-muted-foreground">
          {left < 0 && (
            <p>
              {kept >= 0
                ? 'You put aside more than was left after spending. You did not spend more than you earned: '
                : 'You spent more than came in: '}
              the difference came from money you already had, or from income that isn't entered yet.
            </p>
          )}
          {hasGoal && <p>Your savings goal is measured on income minus spending, whether or not you moved that money to savings.</p>}
          {f && <p>Spending still expected is your regular bills not paid yet, plus everyday spending like in your recent months.</p>}
          {f?.accuracy && (
            <p>
              The forecast is usually within {money(f.accuracy.within)}, so the month will probably end between{' '}
              {ends(likely - f.accuracy.within)} and {ends(likely + f.accuracy.within)}.
            </p>
          )}
        </div>
      </PopoverContent>
    </Popover>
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
