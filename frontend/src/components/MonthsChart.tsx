import ReactECharts from 'echarts-for-react';
import { useMemo, useRef, useState, type ReactNode } from 'react';
import { useNavigate } from 'react-router-dom';
import type { EChartsOption } from 'echarts';
import { ChevronLeft, ChevronRight, Minus, Plus } from 'lucide-react';
import type { MonthlyBreakdownRow } from '../lib/types';
import { monthLabel, monthSpan, shiftMonthValue, thisMonthValue } from '../lib/dates';
import { useZoomGesture } from '../lib/useZoomGesture';
import { useFinancialYear, yearMonths, yearName, yearOf } from '../lib/yearKind';
import { YearKindToggle } from './YearKindToggle';
import { useIsDark } from '@/lib/useIsDark';
import { chartTheme } from '@/lib/chartTheme';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';

/** How many months are in view at each zoom; the first shows whole years. */
const SPANS = [0, 36, 12];
const YEARS = 0, THREE = 1, YEAR = 2;
const short = (month: string) => `${monthLabel(month).slice(0, 3)} ${month.slice(0, 4)}`;

/** One figure as a bar per month, or per year when zoomed out. Opens on the
 * last twelve months: ten years of months don't fit side by side. Pressing a
 * year zooms in on it, pressing a month opens its transactions. */
export function MonthsChart({ title, controls, rows, value, format, axis, colors, summary, floor, focus, height = 260 }: {
  title: ReactNode;
  controls?: ReactNode;
  rows: MonthlyBreakdownRow[];
  /** The figure for these months together. Null: there is none. */
  value: (months: MonthlyBreakdownRow[]) => number | null;
  format: (v: number) => string;
  axis: (v: number) => string;
  colors: { up: string; down: string };
  /** A line about the full months in view, and as many before them if there are. */
  summary?: (months: MonthlyBreakdownRow[], before: MonthlyBreakdownRow[] | null, beforeWhen: string) => ReactNode;
  /** The axis goes no lower than this; a bar beyond it is cut off. */
  floor?: number;
  /** A month of the period picked on the Dashboard: the chart goes to its year, and follows when it changes. */
  focus?: string | null;
  height?: number | string;
}) {
  const navigate = useNavigate();
  const t = chartTheme(useIsDark());
  const box = useRef<HTMLDivElement>(null);
  const [zoom, setZoom] = useState(YEAR);
  const [chosenEnd, setEnd] = useState<string | null>(null);
  const fy = useFinancialYear();

  const byMonth = useMemo(() => new Map(rows.map((r) => [r.period_key, r])), [rows]);
  const first = rows[0]?.period_key ?? thisMonthValue();
  const last = rows[rows.length - 1]?.period_key ?? first;
  const severalYears = yearOf(first, fy) !== yearOf(last, fy);
  // Follows the Dashboard's period, and can still be moved from there.
  const [followed, setFollowed] = useState<string | null | undefined>(undefined);
  if (focus !== followed) {
    setFollowed(focus);
    const yearEnd = focus ? yearMonths(yearOf(focus, fy), fy)[1] : null;
    setEnd(yearEnd && yearEnd < last ? yearEnd : null);
    setZoom(YEAR);
  }
  const end = chosenEnd ?? last;
  const start = zoom === YEARS ? yearMonths(yearOf(first, fy), fy)[0] : shiftMonthValue(end, 1 - SPANS[zoom]);
  const months = useMemo(() => {
    const out: string[] = [];
    for (let m = start; m <= (zoom === YEARS ? last : end); m = shiftMonthValue(m, 1)) out.push(m);
    return out;
  }, [start, end, last, zoom]);

  function zoomTo(next: number) {
    if (next < YEARS || next > YEAR || (next === YEARS && !severalYears)) return;
    if (next === YEARS) setEnd(null);
    setZoom(next);
  }
  function move(by: number) {
    const to = shiftMonthValue(end, by * 12);
    setEnd(to >= last ? null : to);
  }
  useZoomGesture(box, (by) => zoomTo(zoom + by));

  const bars = useMemo(() => {
    const keys = zoom === YEARS ? [...new Set(months.map((m) => yearOf(m, fy)))] : months;
    return keys.map((key) => {
      const inside = rows.filter((r) => (zoom === YEARS ? yearOf(r.period_key, fy) : r.period_key) === key);
      return { key, value: inside.length ? value(inside) : null };
    });
  }, [zoom, months, rows, value, fy]);

  const option = useMemo<EChartsOption>(() => ({
    backgroundColor: 'transparent',
    textStyle: { color: t.text },
    animationDuration: 250,
    tooltip: {
      trigger: 'axis', confine: true, axisPointer: { type: 'shadow' },
      formatter: (items) => {
        const bar = bars[(Array.isArray(items) ? items[0] : items).dataIndex];
        return `${bar.key.length === 4 ? yearName(bar.key, fy) : monthLabel(bar.key)}<br><b>${bar.value === null ? 'Nothing' : format(bar.value)}</b>`;
      },
      backgroundColor: t.tooltipBg, borderColor: t.tooltipBorder, textStyle: { color: t.text },
    },
    grid: { left: 4, right: 8, top: 12, bottom: 4, containLabel: true },
    xAxis: {
      type: 'category', data: bars.map((b) => b.key), triggerEvent: true,
      axisTick: { show: false }, axisLine: { onZero: false, lineStyle: { color: t.grid } },
      axisLabel: {
        color: t.muted, hideOverlap: true, lineHeight: 15,
        // Three years of months: only where a year starts.
        interval: zoom === THREE ? (i: number) => bars[i].key.endsWith('-01') : 0,
        formatter: (key: string, i: number) => {
          if (zoom === YEARS) return yearName(key, fy);
          if (zoom !== YEAR) return key.slice(0, 4);
          const name = monthLabel(key).slice(0, 3);
          return i === 0 || key.endsWith('-01') ? `${name}\n${key.slice(0, 4)}` : name;
        },
      },
    },
    yAxis: {
      type: 'value', splitNumber: 4, splitLine: { lineStyle: { color: t.grid } }, axisLabel: { color: t.muted, formatter: axis },
      ...(floor !== undefined && bars.some((b) => (b.value ?? 0) < floor) ? { min: floor } : {}),
    },
    series: [{
      type: 'bar', barMaxWidth: 34, barCategoryGap: zoom === THREE ? '20%' : '35%', cursor: 'pointer',
      data: bars.map((b) => {
        const below = (b.value ?? 0) < 0;
        return { value: b.value ?? '-', itemStyle: { color: below ? colors.down : colors.up, borderRadius: below ? [0, 0, 4, 4] : [4, 4, 0, 0] } };
      }),
    }],
  }), [bars, zoom, t, format, axis, floor, colors.up, colors.down, fy]);

  function press(key: string) {
    if (key.length === 4) {
      const yearEnd = yearMonths(key, fy)[1];
      setEnd(yearEnd >= last ? null : yearEnd);
      setZoom(YEAR);
      return;
    }
    const { date_from, date_to } = monthSpan(key);
    navigate(`/transactions?from=${date_from}&to=${date_to}`);
  }

  // The running month would pull an average down, so it is left out of them.
  const full = months.filter((m) => m < thisMonthValue());
  const present = (keys: string[]) => keys.map((m) => byMonth.get(m)).filter((r) => r !== undefined);
  const earlier = full.map((m) => shiftMonthValue(m, -SPANS[zoom]));
  const before = zoom !== YEARS && full.length && earlier[0] >= first ? present(earlier) : [];
  const now = present(full);
  const line = now.length ? summary?.(now, before.length ? before : null, zoom === YEAR ? 'the year before' : 'the three years before') : null;
  const name = zoom === YEARS ? `${yearName(yearOf(first, fy), fy)} – ${yearName(yearOf(last, fy), fy)}`
    : zoom === YEAR && start === yearMonths(yearOf(start, fy), fy)[0] ? yearName(yearOf(start, fy), fy)
    : `${short(start)} – ${short(end)}`;

  return (
    <Card>
      <CardHeader className="gap-2">
        <div className="flex min-h-8 flex-wrap items-center gap-3 sm:pr-14">
          <CardTitle className="flex items-center gap-2 text-sm font-semibold">{title}</CardTitle>
          {controls}
          {(yearOf(first, !fy) !== yearOf(last, !fy) || severalYears) && <YearKindToggle />}
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <div className="mr-auto flex items-center gap-1.5 text-sm" aria-live="polite">
            {zoom !== YEARS && severalYears && (
              <>
                <button type="button" className="text-muted-foreground underline underline-offset-4 hover:text-foreground" onClick={() => zoomTo(YEARS)}>All years</button>
                <ChevronRight className="size-3.5 text-muted-foreground" />
              </>
            )}
            <span className="font-semibold">{name}</span>
          </div>
          {severalYears && (
            <div className="flex gap-2">
              <Button variant="outline" size="icon-sm" aria-label="Back" disabled={zoom === YEARS || start <= first} onClick={() => move(-1)}><ChevronLeft /></Button>
              <Button variant="outline" size="icon-sm" aria-label="Forward" disabled={zoom === YEARS || end >= last} onClick={() => move(1)}><ChevronRight /></Button>
              <Button variant="outline" size="icon-sm" aria-label="Zoom out" disabled={zoom === YEARS} onClick={() => zoomTo(zoom - 1)}><Minus /></Button>
              <Button variant="outline" size="icon-sm" aria-label="Zoom in" disabled={zoom === YEAR} onClick={() => zoomTo(zoom + 1)}><Plus /></Button>
            </div>
          )}
        </div>
        {line && <p className="text-sm text-muted-foreground">{line}</p>}
      </CardHeader>
      <CardContent>
        <div ref={box} className="touch-pan-y">
          <ReactECharts
            option={option} className="w-full" style={{ height }} notMerge
            onEvents={{
              click: (p: { componentType: string; dataIndex?: number; value?: unknown }) => {
                const key = p.componentType === 'xAxis' ? String(p.value) : bars[p.dataIndex ?? -1]?.key;
                if (key) press(key);
              },
            }}
          />
        </div>
      </CardContent>
    </Card>
  );
}
