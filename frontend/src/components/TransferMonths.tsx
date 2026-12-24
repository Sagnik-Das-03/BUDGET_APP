import ReactECharts from 'echarts-for-react';
import { useMemo } from 'react';
import type { EChartsOption } from 'echarts';
import type { ChartTheme } from '@/lib/chartTheme';
import type { TransferFlow } from '../lib/types';

const esc = (s: string) => s.replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);

/** Every month from the first to the last, gaps included: a quiet month is a zero, not missing. */
function monthsBetween(keys: string[]): string[] {
  if (!keys.length) return [];
  const sorted = [...keys].sort();
  const out: string[] = [];
  let [y, m] = sorted[0].split('-').map(Number);
  const last = sorted[sorted.length - 1];
  while (out.length < 240) {
    const key = `${y}-${String(m).padStart(2, '0')}`;
    out.push(key);
    if (key >= last) break;
    m = m === 12 ? 1 : m + 1;
    y = m === 1 ? y + 1 : y;
  }
  return out;
}

const label = (key: string) => {
  const [y, m] = key.split('-').map(Number);
  return new Date(y, m - 1, 1).toLocaleDateString(undefined, { month: 'short', year: '2-digit' });
};

/** How much moved each month, stacked by the profile that got it: the only
 *  view that shows when the money moved. */
export function TransferMonths({ flows, colorOf, money, theme: t }: {
  flows: TransferFlow[]; colorOf: (name: string) => string; money: (v: number) => string; theme: ChartTheme;
}) {
  const months = monthsBetween(flows.flatMap((f) => Object.keys(f.months ?? {})));
  const receivers = [...new Set(flows.map((f) => f.to))];
  const got = (to: string, month: string) => flows.filter((f) => f.to === to).reduce((s, f) => s + (f.months?.[month] ?? 0), 0);

  const option = useMemo<EChartsOption>(() => ({
    backgroundColor: 'transparent',
    textStyle: { color: t.text },
    legend: receivers.length > 1 ? { top: 0, left: 0, icon: 'circle', itemWidth: 9, itemHeight: 9, textStyle: { color: t.text } } : undefined,
    grid: { left: 8, right: 8, top: receivers.length > 1 ? 32 : 12, bottom: 8, containLabel: true },
    tooltip: {
      trigger: 'axis', axisPointer: { type: 'shadow' }, confine: true,
      backgroundColor: t.tooltipBg, borderColor: t.tooltipBorder, textStyle: { color: t.text },
      formatter: (params: unknown) => {
        const ps = (params as { seriesName: string; value: number; color: string; dataIndex: number }[]).filter((p) => p.value > 0);
        if (!ps.length) return '';
        const total = ps.reduce((s, p) => s + p.value, 0);
        return `<b>${label(months[ps[0].dataIndex])}</b>: ${money(total)} moved<br/>`
          + ps.map((p) => `<span style="display:inline-block;width:8px;height:8px;border-radius:4px;background:${p.color};margin-right:6px"></span>to ${esc(p.seriesName)} <b>${money(p.value)}</b>`).join('<br/>');
      },
    },
    xAxis: { type: 'category', data: months.map(label), axisLine: { lineStyle: { color: t.grid } }, axisTick: { show: false }, axisLabel: { color: t.muted } },
    yAxis: { type: 'value', splitLine: { lineStyle: { color: t.grid } }, axisLabel: { color: t.muted, formatter: (v: number) => money(v) } },
    series: receivers.map((to) => ({
      name: to, type: 'bar', stack: 'moved', barMaxWidth: 28,
      itemStyle: { color: colorOf(to), borderColor: t.tooltipBg, borderWidth: 1, borderRadius: 2 },
      emphasis: { focus: 'series' },
      data: months.map((m) => got(to, m)),
    })),
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }) as EChartsOption, [flows, t]);

  return <ReactECharts option={option} className="w-full" style={{ height: 280 }} notMerge />;
}
