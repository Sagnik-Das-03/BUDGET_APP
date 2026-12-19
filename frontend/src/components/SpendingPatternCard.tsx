import ReactECharts from 'echarts-for-react';
import { useMemo } from 'react';
import { useQuery } from '@tanstack/react-query';
import type { EChartsOption } from 'echarts';
import { CalendarClock } from 'lucide-react';
import { api, type DateBounds } from '../lib/api';
import { amountsFor } from '../lib/mask';
import { usePalette } from '../lib/usePalette';
import { useIsDark } from '@/lib/useIsDark';
import { chartTheme } from '@/lib/chartTheme';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';

const DAY_ABBR: Record<string, string> = {
  Monday: 'Mon', Tuesday: 'Tue', Wednesday: 'Wed', Thursday: 'Thu', Friday: 'Fri', Saturday: 'Sat', Sunday: 'Sun',
};

interface SpendingPatternCardProps {
  range: string;
  dateBounds?: DateBounds;
  revealed: boolean;
}

// Pure descriptive breakdown of WHEN expense spending happens within a week
// and within a month - no AI, no threshold. Surfaces things like a
// "weekend spender" pattern or spending front-loaded early in the month.
export function SpendingPatternCard({ range, dateBounds, revealed, height = 270 }: SpendingPatternCardProps & { height?: number | string }) {
  const isDark = useIsDark();
  const t = chartTheme(isDark);
  const palette = usePalette();
  const written = amountsFor(revealed);
  const pattern = useQuery({
    queryKey: ['spendingPattern', range, dateBounds?.date_from, dateBounds?.date_to],
    queryFn: () => api.spendingPattern(range, dateBounds),
  });

  const barOption = (labels: string[], values: number[]): EChartsOption => ({
    backgroundColor: 'transparent',
    textStyle: { color: t.text },
    tooltip: {
      trigger: 'axis',
      valueFormatter: (v) => written.money(v as number),
      backgroundColor: t.tooltipBg,
      borderColor: t.tooltipBorder,
      textStyle: { color: t.text },
    },
    grid: { left: 4, right: 8, top: 12, bottom: 4, containLabel: true },
    xAxis: { type: 'category', data: labels, axisTick: { show: false }, axisLabel: { color: t.muted, interval: 0, fontSize: 11 }, axisLine: { lineStyle: { color: t.grid } } },
    yAxis: { type: 'value', splitNumber: 4, splitLine: { lineStyle: { color: t.grid } }, axisLabel: { color: t.muted, formatter: written.axis } },
    series: [{ type: 'bar', data: values, color: palette.expenses, barMaxWidth: 28, itemStyle: { borderRadius: [4, 4, 0, 0] } }],
  });

  const dowOption = useMemo(() => {
    const rows = pattern.data?.by_day_of_week ?? [];
    return barOption(rows.map((r) => DAY_ABBR[r.day!] ?? r.day!), rows.map((r) => r.total));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pattern.data, t, palette, written]);

  const thirdOption = useMemo(() => {
    const rows = pattern.data?.by_month_third ?? [];
    return barOption(['Days 1–10', '11–20', '21 on'], rows.map((r) => r.total));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pattern.data, t, palette, written]);

  const total = (pattern.data?.by_day_of_week ?? []).reduce((sum, r) => sum + r.total, 0);
  if (!total) return null;

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2 text-sm font-semibold">
          <CalendarClock className="size-4 text-primary" /> When you spend
        </CardTitle>
        <p className="text-xs text-muted-foreground">
          Without essentials: rent and bills come on a fixed date, whatever your habits.
        </p>
      </CardHeader>
      <CardContent className="grid grid-cols-1 gap-4 sm:grid-cols-2">
        <div>
          <p className="mb-1 text-xs text-muted-foreground">By day of week</p>
          <ReactECharts option={dowOption} className="w-full" style={{ height }} notMerge />
        </div>
        <div>
          <p className="mb-1 text-xs text-muted-foreground">By part of the month</p>
          <ReactECharts option={thirdOption} className="w-full" style={{ height }} notMerge />
        </div>
      </CardContent>
    </Card>
  );
}
