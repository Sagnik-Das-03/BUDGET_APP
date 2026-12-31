// lib/echarts.tsx loads only the chart kinds the app uses. A chart of
// another kind would draw nothing (ECharts only warns in the console), so
// every series type in the code must be one it loads.
import { readFileSync, readdirSync, statSync } from 'node:fs';
import path from 'node:path';
import { describe, expect, it } from 'vitest';

const SRC = path.resolve(__dirname, '..');
// ECharts' series types, and the import that loads each.
const SERIES: Record<string, string> = {
  line: 'LineChart', bar: 'BarChart', pie: 'PieChart', scatter: 'ScatterChart', effectScatter: 'EffectScatterChart',
  radar: 'RadarChart', tree: 'TreeChart', treemap: 'TreemapChart', graph: 'GraphChart', gauge: 'GaugeChart',
  funnel: 'FunnelChart', parallel: 'ParallelChart', sankey: 'SankeyChart', boxplot: 'BoxplotChart',
  candlestick: 'CandlestickChart', heatmap: 'HeatmapChart', map: 'MapChart', lines: 'LinesChart',
  pictorialBar: 'PictorialBarChart', themeRiver: 'ThemeRiverChart', sunburst: 'SunburstChart', custom: 'CustomChart',
};

function files(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const full = path.join(dir, name);
    if (statSync(full).isDirectory()) return name === 'test' ? [] : files(full);
    return /\.tsx?$/.test(name) ? [full] : [];
  });
}

describe('the chart kinds lib/echarts.tsx loads', () => {
  const loaded = readFileSync(path.join(SRC, 'lib/echarts.tsx'), 'utf8');
  const charts = files(SRC).filter((f) => readFileSync(f, 'utf8').includes("from '@/lib/echarts'"));

  it('are found in the chart files', () => {
    expect(charts.length).toBeGreaterThan(5);
  });

  it('cover every series type the charts use', () => {
    const used = new Set<string>();
    for (const f of charts) {
      for (const m of readFileSync(f, 'utf8').matchAll(/type: '(\w+)'/g)) if (m[1] in SERIES) used.add(m[1]);
    }
    expect(used.has('bar') && used.has('line')).toBe(true);  // the search still finds them
    const missing = [...used].filter((t) => !new RegExp(`\\b${SERIES[t]}\\b`).test(loaded));
    expect(missing, 'add these to echarts.use() in lib/echarts.tsx').toEqual([]);
  });
});
