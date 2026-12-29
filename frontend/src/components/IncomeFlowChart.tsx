import ReactECharts from 'echarts-for-react';
import { useMemo } from 'react';
import type { EChartsOption } from 'echarts';
import { ArrowDownUp } from 'lucide-react';
import type { MonthlyBreakdownRow } from '../lib/types';
import { monthLabel } from '../lib/dates';
import { amountsFor } from '../lib/mask';
import { useIsDark } from '@/lib/useIsDark';
import { chartTheme } from '@/lib/chartTheme';
import { usePalette } from '@/lib/usePalette';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';

const MONTHS = 12;

/** Where each month's income went: spending, savings, investments, money set
 *  aside in a group of your own, and what was left, stacked, with income as a
 *  line on the same scale. A month that spent more than came in shows its
 *  stack above the line; the tooltip says by how much. */
export function IncomeFlowChart({ rows, revealed, height = 300 }: {
  rows: MonthlyBreakdownRow[] | undefined; revealed: boolean; height?: number | string;
}) {
  const isDark = useIsDark();
  const t = chartTheme(isDark);
  const palette = usePalette();
  const written = amountsFor(revealed);
  const months = useMemo(() => (rows ?? []).slice(-MONTHS), [rows]);

  const option = useMemo<EChartsOption>(() => {
    const left = (r: MonthlyBreakdownRow) => r.income - r.expenses - r.sip - r.cash_savings - (r.other ?? 0);
    const bar = (name: string, values: number[], color: string) => ({
      name, type: 'bar' as const, stack: 'went', data: values, color, barMaxWidth: 28,
      itemStyle: { borderColor: t.tooltipBg, borderWidth: 1 },
      emphasis: { focus: 'series' as const },
    });
    const hasOther = months.some((r) => (r.other ?? 0) > 0);
    return {
      backgroundColor: 'transparent',
      textStyle: { color: t.text },
      tooltip: {
        trigger: 'axis', confine: true, backgroundColor: t.tooltipBg, borderColor: t.tooltipBorder, textStyle: { color: t.text },
        axisPointer: { type: 'shadow' },
        formatter: (params) => {
          const r = months[(Array.isArray(params) ? params[0] : params).dataIndex as number];
          const rest = left(r);
          const line = (label: string, v: number) => `${label}: ${written.money(v)}`;
          return [
            `<b>${monthLabel(r.period_key)}</b>`, line('Income', r.income), line('Spent', r.expenses),
            line('Saved', r.cash_savings), line('Invested', r.sip),
            ...(hasOther ? [line('Set aside, own groups', r.other ?? 0)] : []),
            rest >= 0 ? line('Left', rest) : line('Over income by', -rest),
          ].join('<br/>');
        },
      },
      legend: { bottom: 0, textStyle: { color: t.muted } },
      grid: { left: 4, right: 12, top: 12, bottom: 32, containLabel: true },
      xAxis: {
        type: 'category', data: months.map((r) => `${monthLabel(r.period_key).slice(0, 3)} ${r.period_key.slice(2, 4)}`),
        axisLine: { lineStyle: { color: t.grid } }, axisLabel: { color: t.muted },
      },
      yAxis: { type: 'value', splitNumber: 4, splitLine: { lineStyle: { color: t.grid } }, axisLabel: { color: t.muted, formatter: written.axis } },
      series: [
        bar('Spent', months.map((r) => r.expenses), palette.expenses),
        bar('Invested', months.map((r) => r.sip), palette.sip),
        bar('Saved', months.map((r) => r.cash_savings), palette.cashSavings),
        ...(hasOther ? [bar('Set aside, own groups', months.map((r) => r.other ?? 0), palette.goal)] : []),
        { ...bar('Left', months.map((r) => Math.max(left(r), 0)), palette.net), itemStyle: { borderColor: t.tooltipBg, borderWidth: 1, borderRadius: [4, 4, 0, 0] } },
        {
          name: 'Income', type: 'line', data: months.map((r) => r.income), color: palette.income,
          lineStyle: { width: 2 }, symbolSize: 8, z: 3,
        },
      ],
    };
  }, [months, t, palette, written]);

  return (
    <Card>
      <CardHeader className="flex min-h-8 flex-row items-center gap-3 pr-20">
        <CardTitle className="flex items-center gap-2 text-sm font-semibold">
          <ArrowDownUp className="size-4 text-primary" aria-hidden="true" /> Where income went, last {Math.min(MONTHS, months.length)} months
        </CardTitle>
      </CardHeader>
      <CardContent>
        <ReactECharts option={option} className="w-full" style={{ height }} notMerge />
      </CardContent>
    </Card>
  );
}
