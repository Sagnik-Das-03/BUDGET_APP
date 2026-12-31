import ReactECharts from '@/lib/echarts';
import { useMemo } from 'react';
import type { EChartsOption } from 'echarts';
import { ArrowDownUp } from 'lucide-react';
import type { MonthlyBreakdownRow } from '../lib/types';
import { monthLabel } from '../lib/dates';
import { fmtPct } from '../lib/format';
import { amountsFor } from '../lib/mask';
import { averages, flowMonths, partsShown, setAsideShare, share, type FlowMonth, type PartKey } from '../lib/incomeFlow';
import { useLocalStorage } from '../lib/useLocalStorage';
import { useIsDark } from '@/lib/useIsDark';
import { chartTheme } from '@/lib/chartTheme';
import { usePalette } from '@/lib/usePalette';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Table, TableBody, TableCell, TableFooter, TableHead, TableHeader, TableRow } from '@/components/ui/table';
import { ChartTypeToggle } from './ChartTypeToggle';

const MONTHS = 12;

/** Amounts: stacked, with income as a line on the same scale. Share: each
 *  part as a share of that month's income. Trend: each part as its own line.
 *  Table: the numbers. Kept per profile. */
const VIEWS = [
  { type: 'amounts', label: 'Amounts' },
  { type: 'share', label: 'Share' },
  { type: 'trend', label: 'Trend' },
  { type: 'table', label: 'Table' },
];

/** Where each month's income went: spending, savings, investments, money set
 *  aside in a group of your own, and what was left. A month that spent more
 *  than came in shows its stack above the income line (over 100% in Share);
 *  the tooltip and the table say by how much. */
export function IncomeFlowChart({ rows, revealed, height = 300 }: {
  rows: MonthlyBreakdownRow[] | undefined; revealed: boolean; height?: number | string;
}) {
  const isDark = useIsDark();
  const t = chartTheme(isDark);
  const palette = usePalette();
  const written = amountsFor(revealed);
  const [view, setView] = useLocalStorage('dashboard.income-flow.view', 'amounts');
  const months = useMemo(() => flowMonths((rows ?? []).slice(-MONTHS)), [rows]);
  const parts = useMemo(() => partsShown(months), [months]);

  const option = useMemo<EChartsOption>(() => {
    const color: Record<PartKey, string> = {
      spent: palette.expenses, invested: palette.sip, saved: palette.cashSavings, other: palette.goal, left: palette.net };
    const amount = (m: FlowMonth, key: PartKey) => (key === 'left' ? Math.max(m.left, 0) : m[key]);
    const asShare = view === 'share';
    const value = (m: FlowMonth, key: PartKey) => {
      if (!asShare) return amount(m, key);
      const s = share(m, key);
      return s === null ? null : Math.round(s * 1000) / 10;
    };
    const stacked = view !== 'trend';
    const series = parts.map((p, i) => {
      const data = months.map((m) => value(m, p.key));
      return stacked
        ? {
          name: p.name, type: 'bar' as const, stack: 'went', data, color: color[p.key], barMaxWidth: 28,
          // A 2px gap between the parts, and the top part's end rounded.
          itemStyle: { borderColor: t.tooltipBg, borderWidth: 1, ...(i === parts.length - 1 ? { borderRadius: [4, 4, 0, 0] } : {}) },
          emphasis: { focus: 'series' as const },
        }
        : { name: p.name, type: 'line' as const, data, color: color[p.key], lineStyle: { width: 2 }, symbolSize: 8, showSymbol: months.length <= 1 };
    });
    const income = asShare ? [] : [{
      name: 'Income', type: 'line' as const, data: months.map((m) => m.income), color: palette.income,
      lineStyle: { width: 2 }, symbolSize: 8, z: 3, ...(stacked ? {} : { showSymbol: months.length <= 1 }),
    }];
    const pct = (v: number) => `${v}%`;
    return {
      backgroundColor: 'transparent',
      textStyle: { color: t.text },
      tooltip: {
        trigger: 'axis', confine: true, backgroundColor: t.tooltipBg, borderColor: t.tooltipBorder, textStyle: { color: t.text },
        axisPointer: { type: stacked ? 'shadow' : 'line' },
        formatter: (params) => {
          const m = months[(Array.isArray(params) ? params[0] : params).dataIndex as number];
          const line = (label: string, v: number, key?: PartKey) => {
            const s = key && share(m, key);
            return `${label}: ${written.money(v)}${s != null ? ` <span style="opacity:.7">${fmtPct(s)}</span>` : ''}`;
          };
          return [
            `<b>${monthLabel(m.period_key)}</b>`, line('Income', m.income),
            ...parts.filter((p) => p.key !== 'left').map((p) => line(p.name, m[p.key], p.key)),
            m.left >= 0 ? line('Left', m.left, 'left') : line('Over income by', -m.left),
          ].join('<br/>');
        },
      },
      legend: { bottom: 0, textStyle: { color: t.muted } },
      grid: { left: 4, right: 12, top: 12, bottom: 32, containLabel: true },
      xAxis: {
        type: 'category', data: months.map((m) => `${monthLabel(m.period_key).slice(0, 3)} ${m.period_key.slice(2, 4)}`),
        axisLine: { lineStyle: { color: t.grid } }, axisLabel: { color: t.muted },
      },
      yAxis: {
        type: 'value', splitNumber: 4, splitLine: { lineStyle: { color: t.grid } },
        // Steps of 25%, up to 100% or past it for a month that spent more than came in.
        ...(asShare ? { interval: 25, max: (v: { max: number }) => Math.max(100, Math.ceil(v.max / 25) * 25) } : {}),
        axisLabel: { color: t.muted, formatter: asShare ? pct : written.axis },
      },
      series: [...series, ...income],
    };
  }, [months, parts, view, t, palette, written]);

  return (
    <Card>
      <CardHeader className="flex min-h-8 flex-row flex-wrap items-center justify-between gap-x-4 gap-y-2 pr-20">
        <CardTitle className="flex items-center gap-2 text-sm font-semibold">
          <ArrowDownUp className="size-4 text-primary" aria-hidden="true" /> Where income went, last {Math.min(MONTHS, months.length)} months
        </CardTitle>
        <ChartTypeToggle value={view} onChange={setView} options={VIEWS} />
      </CardHeader>
      <CardContent>
        {view === 'table'
          ? <FlowTable months={months} parts={parts} money={written.money} height={height} />
          : <ReactECharts option={option} className="w-full" style={{ height }} notMerge />}
      </CardContent>
    </Card>
  );
}

function FlowTable({ months, parts, money, height }: {
  months: FlowMonth[]; parts: ReturnType<typeof partsShown>; money: (v: number) => string; height: number | string;
}) {
  const avg = averages(months);
  const shown = parts.filter((p) => p.key !== 'left');
  const left = (m: Omit<FlowMonth, 'period_key'>) => (m.left < 0
    ? <span className="text-destructive">−{money(-m.left)}</span> : money(m.left));
  const pct = (m: Omit<FlowMonth, 'period_key'>) => {
    const s = setAsideShare(m);
    return s === null ? '–' : fmtPct(s);
  };
  return (
    <div className="overflow-auto" style={{ maxHeight: height }} tabIndex={0} role="region" aria-label="Where income went, by month">
      <Table className="tabular-nums text-xs [&_td]:px-1.5 [&_th]:px-1.5">
        <TableHeader className="sticky top-0 bg-card">
          <TableRow>
            <TableHead>Month</TableHead>
            <TableHead className="text-right">Income</TableHead>
            {shown.map((p) => <TableHead key={p.key} className="text-right">{p.name}</TableHead>)}
            <TableHead className="text-right">Left</TableHead>
            <TableHead className="text-right" title="Saved, invested and set aside, as a share of income">Put aside</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {[...months].reverse().map((m) => (
            <TableRow key={m.period_key}>
              <TableCell className="whitespace-nowrap">{monthLabel(m.period_key).slice(0, 3)} {m.period_key.slice(0, 4)}</TableCell>
              <TableCell className="text-right">{money(m.income)}</TableCell>
              {shown.map((p) => <TableCell key={p.key} className="text-right">{money(m[p.key])}</TableCell>)}
              <TableCell className="text-right">{left(m)}</TableCell>
              <TableCell className="text-right">{pct(m)}</TableCell>
            </TableRow>
          ))}
        </TableBody>
        {avg && months.length > 1 && (
          <TableFooter>
            <TableRow>
              <TableCell>Average</TableCell>
              <TableCell className="text-right">{money(avg.income)}</TableCell>
              {shown.map((p) => <TableCell key={p.key} className="text-right">{money(avg[p.key])}</TableCell>)}
              <TableCell className="text-right">{left(avg)}</TableCell>
              <TableCell className="text-right">{pct(avg)}</TableCell>
            </TableRow>
          </TableFooter>
        )}
      </Table>
    </div>
  );
}
