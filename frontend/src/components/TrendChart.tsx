import ReactECharts from 'echarts-for-react';
import { useMemo } from 'react';
import type { EChartsOption } from 'echarts';
import { monthLabel, weekBounds } from '../lib/dates';
import { amountsFor } from '../lib/mask';
import type { TrendForRange, TrendRow } from '../lib/types';
import { usePalette } from '../lib/usePalette';
import { ChartTypeToggle } from './ChartTypeToggle';
import { useLocalStorage } from '../lib/useLocalStorage';
import { useIsDark } from '@/lib/useIsDark';
import { chartTheme } from '@/lib/chartTheme';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';

const GRANULARITY_TITLE: Record<string, string> = {
  daily: 'Day by day, this week',
  weekly: 'Week by week, this month',
  monthly: 'Month by month, this year',
  yearly: 'Year by year',
};

const day = (iso: string) => new Date(`${iso}T00:00:00`);

/** "14 – 20 Dec" says more than "2026-W51". */
function rowLabel(row: TrendRow): string {
  if (row.day) return day(row.day).toLocaleDateString(undefined, { weekday: 'short', day: 'numeric' });
  if (row.week_key) {
    const { date_from, date_to } = weekBounds(row.week_key);
    return new Intl.DateTimeFormat(undefined, { day: 'numeric', month: 'short' }).formatRange(day(date_from), day(date_to));
  }
  return row.period_key ? monthLabel(row.period_key).slice(0, 3) : String(row.year ?? '');
}

export function TrendChart({ data, revealed, height = 320 }: { data: TrendForRange | undefined; revealed: boolean; height?: number | string }) {
  const [type, setType] = useLocalStorage('dashboard.chartType.trend', 'line');
  const isDark = useIsDark();
  const t = chartTheme(isDark);
  const palette = usePalette();
  const written = amountsFor(revealed);

  const option = useMemo<EChartsOption>(() => {
    const rows = data?.rows ?? [];
    const labels = rows.map(rowLabel);
    const seriesType: 'bar' | 'line' = type === 'bar' ? 'bar' : 'line';
    const mk = (name: string, values: number[], color: string) => ({
      name, type: seriesType, data: values, color,
      smooth: seriesType === 'line' ? 0.2 : undefined,
      lineStyle: { width: 2 }, symbolSize: 6,
    });
    return {
      backgroundColor: 'transparent',
      textStyle: { color: t.text },
      tooltip: {
        trigger: 'axis', confine: true, valueFormatter: (v) => written.money(v as number),
        backgroundColor: t.tooltipBg,
        borderColor: t.tooltipBorder,
        textStyle: { color: t.text },
      },
      legend: { bottom: 0, textStyle: { color: t.muted } },
      grid: { left: 4, right: 12, top: 12, bottom: 32, containLabel: true },
      xAxis: { type: 'category', data: labels, axisLine: { lineStyle: { color: t.grid } }, axisLabel: { color: t.muted } },
      yAxis: { type: 'value', splitNumber: 4, splitLine: { lineStyle: { color: t.grid } }, axisLabel: { color: t.muted, formatter: written.axis } },
      series: [
        mk('Income', rows.map((r) => r.income), palette.income),
        mk('Expenses', rows.map((r) => r.expenses), palette.expenses),
        mk('Net Savings', rows.map((r) => r.net), palette.net),
      ],
    };
  }, [data, type, t, palette, written]);

  return (
    <Card>
      <CardHeader className="flex min-h-8 flex-row flex-wrap items-center gap-3 pr-20">
        <CardTitle className="text-sm font-semibold">{data ? GRANULARITY_TITLE[data.granularity] : 'Trend'}</CardTitle>
        <ChartTypeToggle
          value={type}
          onChange={setType}
          options={[{ type: 'line', label: 'Line' }, { type: 'bar', label: 'Bar' }]}
        />
      </CardHeader>
      <CardContent>
        <ReactECharts option={option} className="w-full" style={{ height }} notMerge />
      </CardContent>
    </Card>
  );
}
