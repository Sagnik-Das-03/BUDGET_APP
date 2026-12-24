import ReactECharts from 'echarts-for-react';
import { useMemo } from 'react';
import type { EChartsOption } from 'echarts';
import { monthLabel, quarterLabel, quartersFrom, shiftMonthValue, weekBounds } from '../lib/dates';
import { amountsFor } from '../lib/mask';
import type { MonthlyBreakdownRow, TrendForRange, TrendRow } from '../lib/types';
import { useFinancialYear, yearName, yearOf } from '../lib/yearKind';
import { YearKindToggle } from './YearKindToggle';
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

type Point = { label: string; income: number | null; expenses: number | null; net: number | null };

/** The year's months added up into its four quarters; a quarter not reached yet stays empty. */
export function byQuarter(rows: TrendRow[], start: string, fy: boolean): Point[] {
  return quartersFrom(start).map((first) => {
    const months = new Set([0, 1, 2].map((n) => shiftMonthValue(first, n)));
    const inside = rows.filter((r) => r.period_key && months.has(r.period_key));
    const sum = (k: 'income' | 'expenses' | 'net') =>
      inside.length ? Math.round(inside.reduce((total, r) => total + r[k], 0) * 100) / 100 : null;
    return { label: quarterLabel(first, fy), income: sum('income'), expenses: sum('expenses'), net: sum('net') };
  });
}

/** All months added up by financial year. */
function byFinancialYear(months: MonthlyBreakdownRow[]): Point[] {
  const years = new Map<string, Point>();
  for (const m of months) {
    const key = yearOf(m.period_key, true);
    const p = years.get(key) ?? { label: yearName(key, true), income: 0, expenses: 0, net: 0 };
    p.income! += m.income; p.expenses! += m.expenses; p.net! += m.net;
    years.set(key, p);
  }
  const round = (v: number | null) => (v === null ? null : Math.round(v * 100) / 100);
  return [...years.keys()].sort().map((k) => {
    const p = years.get(k)!;
    return { label: p.label, income: round(p.income), expenses: round(p.expenses), net: round(p.net) };
  });
}

/** `quarters`: the year shown (its first month, and whether it is a financial year), so
 *  its months can also be seen as quarters. */
export function TrendChart({ data, revealed, height = 320, quarters, title, months }: {
  data: TrendForRange | undefined; revealed: boolean; height?: number | string; quarters?: { start: string; fy: boolean }; title?: string;
  /** Every month, so year by year can also be counted in financial years. */
  months?: MonthlyBreakdownRow[];
}) {
  const financial = useFinancialYear();
  const byFy = financial && data?.granularity === 'yearly' && !!months?.length;
  const [type, setType] = useLocalStorage('dashboard.chartType.trend', 'line');
  const [split, setSplit] = useLocalStorage('dashboard.trend.split', 'months');
  const quarterly = !!quarters && split === 'quarters' && data?.granularity === 'monthly';
  const isDark = useIsDark();
  const t = chartTheme(isDark);
  const palette = usePalette();
  const written = amountsFor(revealed);

  const option = useMemo<EChartsOption>(() => {
    const points: Point[] = quarterly
      ? byQuarter(data!.rows, quarters!.start, quarters!.fy)
      : byFy ? byFinancialYear(months!)
      : (data?.rows ?? []).map((r) => ({ label: rowLabel(r), income: r.income, expenses: r.expenses, net: r.net }));
    const labels = points.map((p) => p.label);
    const seriesType: 'bar' | 'line' = type === 'bar' ? 'bar' : 'line';
    const mk = (name: string, values: (number | null)[], color: string) => ({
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
      xAxis: { type: 'category', data: labels, axisLine: { lineStyle: { color: t.grid } }, axisLabel: { color: t.muted, ...(quarterly && { interval: 0, formatter: (v: string) => v.replace(' (', '\n(') }) } },
      yAxis: { type: 'value', splitNumber: 4, splitLine: { lineStyle: { color: t.grid } }, axisLabel: { color: t.muted, formatter: written.axis } },
      series: [
        mk('Income', points.map((p) => p.income), palette.income),
        mk('Expenses', points.map((p) => p.expenses), palette.expenses),
        mk('Net Savings', points.map((p) => p.net), palette.net),
      ],
    };
  }, [data, type, t, palette, written, quarterly, quarters, byFy, months]);

  return (
    <Card>
      <CardHeader className="flex min-h-8 flex-row flex-wrap items-center gap-3 pr-20">
        <CardTitle className="text-sm font-semibold">
          {title ?? (quarters && data?.granularity === 'monthly'
            ? `${quarterly ? 'Quarter by quarter' : 'Month by month'}, this ${quarters.fy ? 'financial year' : 'year'}`
            : byFy ? 'Year by year, April to March'
            : data ? GRANULARITY_TITLE[data.granularity] : 'Trend')}
        </CardTitle>
        {data?.granularity === 'yearly' && !!months?.length && <YearKindToggle />}
        {quarters && data?.granularity === 'monthly' && (
          <ChartTypeToggle
            value={split}
            onChange={setSplit}
            options={[{ type: 'months', label: 'Months' }, { type: 'quarters', label: 'Quarters' }]}
          />
        )}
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
