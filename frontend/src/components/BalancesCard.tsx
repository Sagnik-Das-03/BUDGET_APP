import ReactECharts from 'echarts-for-react';
import { useMemo } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import type { EChartsOption } from 'echarts';
import { Landmark } from 'lucide-react';
import { api } from '../lib/api';
import { monthLabel } from '../lib/dates';
import { fmtMoney } from '../lib/format';
import { MASK, amountsFor } from '../lib/mask';
import { profileColors } from '../lib/profileColors';
import { useIsDark } from '@/lib/useIsDark';
import { chartTheme } from '@/lib/chartTheme';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';

/** What the tracked accounts hold now, and at each month's end. Not there
 *  until a balance is typed in under Settings. */
export function BalancesCard({ revealed, height = 260 }: { revealed: boolean; height?: number | string }) {
  const isDark = useIsDark();
  const t = chartTheme(isDark);
  const colors = profileColors(isDark);
  const written = amountsFor(revealed);
  const view = useQuery({ queryKey: ['balances'], queryFn: api.balances });
  const accounts = view.data?.accounts ?? [];
  const series = useMemo(() => view.data?.series ?? [], [view.data]);
  const money = (v: number) => (revealed ? fmtMoney(v) : MASK);

  const option = useMemo<EChartsOption>(() => {
    // Every account's points, on one row of months; the last point is today.
    const months = [...new Set(series.flatMap((s) => s.points.map((p) => p.month)))].sort();
    const at = (s: typeof series[number], m: string) => s.points.find((p) => p.month === m)?.balance ?? null;
    const lines = series.map((s, i) => ({
      name: s.account, type: 'line' as const, data: months.map((m) => at(s, m)), color: colors[i % colors.length],
      lineStyle: { width: 2 }, symbolSize: 8, showSymbol: months.length <= 1,
    }));
    const total = series.length > 1 ? [{
      name: 'Total', type: 'line' as const, color: t.muted, lineStyle: { width: 2, type: 'dashed' as const }, symbolSize: 8, showSymbol: false,
      data: months.map((m) => series.every((s) => at(s, m) === null) ? null
        : Math.round(series.reduce((sum, s) => sum + (at(s, m) ?? 0), 0) * 100) / 100),
    }] : [];
    return {
      backgroundColor: 'transparent', textStyle: { color: t.text }, animationDuration: 250,
      tooltip: {
        trigger: 'axis', confine: true, valueFormatter: (v) => (v == null ? '–' : written.money(v as number)),
        backgroundColor: t.tooltipBg, borderColor: t.tooltipBorder, textStyle: { color: t.text },
      },
      legend: series.length > 1 ? { bottom: 0, textStyle: { color: t.muted } } : undefined,
      grid: { left: 4, right: 12, top: 12, bottom: series.length > 1 ? 32 : 8, containLabel: true },
      xAxis: { type: 'category', data: months.map((m, i) => (i === months.length - 1 ? 'Now' : monthLabel(m).slice(0, 3))),
        axisLine: { lineStyle: { color: t.grid } }, axisLabel: { color: t.muted } },
      yAxis: { type: 'value', splitNumber: 4, scale: true, splitLine: { lineStyle: { color: t.grid } }, axisLabel: { color: t.muted, formatter: written.axis } },
      series: [...lines, ...total],
    };
  }, [series, t, colors, written]);

  if (!accounts.length) return null;
  return (
    <Card>
      <CardHeader className="gap-2 pr-20">
        <CardTitle className="flex items-center gap-2 text-sm font-semibold"><Landmark className="size-4 text-primary" /> Balances</CardTitle>
        <div className="flex flex-wrap items-baseline gap-x-6 gap-y-1 text-sm">
          {accounts.length > 1 && (
            <span><span className="text-muted-foreground">Total </span><span className="text-lg font-semibold tabular-nums">{money(view.data!.total!)}</span></span>
          )}
          {accounts.map((a, i) => (
            <span key={a.account} title={`Worked out from ${fmtMoney(a.checked.balance)} on ${a.checked.date}`}>
              <span className="mr-1.5 inline-block size-2.5 rounded-full align-middle" style={{ background: colors[i % colors.length] }} />
              <span className="text-muted-foreground">{a.account} </span>
              <span className="font-semibold tabular-nums">{money(a.balance)}</span>
            </span>
          ))}
        </div>
      </CardHeader>
      <CardContent>
        <ReactECharts option={option} style={{ height }} notMerge />
        <p className="mt-2 text-xs text-muted-foreground">
          Worked out from the balances you typed in, plus your transactions since. <Link to="/settings?tab=accounts" className="underline underline-offset-2">Update them</Link> now and then.
        </p>
      </CardContent>
    </Card>
  );
}
