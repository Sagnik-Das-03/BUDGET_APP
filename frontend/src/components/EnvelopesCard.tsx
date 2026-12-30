import ReactECharts from 'echarts-for-react';
import { useMemo } from 'react';
import { useQuery } from '@tanstack/react-query';
import type { EChartsOption } from 'echarts';
import { Mail } from 'lucide-react';
import { api } from '../lib/api';
import type { Envelope } from '../lib/types';
import { monthLabel } from '../lib/dates';
import { amountsFor } from '../lib/mask';
import { useIsDark } from '@/lib/useIsDark';
import { chartTheme } from '@/lib/chartTheme';
import { usePalette } from '@/lib/usePalette';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';

/** This month's envelopes: each goal, what's gone out of it and what's left,
 *  what's safe to spend, and what was left unspent each of the last 12
 *  months. Each month starts fresh at its goal. */
export function EnvelopesCard({ revealed, height }: { revealed: boolean; height?: number | string }) {
  const { data } = useQuery({ queryKey: ['envelopes'], queryFn: api.envelopes });
  const money = amountsFor(revealed).money;
  if (!data || !data.envelopes.length) return null;
  const month = monthLabel(data.period_key);
  return (
    <Card style={{ minHeight: height }}>
      <CardHeader className="flex flex-row flex-wrap items-baseline gap-x-4 gap-y-1 pr-20">
        <CardTitle className="flex items-center gap-2 text-sm font-semibold">
          <Mail className="size-4 text-primary" aria-hidden="true" /> Envelopes, {month}
        </CardTitle>
        <p className="text-sm">
          Safe to spend <span className="font-semibold tabular-nums">{money(data.safe_to_spend)}</span>
          <span className="text-muted-foreground">
            {' '}- {money(data.safe_per_day)} a day for {data.days_left} {data.days_left === 1 ? 'day' : 'days'}
          </span>
        </p>
        {data.net_left != null && (
          // All the spending envelopes together, the overspent ones taken off.
          <p className="text-sm" title="What all the spending envelopes have left together, overspending taken off">
            All envelopes{' '}
            <span className={`font-semibold tabular-nums ${data.net_left < 0 ? 'text-destructive' : 'text-emerald-700 dark:text-emerald-400'}`}>
              {money(Math.abs(data.net_left))} {data.net_left < 0 ? 'over' : 'under'}
            </span>
          </p>
        )}
      </CardHeader>
      <CardContent className="flex flex-col gap-4">
        <p className="text-xs text-muted-foreground">
          {data.base
            ? <>Budget {money(data.base.median)}, the median income of your last {data.base.months.length} months.
              {' '}Planned {data.assigned_percent}%{data.unassigned != null && data.unassigned > 0 ? `, ${money(data.unassigned)} not planned` : ''}.</>
            : <>No monthly budget yet (it needs income in 3 of the last 6 months): goals are amounts for now.</>}
          {data.unplanned_spent > 0 && <> Spent outside any envelope: {money(data.unplanned_spent)}.</>}
        </p>
        <ul className="flex flex-col gap-3">
          {data.envelopes.map((e) => <EnvelopeRow key={e.category} envelope={e} money={money} />)}
        </ul>
        <UnspentChart unspent={data.unspent} total={data.unspent_total} revealed={revealed} />
      </CardContent>
    </Card>
  );
}

function EnvelopeRow({ envelope: e, money }: { envelope: Envelope; money: (v: number) => string }) {
  const used = e.goal > 0 ? Math.min(e.spent / e.goal, 1) : 0;
  const over = e.left < 0;
  const status = e.kind === 'target'
    ? (e.left <= 0 ? 'Done' : `${money(e.left)} to go`)
    : over ? `${money(-e.left)} over` : `${money(e.left)} left`;
  const last = e.last_month;
  return (
    <li className="flex flex-col gap-1">
      <div className="flex flex-wrap items-baseline gap-x-2 text-sm">
        <span className="inline-block size-2.5 shrink-0 rounded-full ring-1 ring-border" style={{ background: e.color ?? undefined }} aria-hidden="true" />
        <span className="min-w-0 flex-1 truncate">{e.category}</span>
        {e.percent != null && <span className="text-xs text-muted-foreground tabular-nums">{Number(e.percent.toFixed(1))}%</span>}
        <span className={`tabular-nums ${over && e.kind === 'cap' ? 'font-medium text-destructive' : ''}`}>{status}</span>
        {e.per_day != null && e.per_day > 0 && <span className="text-xs text-muted-foreground tabular-nums">{money(e.per_day)}/day</span>}
      </div>
      <div className="h-1.5 overflow-hidden rounded-full bg-muted" role="img"
        aria-label={`${e.category}: ${money(e.spent)} of ${money(e.goal)}`}>
        <div className="h-full rounded-full" style={{ width: `${used * 100}%`, background: e.color ?? 'currentColor' }} />
      </div>
      <div className="flex flex-wrap justify-between gap-x-3 text-xs text-muted-foreground tabular-nums">
        <span>{money(e.spent)} of {money(e.goal)}</span>
        {last && e.kind === 'cap' && (
          <span>Last month: {last.left >= 0 ? `${money(last.left)} unspent` : `${money(-last.left)} over`}</span>
        )}
      </div>
    </li>
  );
}

/** What the spending envelopes had left at the end of each month: one bar a
 *  month, with how far the others went over in the tooltip. */
function UnspentChart({ unspent, total, revealed }: {
  unspent: { period_key: string; unspent: number; over: number }[]; total: number; revealed: boolean;
}) {
  const isDark = useIsDark();
  const t = chartTheme(isDark);
  const palette = usePalette();
  const written = amountsFor(revealed);
  const option = useMemo<EChartsOption>(() => ({
    backgroundColor: 'transparent',
    textStyle: { color: t.text },
    tooltip: {
      trigger: 'axis', confine: true, backgroundColor: t.tooltipBg, borderColor: t.tooltipBorder, textStyle: { color: t.text },
      formatter: (params) => {
        const i = (Array.isArray(params) ? params[0] : params).dataIndex as number;
        const u = unspent[i];
        return `${monthLabel(u.period_key)}<br/>Unspent: ${written.money(u.unspent)}`
          + (u.over > 0 ? `<br/>Over in others: ${written.money(u.over)}` : '');
      },
    },
    grid: { left: 4, right: 8, top: 8, bottom: 4, containLabel: true },
    xAxis: {
      // The year where it changes: the first bar is last year's month.
      type: 'category', data: unspent.map((u, i) => monthLabel(u.period_key).slice(0, 3)
        + (i === 0 || u.period_key.endsWith('-01') ? ` ${u.period_key.slice(2, 4)}` : '')),
      axisLine: { lineStyle: { color: t.grid } }, axisTick: { show: false }, axisLabel: { color: t.muted },
    },
    yAxis: { type: 'value', splitNumber: 2, splitLine: { lineStyle: { color: t.grid } }, axisLabel: { color: t.muted, formatter: written.axis } },
    series: [{
      name: 'Unspent', type: 'bar', data: unspent.map((u) => u.unspent), color: palette.cashSavings,
      barMaxWidth: 18, itemStyle: { borderRadius: [4, 4, 0, 0] },
    }],
  }), [unspent, t, palette, written]);
  return (
    <div className="flex flex-col gap-1 border-t pt-3">
      <p className="text-sm">
        Unspent, last 12 months <span className="font-semibold tabular-nums">{written.money(total)}</span>
        <span className="text-xs text-muted-foreground"> - what the spending envelopes had left at each month's end</span>
      </p>
      <ReactECharts option={option} className="w-full" style={{ height: 140 }} notMerge />
    </div>
  );
}
