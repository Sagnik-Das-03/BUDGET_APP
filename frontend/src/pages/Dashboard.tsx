import { useQuery } from '@tanstack/react-query';
import { useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { api, type DateBounds } from '../lib/api';
import { fmtKpi, fmtMoney, fmtMoneySigned, fmtPct } from '../lib/format';
import { fyLabel, fySpan, monthBounds, monthLabel, monthSpan, quarterLabel, quarterSpan, quartersFrom, shiftMonthValue, thisMonthValue, thisWeekValue, weekBounds, yearBounds } from '../lib/dates';
import type { RangeKey } from '../lib/types';
import { RangeToggle } from '../components/RangeToggle';
import { AttentionList } from '../components/AttentionList';
import { OverviewCard } from '../components/OverviewCard';
import { KpiRow, type KpiTileData } from '../components/KpiRow';
import { TrendChart } from '../components/TrendChart';
import { CategoryTable } from '../components/CategoryTable';
import { IncomeChart } from '../components/IncomeChart';
import { IncomeFlowChart } from '../components/IncomeFlowChart';
import { EnvelopesCard } from '../components/EnvelopesCard';
import { SaveTargetsCard } from '../components/SaveTargetsCard';
import { InsightButton, InsightPanel } from '../components/InsightCard';
import { SpendingMapCard } from '../components/SpendingMapCard';
import { periodFollowers } from '../lib/dashboardPeriod';
import { SpendingPatternCard } from '../components/SpendingPatternCard';
import { BalancesCard } from '../components/BalancesCard';
import { MerchantsCard } from '../components/MerchantsCard';
import { SavingsRateTrendChart } from '../components/SavingsRateTrendChart';
import { SortableGrid } from '../components/SortableGrid';
import { ResizableChartCard } from '../components/ResizableChartCard';
import { Button } from '@/components/ui/button';
import { X } from 'lucide-react';
import { tooEarly } from '../lib/tooEarly';
import { useCapabilities } from '../lib/useCapabilities';
import { useLocalStorage } from '../lib/useLocalStorage';
import { useToday } from '../lib/useNow';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { Dialog, DialogContent, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import { cloneElement, isValidElement, type ReactNode } from 'react';
import { useNumbersShown } from '../lib/numbers';

const LISTED = 50; // transactions per category

const WHEN: Record<RangeKey, string> = {
  this_week: 'this week', this_month: 'this month', this_year: 'this year', this_fy: 'this financial year', all_time: '',
};

const RANGE_LABEL: Record<RangeKey, string> = {
  this_week: 'This week', this_month: 'This month', this_year: 'This year',
  this_fy: fyLabel(fySpan(thisMonthValue()).date_from), all_time: 'All time',
};

// Cards with a chart that takes a `height`: maximizing clones the element with
// a much taller one, so that the chart itself fills the screen.
const CHARTS_WITH_HEIGHT_PROP = new Set(['trend', 'categories', 'income', 'spending-pattern', 'savings-rate-trend', 'income-flow', 'envelopes']);

const quarterMonths = (first: string) => [0, 1, 2].map((n) => shiftMonthValue(first, n));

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
  // The same switch as the eye in the top bar: every page at once.
  const revealed = useNumbersShown();
  const [range, setRangeRaw] = useState<RangeKey>('this_month');
  const [selectedMonth, setSelectedMonthRaw] = useState<string | null>(null);
  const [selectedYear, setSelectedYearRaw] = useState<string | null>(null);
  // The first month of a quarter picked in This year or FY.
  const [selectedQuarter, setSelectedQuarterRaw] = useState<string | null>(null);
  const [chartWidths, setChartWidths] = useLocalStorage<Record<string, number>>('dashboard.chartWidths', {});
  const [sheetsNoteHidden, setSheetsNoteHidden] = useLocalStorage('dashboard.sheetsNote.hidden', false);
  const [maximizedChart, setMaximizedChart] = useState<{ id: string; node: ReactNode } | null>(null);

  // `style` goes on the SortableGrid item itself (the actual flex child) -
  // see ResizableChartCard's comment for why sizing a node nested inside it
  // doesn't work. A stored drag width wins; otherwise `defaultWidth` (e.g.
  // '100%' for a chart that should start full-width) or an even flex-1 share.
  function chartItemStyle(id: string, defaultWidth?: string) {
    const w = chartWidths[id];
    return { flex: w ? `0 0 ${w}px` : defaultWidth ? `1 1 ${defaultWidth}` : '1 1 480px', minWidth: 'min(340px, 100%)' }; // never wider than a phone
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
    setSelectedQuarterRaw(null);
  }

  function setSelectedQuarter(first: string | null) {
    setSelectedQuarterRaw(first);
    // a month picked earlier stays only if it is in the new quarter
    if (first && selectedMonth && !quarterMonths(first).includes(selectedMonth)) setSelectedMonthRaw(null);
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

  // Drilling into one month of "This year"/"All time", or one whole year of "All
  // Time", narrows the KPI/metrics/category queries accordingly, via the same
  // range=custom&date_from=&date_to= the backend already supports - the Trend
  // chart itself stays un-narrowed, still showing the whole range's shape for
  // context. A month selection is more specific than a year selection.
  const yearStart = range === 'this_year' ? `${thisMonthValue().slice(0, 4)}-01`
    : range === 'this_fy' ? fySpan(thisMonthValue()).date_from.slice(0, 7)
    : null;
  const fy = range === 'this_fy';
  const drillKind: 'month' | 'quarter' | 'year' | null =
    (range === 'this_year' || range === 'this_fy' || range === 'all_time') && selectedMonth ? 'month'
    : yearStart && selectedQuarter ? 'quarter'
    : range === 'all_time' && selectedYear ? 'year'
    : null;
  const effectiveRange = drillKind ? 'custom' : range;
  const effectiveBounds: DateBounds | undefined =
    drillKind === 'month' ? monthBounds(selectedMonth!)
    : drillKind === 'quarter' ? quarterSpan(selectedQuarter!)
    : drillKind === 'year' ? yearBounds(selectedYear!)
    : undefined;
  // On a period's first days a comparison, or a share of a goal, says little.
  const early = !drillKind && tooEarly(range);

  // The charts that keep their own navigation (the day map, the month bars) go
  // to the picked period; the figures that only exist per month (budgets, the
  // savings goal, what needs attention) are left out of a period without today,
  // and the last two show only while this month is what's on screen.
  const today = useToday();
  const { past: pastPeriod, monthly, map: mapFocus, months: monthsFocus } = periodFollowers({
    range, drill: drillKind, month: selectedMonth, quarter: selectedQuarter, year: selectedYear,
    bounds: effectiveBounds, today,
  });

  // Every query for the shown period is cached by the dates it covers, so a new kind
  // of drill-down (month, quarter, year...) can never reuse another period's numbers.
  const shownKey = [effectiveRange, effectiveBounds?.date_from, effectiveBounds?.date_to] as const;
  const config = useQuery({ queryKey: ['syncConfig'], queryFn: api.syncConfig });
  const summary = useQuery({
    queryKey: ['summary', ...shownKey],
    queryFn: () => api.summary(effectiveRange, effectiveBounds),
  });
  const kpiValues = useQuery({
    queryKey: ['kpiValues', ...shownKey],
    queryFn: () => api.kpiValues({ range: effectiveRange, ...effectiveBounds }),
  });
  const highlights = useQuery({
    queryKey: ['highlights', ...shownKey],
    queryFn: () => api.highlights(effectiveRange, effectiveBounds),
  });
  // The trend keeps the whole range for context, except a picked quarter: its weeks.
  const trendBounds = drillKind === 'quarter' ? effectiveBounds : undefined;
  const trend = useQuery({
    queryKey: ['trendForRange', range, trendBounds?.date_from],
    queryFn: () => api.trendForRange(trendBounds ? 'custom' : range, trendBounds),
  });
  const categoryTree = useQuery({
    queryKey: ['categoryDrilldown', ...shownKey],
    queryFn: () => api.categoryDrilldown(effectiveRange, 'Expense', effectiveBounds, LISTED),
  });
  const budget = useQuery({ queryKey: ['budgetVsActual'], queryFn: () => api.budgetVsActual() });
  const monthBudget = useQuery({
    queryKey: ['budgetVsActual', selectedMonth], queryFn: () => api.budgetVsActual(selectedMonth!), enabled: drillKind === 'month',
  });
  // Not gated to range === 'all_time' - the month/year dropdowns below only
  // read it in that view, but the "Monthly savings rate" trend chart wants
  // this all-time history regardless of whichever range is currently picked.
  const monthlyBreakdown = useQuery({ queryKey: ['monthlyBreakdown'], queryFn: api.monthlyBreakdown });
  const envelopes = useQuery({ queryKey: ['envelopes'], queryFn: api.envelopes });
  const alerts = useQuery({ queryKey: ['budgetAlerts'], queryFn: api.budgetAlerts });
  const essentialSplit = useQuery({
    queryKey: ['essentialSplit', ...shownKey],
    queryFn: () => api.essentialSplit(effectiveRange, effectiveBounds),
  });
  const savingsStreak = useQuery({ queryKey: ['savingsStreak'], queryFn: api.savingsStreak });
  const spendConcentration = useQuery({
    queryKey: ['spendConcentration', ...shownKey],
    queryFn: () => api.spendConcentration(effectiveRange, 3, effectiveBounds),
  });
  // The goal is inherently monthly, so it only makes sense to compare against a
  // specific month - when one's drilled into (from This year or All time), compare
  // against that month instead of always defaulting to the real current month.
  const goalPeriodKey = drillKind === 'month' ? selectedMonth! : undefined;
  const savingsGoal = useQuery({
    queryKey: ['savingsGoalProgress', goalPeriodKey],
    queryFn: () => api.savingsGoalProgress(goalPeriodKey),
  });

  const forecast = useQuery({ queryKey: ['forecast'], queryFn: api.forecast });
  // Only where a balance has been typed in: a profile can leave it off.
  const balances = useQuery({ queryKey: ['balances'], queryFn: api.balances });
  const saveTargets = useQuery({ queryKey: ['saveTargets'], queryFn: api.saveTargets });

  const s = summary.data;
  // Money moved in from the account's other profiles counts in Net savings and the rate.
  const movedIn = s?.moved_in ?? 0;
  const cameIn = (s?.income ?? 0) + movedIn;
  const h = highlights.data;
  const g = savingsGoal.data;

  // Aggregate budget utilization: total actual spend vs total goal, across every
  // category that actually has a goal set.
  const budgetUtilization = useMemo(() => {
    // Spending caps only - a savings/investment target isn't money "used" from a budget.
    const rows = drillKind === 'month' ? monthBudget.data : pastPeriod ? undefined : budget.data;
    const budgeted = (rows ?? []).filter((r) => r.goal > 0 && r.kind === 'cap');
    if (!budgeted.length) return null;
    const totalGoal = budgeted.reduce((sum, r) => sum + r.goal, 0);
    const totalActual = budgeted.reduce((sum, r) => sum + r.actual, 0);
    return { totalGoal, totalActual, pct: totalGoal ? totalActual / totalGoal : 0 };
  }, [budget.data, monthBudget.data, drillKind, pastPeriod]);

  // Single biggest transaction in the current range, flattened out of the same
  // category drill-down tree the categories card shows.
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
    // Income, Expenses and the set-aside groups are in the card above. A group
    // that counts as spending (EMI, Insurance, your own) keeps its own figure.
    // Nothing spent in it this period (EMI ₹0): no tile, it would only dilute the rest.
    ...(s?.groups ?? []).filter((grp) => grp.counts_as_expense && grp.key !== 'expense' && grp.total > 0).map((grp): KpiTileData => ({
      id: `group-${grp.key}`,
      label: grp.name,
      value: fmtMoney(grp.total),
      description: `Spent on categories in the ${grp.name} group this period — also included in Expenses. Manage groups in Settings.`,
      sub: grp.categories.length > 1
        ? { text: grp.categories.map((cat) => `${cat.name} ${fmtMoney(cat.total)}`).join(', ') }
        : s?.income && grp.total ? { text: `${fmtPct(grp.total / s.income)} of income` } : undefined,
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
      id: 'net', label: 'Net savings', value: fmtMoney(s?.net),
      description: 'Income minus Expenses, plus money moved in from your other profiles and minus money moved out to them. Investments and Savings aren’t subtracted here since they’re not real spending — this is what’s actually left over this period.',
      sub: movedIn ? { text: `with ${fmtMoney(movedIn)} moved in` } : undefined,
    },
    {
      id: 'rate', label: 'Savings rate', value: s && !cameIn ? '—' : fmtPct(s?.savings_rate),
      description: 'Net savings as a share of Income and money moved in from your other profiles — how much of what came in this period you kept.',
      sub: s && !cameIn ? { text: 'Nothing came in this period' } : movedIn ? { text: 'of what came in' } : undefined,
    },
    {
      id: 'budget-utilization', label: 'Budget used',
      value: budgetUtilization ? fmtPct(budgetUtilization.pct) : '—',
      description: 'Total actual spend vs. total budget, across spending categories that have a budget. Savings and investment targets aren’t included — reaching those is good, not budget used.',
      sub: budgetUtilization ? {
        text: `${fmtMoney(budgetUtilization.totalActual)} of ${fmtMoney(budgetUtilization.totalGoal)}`,
        className: budgetUtilization.pct >= 1 ? 'behind' : undefined,
      } : undefined,
    },
    {
      id: 'largest-expense', label: 'Largest expense',
      value: largestExpense ? fmtMoney(largestExpense.value) : '—',
      description: 'The single biggest transaction this period, and the category it fell under.',
      sub: largestExpense ? { text: `${largestExpense.name} · ${largestExpense.category}` } : undefined,
    },
    {
      id: 'essential-split', label: 'Essential spend',
      value: essentialSplit.data ? fmtPct(essentialSplit.data.essential_pct) : '—',
      description: 'Share of real spending on categories marked "Essential" in Settings (Rent, Utilities, etc. by default) vs. flexible/discretionary spending.',
      sub: essentialSplit.data ? {
        text: `${fmtMoney(essentialSplit.data.essential)} of ${fmtMoney(essentialSplit.data.essential + essentialSplit.data.discretionary)}`,
      } : undefined,
    },
    {
      id: 'savings-streak', label: 'Savings streak',
      value: savingsStreak.data ? `${savingsStreak.data.current_streak_months} mo` : '—',
      description: 'Consecutive fully-completed months with a positive Net savings, counting back from the most recent closed month.',
      sub: savingsStreak.data?.best_streak_months
        ? { text: `Best: ${savingsStreak.data.best_streak_months} mo` } : undefined,
    },
    {
      id: 'spend-concentration', label: 'Top 3 categories',
      value: spendConcentration.data ? fmtPct(spendConcentration.data.pct) : '—',
      description: 'Share of this period\'s real spending that came from just the 3 largest single transactions - a high share means a few big-ticket purchases, not everyday habits, drove the total.',
      sub: spendConcentration.data
        ? { text: `${fmtMoney(spendConcentration.data.top_sum)} of ${fmtMoney(spendConcentration.data.total)}` }
        : undefined,
    },
    {
      id: 'avg-daily-spend', label: 'Average per day', value: h ? fmtMoney(h.avg_daily_spend) : '—',
      description: 'Expenses divided by the days of this period so far.',
      sub: h ? { text: `over ${h.days} day${h.days === 1 ? '' : 's'}` } : undefined,
    },
    {
      id: 'top-category', label: 'Top category', value: h?.top_category ? h.top_category.category : '—',
      description: 'The category most was spent on this period.',
      sub: h?.top_category ? { text: fmtMoney(h.top_category.total) } : undefined,
    },
    // An amount, not a percentage: net can be zero or negative, and a change
    // from a near-zero or negative number has no sensible percentage.
    ...(h?.comparison ? [{
      id: 'vs-previous-period', label: 'Net vs before', value: early ? '—' : fmtMoneySigned(h.comparison.net_delta_abs),
      className: early ? undefined : h.comparison.net_delta_abs >= 0 ? 'met' : 'behind',
      sub: early ? { text: 'Too early to compare' } : undefined,
      description: 'How Net savings compares with the same number of days in the period before.',
    }] : []),
    { id: 'transactions', label: 'Transactions', value: h ? String(h.transaction_count) : '—' },
  ];

  const monthOptions = yearStart && selectedQuarter
    ? quarterMonths(selectedQuarter).filter((pk) => pk <= thisMonthValue())
    : yearStart && trend.data?.granularity === 'monthly'
    ? trend.data.rows.map((r) => r.period_key!).filter(Boolean)
    : range === 'all_time' && monthlyBreakdown.data
    ? monthlyBreakdown.data.map((r) => r.period_key).filter((pk) => !selectedYear || pk.startsWith(selectedYear))
    : [];

  // Quarters that have started, so a picked one always has days in it.
  const quarterOptions = yearStart ? quartersFrom(yearStart).filter((q) => q <= thisMonthValue()) : [];

  const yearOptions = range === 'all_time' && monthlyBreakdown.data
    ? Array.from(new Set(monthlyBreakdown.data.map((r) => r.period_key.slice(0, 4)))).sort()
    : [];

  const categoryLabel =
    drillKind === 'month' ? monthLabel(selectedMonth!)
    : drillKind === 'quarter' ? quarterLabel(selectedQuarter!, fy)
    : drillKind === 'year' ? selectedYear!
    : RANGE_LABEL[range];

  const shownDates: DateBounds | undefined = drillKind === 'month' ? monthSpan(selectedMonth!) : effectiveBounds
    ?? (range === 'this_week' ? weekBounds(thisWeekValue())
      : range === 'this_month' ? monthSpan(thisMonthValue())
      : range === 'this_year' ? yearBounds(thisMonthValue().slice(0, 4))
      : range === 'this_fy' ? fySpan(thisMonthValue())
      : undefined);

  return (
    <>
      <div className="mb-4 flex flex-wrap items-center gap-2">
        <h1 className="mr-auto text-2xl font-bold tracking-tight max-sm:w-full">Dashboard</h1>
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
        {quarterOptions.length > 0 && (
          <Select value={selectedQuarter ?? '__all__'} onValueChange={(v) => setSelectedQuarter(v === '__all__' ? null : v)}>
            <SelectTrigger size="sm" className="w-[150px]">
              <SelectValue placeholder="All quarters" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="__all__">All quarters</SelectItem>
              {quarterOptions.map((q) => <SelectItem key={q} value={q}>{quarterLabel(q, fy)}</SelectItem>)}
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
        <InsightButton range={effectiveRange} dateBounds={effectiveBounds} label={categoryLabel} />
      </div>
      {readOnly ? (
        <p className="-mt-2 mb-4 text-sm text-muted-foreground">Read-only, live from Google Sheets — editing happens in the main app.</p>
      ) : config.data && !config.data.credentials_configured && !sheetsNoteHidden && (
        <p className="-mt-2 mb-4 flex items-center gap-1 text-sm text-muted-foreground">
          <span>No Google Sheet yet: everything works from this computer. <Link to="/settings?tab=sync" className="underline underline-offset-2">Set one up</Link></span>
          <Button variant="ghost" size="icon" className="size-6" aria-label="Hide this note" title="Hide this note" onClick={() => setSheetsNoteHidden(true)}>
            <X className="size-3.5" />
          </Button>
        </p>
      )}

      <InsightPanel range={effectiveRange} dateBounds={effectiveBounds} label={categoryLabel} />
      <OverviewCard
        early={early}
        summary={s}
        forecast={range === 'this_month' ? forecast.data : undefined}
        when={drillKind ? `in ${categoryLabel}` : WHEN[range]}
        goal={drillKind === 'month' || monthly ? g : undefined}
        goalWhen={goalPeriodKey ? `for ${monthLabel(goalPeriodKey)}` : 'for this month'}
        revealed={revealed}
      />
      {monthly && <AttentionList alerts={alerts.data} forecast={forecast.data} revealed={revealed} />}
      <KpiRow tiles={tiles} revealed={revealed} />

      <SortableGrid
        storageKey="dashboard.cardOrder"
        handle
        className="flex flex-wrap gap-5"
        items={[
          ...(has('calendar') ? [{ id: 'spending-map', node: resizableChart('spending-map', <SpendingMapCard revealed={revealed} focus={mapFocus} />), style: chartItemStyle('spending-map', '100%') }] : []),
          {
            id: 'categories', style: chartItemStyle('categories', '100%'),
            node: resizableChart('categories', (
              <CategoryTable
                tree={categoryTree.data} split={essentialSplit.data} range={effectiveRange} dateBounds={effectiveBounds} shownDates={shownDates}
                budgets={drillKind === 'month' ? monthBudget.data : effectiveRange === 'this_month' ? budget.data : undefined}
                label={categoryLabel} revealed={revealed}
              />
            )),
          },
          ...(envelopes.data?.envelopes.length ? [{ id: 'envelopes', node: resizableChart('envelopes', <EnvelopesCard revealed={revealed} />), style: chartItemStyle('envelopes') }] : []),
          ...(saveTargets.data && (!readOnly || saveTargets.data.targets.length) ? [{ id: 'save-targets', node: <SaveTargetsCard readOnly={readOnly} />, style: chartItemStyle('save-targets') }] : []),
          ...(balances.data?.accounts.length ? [{ id: 'balances', node: resizableChart('balances', <BalancesCard revealed={revealed} />), style: chartItemStyle('balances') }] : []),
          { id: 'trend', node: resizableChart('trend', <TrendChart data={trend.data} revealed={revealed} quarters={yearStart && !trendBounds ? { start: yearStart, fy } : undefined} title={trendBounds ? `Week by week, ${categoryLabel}` : undefined} months={monthlyBreakdown.data} />), style: chartItemStyle('trend') },
          { id: 'income-flow', node: resizableChart('income-flow', <IncomeFlowChart rows={monthlyBreakdown.data} revealed={revealed} />), style: chartItemStyle('income-flow') },
          { id: 'income', node: resizableChart('income', <IncomeChart rows={monthlyBreakdown.data} revealed={revealed} focus={monthsFocus} />), style: chartItemStyle('income') },
          { id: 'savings-rate-trend', node: resizableChart('savings-rate-trend', <SavingsRateTrendChart rows={monthlyBreakdown.data} revealed={revealed} focus={monthsFocus} />), style: chartItemStyle('savings-rate-trend') },
          { id: 'spending-pattern', node: resizableChart('spending-pattern', <SpendingPatternCard range={effectiveRange} dateBounds={effectiveBounds} revealed={revealed} />), style: chartItemStyle('spending-pattern') },
          { id: 'merchants', node: resizableChart('merchants', <MerchantsCard range={effectiveRange} dateBounds={effectiveBounds} revealed={revealed} />), style: chartItemStyle('merchants') },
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
