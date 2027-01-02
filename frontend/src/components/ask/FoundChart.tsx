import type { EChartsOption } from 'echarts';
import ReactECharts from '@/lib/echarts';
import { chartTheme } from '@/lib/chartTheme';
import { useIsDark } from '@/lib/useIsDark';
import { usePalette } from '@/lib/usePalette';
import { amountsFor } from '@/lib/mask';
import { useNumbersShown } from '@/lib/numbers';
import { monthLabel } from '@/lib/dates';
import type { AskCard } from '@/lib/types';

const DAY = new Intl.DateTimeFormat(undefined, { day: 'numeric', month: 'short' });

function label(by: 'day' | 'month' | 'category' | 'shop' | 'period', key: string): string {
  if (by === 'day') return DAY.format(new Date(`${key}T00:00:00`));
  if (by === 'month') return `${monthLabel(key).slice(0, 3)} ${key.slice(0, 4)}`;
  return key;
}

/** What an answer found, spread out: one bar a day or month over its range,
 * or one a category for a breakdown. One series, in the app's own colour for
 * the kind of money; the rows under the card are its table. */
export function FoundChart({ card }: { card: AskCard }) {
  const t = chartTheme(useIsDark());
  const palette = usePalette();
  const money = amountsFor(useNumbersShown());
  const chart = card.chart;
  if (!chart || chart.points.length < 2) return null;

  const counting = card.aggregation === 'count';
  const color = card.transaction_type === 'Income' ? palette.income
    : card.transaction_type === 'Expense' ? palette.expenses : palette.net;
  const show = (v: number) => (counting ? String(v) : money.money(v));
  const byCategory = chart.by === 'category' || chart.by === 'shop';  // names: bars across
  const names = chart.points.map((p) => label(chart.by, p.key));
  const values = chart.points.map((p) => p.value);
  const valueAxis = {
    type: 'value' as const,
    axisLabel: { color: t.muted, formatter: (v: number) => (counting ? String(v) : money.axis(v)) },
    splitLine: { lineStyle: { color: t.grid } },
    minInterval: counting ? 1 : undefined,
  };
  const nameAxis = {
    type: 'category' as const, data: names, inverse: byCategory,
    axisLabel: { color: t.muted, hideOverlap: true, width: byCategory ? 96 : undefined, overflow: 'truncate' as const },
    axisLine: { lineStyle: { color: t.grid } }, axisTick: { show: false },
  };
  const option: EChartsOption = {
    animation: false,
    grid: { left: 8, right: 12, top: 8, bottom: 4, containLabel: true },
    tooltip: {
      trigger: 'axis', axisPointer: { type: 'shadow' },
      backgroundColor: t.tooltipBg, borderColor: t.tooltipBorder, textStyle: { color: t.text },
      valueFormatter: (v) => show(Number(v)),
    },
    xAxis: byCategory ? valueAxis : nameAxis,
    yAxis: byCategory ? nameAxis : valueAxis,
    series: [{
      type: 'bar', data: values, barMaxWidth: 28, name: card.chips?.at(-1) ?? '',
      itemStyle: { color, borderRadius: byCategory ? [0, 4, 4, 0] : [4, 4, 0, 0] },
    }],
  };
  const height = byCategory ? Math.max(120, chart.points.length * 28 + 24) : 160;
  return (
    <figure className="mt-3" aria-label={`Chart: ${card.plain}`}>
      <ReactECharts option={option} style={{ height, width: '100%' }} notMerge />
    </figure>
  );
}
