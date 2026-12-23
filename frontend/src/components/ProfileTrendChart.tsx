import ReactECharts from 'echarts-for-react';
import { useMemo, useState } from 'react';
import type { EChartsOption } from 'echarts';
import { fmtMoney, fmtPct } from '../lib/format';
import { profileColors } from '../lib/profileColors';
import type { ProfileOverview, ProfileTrends, TrendMetric } from '../lib/types';
import { ChartTypeToggle } from './ChartTypeToggle';
import { useIsDark } from '@/lib/useIsDark';
import { chartTheme } from '@/lib/chartTheme';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';
import { ToggleGroup, ToggleGroupItem } from '@/components/ui/toggle-group';

const METRICS: { key: TrendMetric; label: string }[] = [
  { key: 'savings_rate', label: 'Share saved' }, { key: 'income', label: 'Income' },
  { key: 'expenses', label: 'Expenses' }, { key: 'net', label: 'Net savings' },
];
// With the colors, so that a line isn't known by its color alone.
const SYMBOLS = ['circle', 'rect', 'triangle', 'diamond'];
const LOWEST_SHARE = -1; // a month that spent many times its income would flatten all others

const monthName = (key: string) => new Date(`${key}-01T00:00:00`).toLocaleDateString(undefined, { month: 'short', year: 'numeric' });

/** One line per profile. Amounts only if all of them use the same currency. */
export function ProfileTrendChart({ trend, profiles }: { trend: ProfileTrends; profiles: ProfileOverview[] }) {
  const [chosen, setChosen] = useState<TrendMetric>('savings_rate');
  const [form, setForm] = useState('line');
  const isDark = useIsDark();
  const t = chartTheme(isDark);
  const colors = profileColors(isDark);
  const sameCurrency = new Set(profiles.map((p) => p.currency.code)).size === 1;
  const metric = sameCurrency ? chosen : 'savings_rate';
  const share = metric === 'savings_rate';
  const currency = profiles[0].currency;
  const months = trend.months.map((m, i) => monthName(m) + (i === trend.months.length - 1 ? ' (so far)' : ''));
  const write = (v: number | null | undefined) => (v === null || v === undefined ? '–' : share ? fmtPct(v) : fmtMoney(v, currency));
  const cutOff = share && trend.series.some((s) => s.savings_rate.some((v) => v !== null && v < LOWEST_SHARE));

  const option = useMemo<EChartsOption>(() => ({
    backgroundColor: 'transparent',
    textStyle: { color: t.text },
    tooltip: {
      trigger: 'axis',
      valueFormatter: (v) => write(v as number | null),
      backgroundColor: t.tooltipBg, borderColor: t.tooltipBorder, textStyle: { color: t.text }, confine: true,
    },
    legend: { type: 'scroll', bottom: 0, textStyle: { color: t.muted } },
    grid: { left: 0, right: 32, top: 16, bottom: 36, containLabel: true },
    xAxis: { type: 'category', data: months, boundaryGap: months.length === 1, axisLine: { lineStyle: { color: t.grid } }, axisLabel: { color: t.muted, hideOverlap: true, formatter: (m: string) => m.replace(' (so far)', '') } },
    yAxis: {
      type: 'value', splitLine: { lineStyle: { color: t.grid } },
      ...(cutOff && { min: LOWEST_SHARE, max: 1, interval: 0.5 }),
      axisLabel: { color: t.muted, formatter: (v: number) => (share ? `${Math.round(v * 100)}%` : fmtMoney(v, currency)) },
    },
    series: trend.series.slice(0, colors.length).map((s, i) => ({
      name: s.profile, type: 'line', data: s[metric], color: colors[i],
      symbol: SYMBOLS[i % SYMBOLS.length], symbolSize: 8, showSymbol: true, lineStyle: { width: 2 },
    })),
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }), [trend, profiles, metric, isDark]);

  return (
    <Card>
      <CardHeader className="flex flex-wrap items-center justify-between gap-3 space-y-0">
        <CardTitle className="text-sm font-semibold">Month by month</CardTitle>
        <div className="flex flex-wrap items-center gap-3">
          {sameCurrency && (
            <ToggleGroup type="single" variant="outline" size="sm" aria-label="Figure in the chart" value={metric} onValueChange={(v) => v && setChosen(v as TrendMetric)}>
              {METRICS.map((m) => <ToggleGroupItem key={m.key} value={m.key} className="px-2.5 text-xs">{m.label}</ToggleGroupItem>)}
            </ToggleGroup>
          )}
          <ChartTypeToggle value={form} onChange={setForm} options={[{ type: 'line', label: 'Line' }, { type: 'table', label: 'Table' }]} />
        </div>
      </CardHeader>
      <CardContent>
        {form === 'line' ? (
          <ReactECharts option={option} className="w-full" style={{ height: 320 }} notMerge />
        ) : (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Month</TableHead>
                {trend.series.map((s) => <TableHead key={s.profile} className="text-right">{s.profile}</TableHead>)}
              </TableRow>
            </TableHeader>
            <TableBody>
              {months.map((m, i) => (
                <TableRow key={m}>
                  <TableCell className="whitespace-nowrap">{m}</TableCell>
                  {trend.series.map((s) => <TableCell key={s.profile} className="text-right tabular-nums">{write(s[metric][i])}</TableCell>)}
                </TableRow>
              )).reverse()}
            </TableBody>
          </Table>
        )}
        <p className="mt-3 text-xs text-muted-foreground">
          {share && 'Share of each month\'s income, and money moved in from your other profiles, that was kept. A month where nothing came in has no point. '}
          {!sameCurrency && 'Your profiles use different currencies, so only the share saved can be compared. '}
          {form === 'line' && cutOff && 'Months below -100% go off the chart; the table has them. '}
          {form === 'line' && trend.series.length > colors.length && `The chart has the first ${colors.length} profiles; the table has all. `}
        </p>
      </CardContent>
    </Card>
  );
}
