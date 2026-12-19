import { useQuery } from '@tanstack/react-query';
import { useMemo, useState } from 'react';
import { api, type DateBounds } from '../lib/api';
import { fmtKpi, fmtMoney, fmtPct } from '../lib/format';
import { monthBounds, monthLabel, yearBounds } from '../lib/dates';
import type { RangeKey } from '../lib/types';
import { RangeToggle } from '../components/RangeToggle';
import { MetricsRow } from '../components/MetricsRow';
import { AlertBanner } from '../components/AlertBanner';
import { KpiRow, type KpiTileData } from '../components/KpiRow';
import { TrendChart } from '../components/TrendChart';
import { CategoryChart } from '../components/CategoryChart';
import { BudgetChart } from '../components/BudgetChart';
import { InsightChip, InsightPanel } from '../components/InsightCard';
import { ForecastCard } from '../components/ForecastCard';
import { SpendingMapCard } from '../components/SpendingMapCard';
import { SpendingChange } from '../components/SpendingChange';
import { CategoryConsistency } from '../components/CategoryConsistency';
import { SpendingPatternCard } from '../components/SpendingPatternCard';
import { SavingsRateTrendChart } from '../components/SavingsRateTrendChart';
import { EssentialSplitCard } from '../components/EssentialSplitCard';
import { SortableGrid } from '../components/SortableGrid';
import { ResizableChartCard } from '../components/ResizableChartCard';
import { useCapabilities } from '../lib/useCapabilities';
import { useLocalStorage } from '../lib/useLocalStorage';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { Dialog, DialogContent, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import { cloneElement, isValidElement, type ReactNode } from 'react';

const RANGE_LABEL: Record<RangeKey, string> = {
  this_week: 'This Week', this_month: 'This Month', this_year: 'This Year', all_time: 'All Time',
};

// Cards whose own chart has a fixed pixel height baked in via a `height`
// prop (the rest - SpendingChange, CategoryConsistency, EssentialSplitCard -
// have no chart to stretch, so the extra room from a full-screen dialog is
// enough on its own). Maximizing clones the element with a much taller
// height so "full screen" means the chart itself fills the screen, not just
// a bigger empty box around the same small chart.
const CHARTS_WITH_HEIGHT_PROP = new Set(['trend', 'category', 'budget', 'spending-pattern', 'savings-rate-trend']);

function cloneForMaximize(id: string, node: ReactNode): ReactNode {
  if (CHARTS_WITH_HEIGHT_PROP.has(id) && isValidElement(node)) {
    return cloneElement(node as React.ReactElement<{ height?: number | string }>, { height: 'calc(100vh - 220px)' });
  }
  return node;
}

export function Dashboard() {
  const { readOnly, has } = useCapabilities();
  // Deliberately NOT persisted - the whole point is that numbers start
  // masked every time the dashboard is opened (e.g. screen-sharing, or
  // someone glancing at your phone), not just once per device.
  const [revealed, setRevealed] = useState(false);
  const [range, setRangeRaw] = useState<RangeKey>('this_month');
  const [selectedMonth, setSelectedMonthRaw] = useState<string | null>(null);
  const [selectedYear, setSelectedYearRaw] = useState<string | null>(null);
  const [chartWidths, setChartWidths] = useLocalStorage<Record<string, number>>('dashboard.chartWidths', {});
  const [maximizedChart, setMaximizedChart] = useState<{ id: string; node: ReactNode } | null>(null);

  // `style` goes on the SortableGrid item itself (the actual flex child) -
  // see ResizableChartCard's comment for why sizing a node nested inside it
  // doesn't work. A stored drag width wins; otherwise `defaultWidth` (e.g.
  // '100%' for a chart that should start full-width) or an even flex-1 share.
  function chartItemStyle(id: string, defaultWidth?: string) {
    const w = chartWidths[id];
    return { flex: w ? `0 0 ${w}px` : defaultWidth ? `1 1 ${defaultWidth}` : '1 1 480px', minWidth: 340 };
  }

  function resizableChart(id: string, node: ReactNode) {
    return (
      <ResizableChartCard
        onResize={(w) => setChartWidths({ ...chartWidths, [id]: w })}
        onResetWidth={() => {
          if (!(id in chartWidths)) return;
          const next = { ...chartWidths };
          delete next[id];
          setChartWidths(next);
        }}
        onMaximize={() => setMaximizedChart({ id, node: cloneForMaximize(id, node) })}
      >
        {node}
      </ResizableChartCard>
    );
  }

  function setRange(r: RangeKey) {
    setRangeRaw(r);
    setSelectedMonthRaw(null); // drilled-into month/year only makes sense within the range it came from
    setSelectedYearRaw(null);
  }

  function setSelectedMonth(pk: string | null) {
    setSelectedMonthRaw(pk);
    // picking a month outside the currently-selected year (or clearing the month
    // while a year is selected) falls back to that year's full-year view, not all-time
    if (pk && selectedYear && !pk.startsWith(selectedYear)) setSelectedYearRaw(pk.slice(0, 4));
  }

  function setSelectedYear(y: string | null) {
    setSelectedYearRaw(y);
    // narrowing to a year clears a month selection that no longer belongs to it
    if (y && selectedMonth && !selectedMonth.startsWith(y)) setSelectedMonthRaw(null);
  }

  // Drilling into one month of "This Year"/"All Time", or one whole year of "All
  // Time", narrows the KPI/metrics/category queries accordingly, via the same
  // range=custom&date_from=&date_to= the backend already supports - the Trend
  // chart itself stays un-narrowed, still showing the whole range's shape for
  // context. A month selection is more specific than a year selection.
  const drillKind: 'month' | 'year' | null =
    (range === 'this_year' || range === 'all_time') && selectedMonth ? 'month'
    : range === 'all_time' && selectedYear ? 'year'
    : null;
  const effectiveRange = drillKind ? 'custom' : range;
  const effectiveBounds: DateBounds | undefined =
    drillKind === 'month' ? monthBounds(selectedMonth!)
    : drillKind === 'year' ? yearBounds(selectedYear!)
    : undefined;

  const config = useQuery({ queryKey: ['syncConfig'], queryFn: api.syncConfig });
  const summary = useQuery({
    queryKey: ['summary', effectiveRange, selectedYear, selectedMonth],
    queryFn: () => api.summary(effectiveRange, effectiveBounds),
  });
  const kpiValues = useQuery({
    queryKey: ['kpiValues', effectiveRange, selectedYear, selectedMonth],
    queryFn: () => api.kpiValues({ range: effectiveRange, ...effectiveBounds }),
  });
  const highlights = useQuery({
    queryKey: ['highlights', effectiveRange, selectedYear, selectedMonth],
    queryFn: () => api.highlights(effectiveRange, effectiveBounds),
  });
  const trend = useQuery({ queryKey: ['trendForRange', range], queryFn: () => api.trendForRange(range) });
  const categoryTree = useQuery({
    queryKey: ['categoryDrilldown', effectiveRange, selectedYear, selectedMonth],
    queryFn: () => api.categoryDrilldown(effectiveRange, 'Expense', effectiveBounds),
  });
  const budget = useQuery({ queryKey: ['budgetVsActual'], queryFn: api.budgetVsActual });
  // Not gated to range === 'all_time' - the month/year dropdowns below only
  // read it in that view, but the "Monthly Savings Rate" trend chart wants
  // this all-time history regardless of whichever range is currently picked.
  const monthlyBreakdown = useQuery({ queryKey: ['monthlyBreakdown'], queryFn: api.monthlyBreakdown });
  const alerts = useQuery({ queryKey: ['budgetAlerts'], queryFn: api.budgetAlerts });
  const essentialSplit = useQuery({
    queryKey: ['essentialSplit', effectiveRange, selectedYear, selectedMonth],
    queryFn: () => api.essentialSplit(effectiveRange, effectiveBounds),
  });
  const savingsStreak = useQuery({ queryKey: ['savingsStreak'], queryFn: api.savingsStreak });
  const spendConcentration = useQuery({
    queryKey: ['spendConcentration', effectiveRange, selectedYear, selectedMonth],
    queryFn: () => api.spendConcentration(effectiveRange, 3, effectiveBounds),
  });
  // The goal is inherently monthly, so it only makes sense to compare against a
  // specific month - when one's drilled into (from This Year or All Time), compare
  // against that month instead of always defaulting to the real current month.
  const goalPeriodKey = drillKind === 'month' ? selectedMonth! : undefined;
  const savingsGoal = useQuery({
    queryKey: ['savingsGoalProgress', goalPeriodKey],
    queryFn: () => api.savingsGoalProgress(goalPeriodKey),
  });

  const s = summary.data;
  const g = savingsGoal.data;
  const goalCls = g?.status === 'met' ? 'met' : g?.status === 'behind' ? 'behind' : '';
  const goalIcon = g?.status === 'met' ? '✓' : g?.status === 'behind' ? '⚠' : '';

  // Aggregate budget utilization: total actual spend vs total goal, across every
  // category that actually has a goal set - reuses the same query BudgetChart
  // already fetches, no extra API call.
  const budgetUtilization = useMemo(() => {
    // Spending caps only - a savings/investment target isn't money "used" from a budget.
    const budgeted = (budget.data ?? []).filter((r) => r.goal > 0 && r.kind === 'cap');
    if (!budgeted.length) return null;
    const totalGoal = budgeted.reduce((sum, r) => sum + r.goal, 0);
    const totalActual = budgeted.reduce((sum, r) => sum + r.actual, 0);
    return { totalGoal, totalActual, pct: totalGoal ? totalActual / totalGoal : 0 };
  }, [budget.data]);

  // Single biggest transaction in the current range, flattened out of the same
  // category drill-down tree CategoryChart already fetches.
  const largestExpense = useMemo(() => {
    let best: { name: string; value: number; category: string } | null = null;
    for (const node of categoryTree.data ?? []) {
      for (const child of node.children) {
        if (!best || child.value > best.value) best = { name: child.name, value: child.value, category: node.name };
      }
    }
    return best;
  }, [categoryTree.data]);

  const tiles: KpiTileData[] = [
    {
      id: 'income', label: 'Income', value: fmtMoney(s?.income),
      description: 'Total money received this period, across all accounts.',
    },
    {
      id: 'expenses', label: 'Expenses', value: fmtMoney(s?.expenses),
      description: 'Everything spent this period: every category in a group that counts as spending (Expenses, plus EMI, Insurance and any custom group set that way).',
    },
    // One tile per category group (Settings -> Category groups); the Expense
    // group is left out because the Expenses tile above already covers it.
    ...(s?.groups ?? []).filter((grp) => grp.key !== 'expense').map((grp): KpiTileData => ({
      // Investments/Savings keep their old tile ids so a saved order or hidden state carries over.
      id: grp.key === 'investment' ? 'sip' : grp.key === 'savings' ? 'cash-savings' : `group-${grp.key}`,
      label: grp.name,
      value: fmtMoney(grp.total),
      description: grp.counts_as_expense
        ? `Spent on categories in the ${grp.name} group this period — also included in Expenses. Manage groups in Settings.`
        : `Set aside in the ${grp.name} group this period — still yours, not counted as an expense. Manage groups in Settings.`,
      sub: s && s.income && grp.total ? { text: `${fmtPct(grp.total / s.income)} of income` } : undefined,
      breakdown: grp.categories.map((c) => ({
        label: c.name, value: fmtMoney(c.total), color: c.color_hex, share: grp.total ? c.total / grp.total : undefined,
      })),
    })),
    // Custom KPIs (Settings -> Custom KPIs), worked out by the server.
    ...(kpiValues.data ?? []).map((k): KpiTileData => ({
      id: `kpi-${k.id}`,
      label: k.name,
      editHref: `/settings#kpi-${k.id}`,
      value: fmtKpi(k.value, k.format),
      description: `${k.description ? `${k.description} ` : ''}Formula: ${k.formula}`,
      sub: k.error
        ? { text: k.error, className: 'behind' }
        : k.format === 'money' && k.value != null && s?.income
          ? { text: `${fmtPct(k.value / s.income)} of income`, className: k.value < 0 ? 'behind' : undefined }
          : undefined,
    })),
    {
      id: 'net', label: 'Net Savings', value: fmtMoney(s?.net),
      description: 'Income minus Expenses. Investments and Savings aren’t subtracted here since they’re not real spending — this is what’s actually left over this period.',
      sub: g?.goal ? {
        text: `${goalIcon} ${(g.pct! * 100).toFixed(0)}% of ${fmtMoney(g.goal)} goal (${goalPeriodKey ? monthLabel(goalPeriodKey) : 'this month'})`.trim(),
        className: goalCls,
      } : undefined,
    },
    {
      id: 'rate', label: 'Savings Rate', value: fmtPct(s?.savings_rate),
      description: 'Net Savings as a share of Income — how much of what you earned this period you kept.',
    },
    {
      id: 'budget-utilization', label: 'Budget Utilization',
      value: budgetUtilization ? fmtPct(budgetUtilization.pct) : '—',
      description: 'Total actual spend vs. total budget, across spending categories that have a budget. Savings and investment targets aren’t included — reaching those is good, not budget used.',
      sub: budgetUtilization ? {
        text: `${fmtMoney(budgetUtilization.totalActual)} of ${fmtMoney(budgetUtilization.totalGoal)} budgeted`,
        className: budgetUtilization.pct >= 1 ? 'behind' : undefined,
      } : undefined,
    },
    {
      id: 'largest-expense', label: 'Largest Expense',
      value: largestExpense ? fmtMoney(largestExpense.value) : '—',
      description: 'The single biggest transaction this period, and the category it fell under.',
      sub: largestExpense ? { text: `${largestExpense.name} · ${largestExpense.category}` } : undefined,
    },
    {
      id: 'essential-split', label: 'Essential Spend',
      value: essentialSplit.data ? fmtPct(essentialSplit.data.essential_pct) : '—',
      description: 'Share of real spending on categories marked "Essential" in Settings (Rent, Utilities, etc. by default) vs. flexible/discretionary spending.',
      sub: essentialSplit.data ? {
        text: `${fmtMoney(essentialSplit.data.essential)} essential · ${fmtMoney(essentialSplit.data.discretionary)} discretionary`,
      } : undefined,
    },
    {
      id: 'savings-streak', label: 'Savings Streak',
      value: savingsStreak.data ? `${savingsStreak.data.current_streak_months} mo` : '—',
      description: 'Consecutive fully-completed months with a positive Net Savings, counting back from the most recent closed month.',
      sub: savingsStreak.data?.best_streak_months
        ? { text: `Best: ${savingsStreak.data.best_streak_months} mo` } : undefined,
    },
    {
      id: 'spend-concentration', label: 'Top 3 Concentration',
      value: spendConcentration.data ? fmtPct(spendConcentration.data.pct) : '—',
      description: 'Share of this period\'s real spending that came from just the 3 largest single transactions - a high share means a few big-ticket purchases, not everyday habits, drove the total.',
      sub: spendConcentration.data
        ? { text: `${fmtMoney(spendConcentration.data.top_sum)} of ${fmtMoney(spendConcentration.data.total)}` }
        : undefined,
    },
  ];

  const monthOptions = range === 'this_year' && trend.data?.granularity === 'monthly'
    ? trend.data.rows.map((r) => r.period_key!).filter(Boolean)
    : range === 'all_time' && monthlyBreakdown.data
    ? monthlyBreakdown.data.map((r) => r.period_key).filter((pk) => !selectedYear || pk.startsWith(selectedYear))
    : [];

  const yearOptions = range === 'all_time' && monthlyBreakdown.data
    ? Array.from(new Set(monthlyBreakdown.data.map((r) => r.period_key.slice(0, 4)))).sort()
    : [];

  const categoryLabel =
    drillKind === 'month' ? monthLabel(selectedMonth!)
    : drillKind === 'year' ? selectedYear!
    : RANGE_LABEL[range];

  return (
    <>
      <h1 className="text-2xl font-bold tracking-tight">Finance Dashboard</h1>
      <p className="mb-5 mt-1 text-sm text-muted-foreground">
        {readOnly
          ? 'Read-only, live from Google Sheets — editing happens in the main app.'
          : config.data?.credentials_configured
          ? 'Live view of your budget, computed straight from the database.'
          : <>⚙ Google Sheets sync isn't configured yet — see <a href="/settings" className="underline underline-offset-2">Settings</a>. The dashboard below still works from local data.</>}
      </p>

      <div className="mb-4 flex flex-wrap items-center gap-2">
        <RangeToggle value={range} onChange={setRange} />
        {yearOptions.length > 0 && (
          <Select value={selectedYear ?? '__all__'} onValueChange={(v) => setSelectedYear(v === '__all__' ? null : v)}>
            <SelectTrigger size="sm" className="w-[110px]">
              <SelectValue placeholder="All years" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="__all__">All years</SelectItem>
              {yearOptions.map((y) => <SelectItem key={y} value={y}>{y}</SelectItem>)}
            </SelectContent>
          </Select>
        )}
        {monthOptions.length > 0 && (
          <Select value={selectedMonth ?? '__all__'} onValueChange={(v) => setSelectedMonth(v === '__all__' ? null : v)}>
            <SelectTrigger size="sm" className="w-[160px]">
              <SelectValue placeholder="All months" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="__all__">All months</SelectItem>
              {monthOptions.map((pk) => <SelectItem key={pk} value={pk}>{monthLabel(pk)}</SelectItem>)}
            </SelectContent>
          </Select>
        )}
      </div>

      <AlertBanner alerts={alerts.data} />
      <MetricsRow
        highlights={highlights.data}
        extra={!has('ai') ? [] : [{
          id: 'ai-explain',
          node: <InsightChip range={effectiveRange} dateBounds={effectiveBounds} label={categoryLabel} />,
        }]}
      />
      {has('ai') && <InsightPanel range={effectiveRange} dateBounds={effectiveBounds} label={categoryLabel} />}
      <KpiRow tiles={tiles} revealed={revealed} onReveal={setRevealed} />
      {range === 'this_month' && <ForecastCard revealed={revealed} />}

      <SortableGrid
        storageKey="dashboard.cardOrder"
        handle
        className="flex flex-wrap gap-5"
        items={[
          ...(has('calendar') ? [{ id: 'spending-map', node: resizableChart('spending-map', <SpendingMapCard revealed={revealed} />), style: chartItemStyle('spending-map', '100%') }] : []),
          { id: 'trend', node: resizableChart('trend', <TrendChart data={trend.data} />), style: chartItemStyle('trend', '100%') },
          { id: 'category', node: resizableChart('category', <CategoryChart tree={categoryTree.data} rangeLabel={categoryLabel} />), style: chartItemStyle('category') },
          { id: 'budget', node: resizableChart('budget', <BudgetChart rows={budget.data} />), style: chartItemStyle('budget') },
          { id: 'category-trends', node: resizableChart('category-trends', <SpendingChange range={effectiveRange} dateBounds={effectiveBounds} />), style: chartItemStyle('category-trends') },
          { id: 'category-consistency', node: resizableChart('category-consistency', <CategoryConsistency />), style: chartItemStyle('category-consistency') },
          { id: 'spending-pattern', node: resizableChart('spending-pattern', <SpendingPatternCard range={effectiveRange} dateBounds={effectiveBounds} />), style: chartItemStyle('spending-pattern') },
          { id: 'savings-rate-trend', node: resizableChart('savings-rate-trend', <SavingsRateTrendChart rows={monthlyBreakdown.data} />), style: chartItemStyle('savings-rate-trend') },
          { id: 'essential-split', node: resizableChart('essential-split', <EssentialSplitCard data={essentialSplit.data} />), style: chartItemStyle('essential-split', '100%') },
        ]}
      />

      <Dialog open={!!maximizedChart} onOpenChange={(open) => !open && setMaximizedChart(null)}>
        <DialogContent className="h-screen max-h-screen w-screen max-w-screen overflow-y-auto rounded-none sm:max-w-screen">
          <DialogHeader className="sr-only">
            <DialogTitle>Chart</DialogTitle>
          </DialogHeader>
          {maximizedChart?.node}
        </DialogContent>
      </Dialog>
    </>
  );
}
