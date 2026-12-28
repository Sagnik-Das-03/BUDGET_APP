import ReactECharts from 'echarts-for-react';
import { useMemo } from 'react';
import type { EChartsOption } from 'echarts';
import { fmtMoney, fmtPct } from '../lib/format';
import { colorsFor, profileColors } from '../lib/profileColors';
import type { ProfileOverview, ProfileTrends, TrendMetric } from '../lib/types';
import { ChartTypeToggle } from './ChartTypeToggle';
import { useLocalStorage } from '../lib/useLocalStorage';
import { useIsDark } from '@/lib/useIsDark';
import { chartTheme } from '@/lib/chartTheme';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';
import { ToggleGroup, ToggleGroupItem } from '@/components/ui/toggle-group';

const METRICS: { key: TrendMetric; label: string }[] = [
  { key: 'savings_rate', label: 'Share saved' }, { key: 'income', label: 'Income' },
  { key: 'expenses', label: 'Expenses' }, { key: 'net', label: 'Net savings' }, { key: 'net_worth', label: 'Net worth' },
];
// With the colors, so that a line isn't known by its color alone.
const SYMBOLS = ['circle', 'rect', 'triangle', 'diamond'];
const LOWEST_SHARE = -1; // a month that spent many times its income would flatten all others
const FORMS = [{ type: 'line', label: 'Line' }, { type: 'bar', label: 'Bar' }, { type: 'hbar', label: 'H-Bar' }, { type: 'table', label: 'Table' }];
const BAR_ROW = 10; // height per bar in H-Bar, so that every month stays readable

const monthName = (key: string) => new Date(`${key}-01T00:00:00`).toLocaleDateString(undefined, { month: 'short', year: 'numeric' });

/** One line per profile. Amounts only if all of them use the same currency. */
export function ProfileTrendChart({ trend, profiles }: { trend: ProfileTrends; profiles: ProfileOverview[] }) {
  // Remembered, whichever profile is open: this page is about all of them.
  const [chosen, setChosen] = useLocalStorage<TrendMetric>('account.trend.metric', 'savings_rate', { shared: true });
  const [stored, setForm] = useLocalStorage('account.trend.form', 'line', { shared: true });
  const form = FORMS.some((f) => f.type === stored) ? stored : 'line';
  const bars = form === 'bar' || form === 'hbar';
  const flip = form === 'hbar';
  const isDark = useIsDark();
  const t = chartTheme(isDark);
  const colors = profileColors(isDark);
  const colorOf = colorsFor(profiles, isDark);
  const sameCurrency = new Set(profiles.map((p) => p.currency.code)).size === 1;
  const metric = sameCurrency && METRICS.some((m) => m.key === chosen) ? chosen : 'savings_rate';
  const share = metric === 'savings_rate';
  const currency = profiles[0].currency;
  const months = trend.months.map((m, i) => monthName(m) + (i === trend.months.length - 1 ? ' (so far)' : ''));
  const write = (v: number | null | undefined) => (v === null || v === undefined ? '–' : share ? fmtPct(v) : fmtMoney(v, currency));
  const cutOff = share && trend.series.some((s) => s.savings_rate.some((v) => v !== null && v < LOWEST_SHARE));

  const shown = trend.series.slice(0, colors.length);
  const option = useMemo<EChartsOption>(() => {
    const monthAxis = {
      type: 'category' as const, data: months, boundaryGap: bars || months.length === 1, inverse: flip, axisTick: { show: false },
      axisLine: { lineStyle: { color: t.grid } },
      axisLabel: { color: t.muted, hideOverlap: true, formatter: (m: string) => m.replace(' (so far)', '') },
    };
    const valueAxis = {
      type: 'value' as const, splitLine: { lineStyle: { color: t.grid } }, splitNumber: 4,
      ...(cutOff && { min: LOWEST_SHARE, max: share ? Math.max(1, ...shown.flatMap((s) => s.savings_rate.map((v) => v ?? 0))) : undefined }),
      axisLabel: { color: t.muted, formatter: (v: number) => (share ? `${Math.round(v * 100)}%` : fmtMoney(v, currency)) },
    };
    // A bar's end is rounded on its data side: up or right for gains, down or left for losses.
    const ends = (v: number | null) => {
      const r = v !== null && v < 0;
      return flip ? (r ? [4, 0, 0, 4] : [0, 4, 4, 0]) : (r ? [0, 0, 4, 4] : [4, 4, 0, 0]);
    };
    return {
      backgroundColor: 'transparent',
      textStyle: { color: t.text },
      tooltip: {
        trigger: 'axis', axisPointer: { type: bars ? 'shadow' : 'line' },
        // A bar cut at -100% still says what the month really was.
        formatter: (ps: unknown) => {
          const list = ps as { axisValue: string; marker: string; seriesName: string; value: number | null; data: { real?: number | null } | number | null }[];
          return `${list[0]?.axisValue ?? ''}<br/>` + list.map((p) => {
            const v = p.data !== null && typeof p.data === 'object' && 'real' in p.data ? p.data.real : p.value;
            return `${p.marker}${p.seriesName.replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`)} <b style="float:right;margin-left:16px">${write(v)}</b>`;
          }).join('<br/>');
        },
        backgroundColor: t.tooltipBg, borderColor: t.tooltipBorder, textStyle: { color: t.text }, confine: true,
      },
      legend: { type: 'scroll', bottom: 0, textStyle: { color: t.muted }, ...(bars && { icon: 'roundRect' }) },
      grid: { left: flip ? 8 : 0, right: 32, top: 16, bottom: 36, containLabel: true }, // room for the month names' first letter
      xAxis: flip ? valueAxis : monthAxis,
      yAxis: flip ? monthAxis : valueAxis,
      series: shown.map((s, i) => bars ? {
        name: s.profile, type: 'bar' as const, color: colorOf(s.profile), barMaxWidth: 18, barGap: '20%', barCategoryGap: '30%',
        data: s[metric].map((v) => ({ value: v === null ? null : cutOff ? Math.max(v, LOWEST_SHARE) : v, real: v, itemStyle: { borderRadius: ends(v) } })),
      } : {
        name: s.profile, type: 'line' as const, data: s[metric], color: colorOf(s.profile),
        symbol: SYMBOLS[i % SYMBOLS.length], symbolSize: 8, showSymbol: true, lineStyle: { width: 2 },
      }),
    } as EChartsOption;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [trend, profiles, metric, form, isDark]);
  const height = flip ? Math.max(320, months.length * (shown.length * BAR_ROW + 14) + 60) : 320;

  return (
    <Card>
      <CardHeader className="flex flex-wrap items-center justify-between gap-3 space-y-0">
        <CardTitle className="text-sm font-semibold">Month by month</CardTitle>
        <div className="flex flex-wrap items-center gap-3">
          {sameCurrency && (
            <ToggleGroup type="single" variant="outline" size="sm" className="h-auto flex-wrap" aria-label="Figure in the chart" value={metric} onValueChange={(v) => v && setChosen(v as TrendMetric)}>
              {METRICS.map((m) => <ToggleGroupItem key={m.key} value={m.key} className="px-2.5 text-xs">{m.label}</ToggleGroupItem>)}
            </ToggleGroup>
          )}
          <ChartTypeToggle value={form} onChange={setForm} options={FORMS} />
        </div>
      </CardHeader>
      <CardContent>
        {form !== 'table' ? (
          <ReactECharts option={option} className="w-full" style={{ height }} notMerge />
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
          {form !== 'table' && cutOff && (bars ? 'Months below -100% are cut at -100%; the table has them. ' : 'Months below -100% go off the chart; the table has them. ')}
          {form !== 'table' && trend.series.length > colors.length && `The chart has the first ${colors.length} profiles; the table has all. `}
        </p>
      </CardContent>
    </Card>
  );
}
