import ReactECharts from 'echarts-for-react';
import { Fragment, useMemo, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import type { EChartsOption } from 'echarts';
import { ChevronRight, Tags } from 'lucide-react';
import { api, type DateBounds } from '../lib/api';
import { fmtMoney, fmtMoneyExact, fmtMoneySigned, fmtPct } from '../lib/format';
import { MASK, amountsFor } from '../lib/mask';
import type { BudgetVsActual, CategoryDrilldownNode, CategoryTrend, CategoryVolatility, EssentialSplit } from '../lib/types';
import { useLocalStorage } from '../lib/useLocalStorage';
import { useIsDark } from '@/lib/useIsDark';
import { chartTheme } from '@/lib/chartTheme';
import { ChartTypeToggle } from './ChartTypeToggle';
import { Badge } from '@/components/ui/badge';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { cn } from '@/lib/utils';

const VIEWS = [
  { type: 'table', label: 'Table' }, { type: 'bar', label: 'Bar' }, { type: 'hbar', label: 'H-Bar' },
  { type: 'pie', label: 'Pie' }, { type: 'donut', label: 'Donut' }, { type: 'sunburst', label: 'Sunburst' },
];
const THAN: Record<string, string> = {
  this_week: 'last week', this_month: 'last month', this_quarter: 'last quarter', this_year: 'last year', this_fy: 'last financial year',
};
const LISTED = 10;
const STEADY: Record<CategoryVolatility['status'], { label: string; tone: string }> = {
  stable: { label: 'Stable', tone: 'border-emerald-600/30 text-emerald-700 dark:text-emerald-400' },
  moderate: { label: 'Moderate', tone: 'border-amber-600/30 text-amber-700 dark:text-amber-400' },
  volatile: { label: 'Volatile', tone: 'border-red-600/30 text-red-700 dark:text-red-400' },
};
const GOOD = 'text-emerald-700 dark:text-emerald-400', BAD = 'text-red-700 dark:text-red-400', FAINT = 'text-muted-foreground';

interface Row {
  name: string; color: string; spent: number; spending: boolean; essential: boolean;
  node?: CategoryDrilldownNode; budget?: BudgetVsActual; change?: CategoryTrend; usual?: CategoryVolatility;
}
interface Said { text: string; tone?: string }

/** Everything about a category on one line: spent, its budget, the change, and
 * what is usual. Or the same as a chart. A category opens its transactions. */
export function CategoryTable({ tree, budgets, split, range, dateBounds, shownDates, label, revealed, height = 360 }: {
  tree: CategoryDrilldownNode[] | undefined;
  /** Of the month shown. Budgets are per month, so a year has none. */
  budgets: BudgetVsActual[] | undefined;
  split: EssentialSplit | undefined;
  range: string;
  dateBounds?: DateBounds;
  /** The days it covers, to open them in Transactions; nothing for all time. */
  shownDates?: DateBounds;
  label: string;
  revealed: boolean;
  height?: number | string;
}) {
  const [view, setView] = useLocalStorage('dashboard.categories.view', 'table');
  const [open, setOpen] = useState<string | null>(null);
  const t = chartTheme(useIsDark());
  const money = (v: number) => (revealed ? fmtMoney(v) : MASK);

  const categories = useQuery({ queryKey: ['categories'], queryFn: api.listCategories });
  const trends = useQuery({
    queryKey: ['categoryTrends', range, dateBounds?.date_from, dateBounds?.date_to],
    queryFn: () => api.categoryTrends(range, 'Expense', dateBounds), enabled: range in THAN,
  });
  const volatility = useQuery({ queryKey: ['categoryVolatility'], queryFn: () => api.categoryVolatility() });

  const rows = useMemo(() => {
    const find = <T extends { category: string }>(list: T[] | undefined, name: string) => list?.find((r) => r.category === name);
    return (categories.data ?? []).filter((c) => !c.is_income && !c.is_transfer).map((c): Row => {
      const node = tree?.find((n) => n.name === c.name);
      const budget = find(budgets, c.name);
      return {
        name: c.name, color: c.color_hex, spent: node?.value ?? 0, spending: c.counts_as_expense, essential: c.is_essential, node,
        budget: budget && budget.goal > 0 ? budget : undefined,
        change: range in THAN ? find(trends.data, c.name) : undefined, usual: find(volatility.data, c.name),
      };
    }).filter((r) => r.spent || r.budget || r.change || r.usual).sort((a, b) => b.spent - a.spent || a.name.localeCompare(b.name));
  }, [categories.data, tree, budgets, trends.data, volatility.data, range]);

  const spending = rows.filter((r) => r.spending), aside = rows.filter((r) => !r.spending);
  const total = spending.reduce((sum, r) => sum + r.spent, 0);
  const hasBudget = rows.some((r) => r.budget), hasChange = rows.some((r) => r.change), hasUsual = rows.some((r) => r.usual);
  const widest = Math.max(1, ...rows.map((r) => Math.max(r.spent, r.budget?.goal ?? 0)));
  const changed = spending.reduce((sum, r) => sum + (r.change?.delta_abs ?? 0), 0);
  // Why: the categories that moved most the same way as the total, and the
  // biggest one that went the other way.
  const movers = spending.filter((r) => Math.abs(r.change?.delta_abs ?? 0) >= 0.5)
    .sort((a, b) => Math.abs(b.change!.delta_abs) - Math.abs(a.change!.delta_abs));
  const drivers = Math.abs(changed) < 0.5 ? [] : movers.filter((r) => Math.sign(r.change!.delta_abs) === Math.sign(changed)).slice(0, 3);
  const against = Math.abs(changed) < 0.5 ? undefined : movers.find((r) => Math.sign(r.change!.delta_abs) === -Math.sign(changed));

  const option = useMemo<EChartsOption>(() => {
    const written = amountsFor(revealed);
    const nodes = tree ?? [];
    const base: EChartsOption = {
      backgroundColor: 'transparent', textStyle: { color: t.text }, animationDuration: 250,
      tooltip: {
        trigger: 'item', confine: true, valueFormatter: (v) => written.money(v as number),
        backgroundColor: t.tooltipBg, borderColor: t.tooltipBorder, textStyle: { color: t.text },
      },
    };
    if (view === 'bar' || view === 'hbar') {
      const flip = view === 'hbar';
      const names = {
        type: 'category' as const, data: nodes.map((n) => n.name), inverse: flip, axisTick: { show: false },
        axisLabel: { color: t.muted, interval: 0, rotate: flip ? 0 : 30 }, axisLine: { lineStyle: { color: t.grid } },
      };
      const amounts = { type: 'value' as const, splitNumber: 4, splitLine: { lineStyle: { color: t.grid } }, axisLabel: { color: t.muted, formatter: written.axis } };
      return {
        ...base, grid: { left: flip ? 4 : 24, right: 16, top: 12, bottom: 4, containLabel: true },
        xAxis: flip ? amounts : names, yAxis: flip ? names : amounts,
        series: [{
          type: 'bar', barMaxWidth: 34, cursor: 'pointer',
          data: nodes.map((n) => ({ name: n.name, value: n.value, itemStyle: { color: n.color, borderRadius: flip ? [0, 4, 4, 0] : [4, 4, 0, 0] } })),
        }],
      };
    }
    const gaps = { borderColor: t.tooltipBg, borderWidth: 2 };
    if (view === 'pie' || view === 'donut') {
      return {
        ...base,
        series: [{
          type: 'pie', radius: view === 'donut' ? ['46%', '74%'] : '74%', minShowLabelAngle: 6, itemStyle: gaps,
          label: { color: t.text, formatter: (p) => `${p.name} ${Math.round(p.percent ?? 0)}%` },
          data: nodes.map((n) => ({ name: n.name, value: n.value, itemStyle: { color: n.color } })),
        }],
      };
    }
    return {
      ...base,
      series: [{
        type: 'sunburst', radius: ['12%', '92%'], nodeClick: false, itemStyle: gaps,
        data: nodes.map((n) => ({
          name: n.name, value: n.value, itemStyle: { color: n.color },
          children: n.children.slice(0, 12).map((c) => ({ name: c.name, value: c.value, itemStyle: { color: n.color, opacity: 0.55 } })),
        })),
        label: { minAngle: 10, rotate: 'radial', color: '#fff', textBorderColor: 'rgb(0 0 0 / 0.45)', textBorderWidth: 2, width: 78, overflow: 'truncate' },
        levels: [{}, { r0: '12%', r: '58%' }, { r0: '58%', r: '92%', label: { width: 66 } }],
      }],
    };
  }, [tree, view, t, revealed]);

  const toggle = (name: string) => setOpen(name === open ? null : name);
  /** Opens one category in the table, from the sentence above it. */
  const show = (name: string) => { setView('table'); setOpen(name); };
  function pressed(p: { name?: string; treePathInfo?: { name: string }[] }) {
    const name = p.treePathInfo && p.treePathInfo.length > 1 ? p.treePathInfo[1].name : p.name;
    if (name) toggle(name);
  }

  function budgetText({ budget, spent }: Row): Said {
    if (!budget) return { text: 'none', tone: FAINT };
    const left = budget.goal - spent;
    if (budget.kind === 'target') return left > 0 ? { text: `${money(left)} to go` } : { text: 'reached', tone: GOOD };
    return left < 0 ? { text: `${money(-left)} over`, tone: BAD } : { text: `${money(left)} left` };
  }
  function changeText({ change }: Row): Said {
    if (!change) return { text: '–', tone: FAINT };
    if (Math.abs(change.delta_abs) < 0.5) return { text: 'same', tone: FAINT };
    return { text: revealed ? fmtMoneySigned(change.delta_abs) : MASK, tone: change.delta_abs > 0 ? BAD : GOOD };
  }
  const usualText = (u: CategoryVolatility) => (
    <>
      <span className={FAINT}>{money(u.avg_monthly)} a month</span>
      <Badge variant="outline" className={cn('font-normal', STEADY[u.status].tone)}>{STEADY[u.status].label}</Badge>
    </>
  );

  function details(row: Row) {
    const { node, budget } = row;
    const dates: Record<string, string> = shownDates?.date_from && shownDates.date_to ? { from: shownDates.date_from, to: shownDates.date_to } : {};
    const said = budgetText(row);
    return (
      <div className="flex flex-col gap-2 text-sm">
        {/* What the narrow table has no columns for. */}
        <div className="flex flex-col gap-1 @3xl:hidden">
          {budget && <p>Budget {money(budget.goal)}: <span className={said.tone}>{said.text}</span></p>}
          {row.usual && <p className="flex flex-wrap items-center gap-2">Usually {usualText(row.usual)}</p>}
          {row.spending && <p className={FAINT}>{row.essential ? 'Essential' : 'Not essential'}</p>}
        </div>
        {!node ? <p className={FAINT}>No transactions in this period.</p> : (
          <>
            <ul className="grid gap-x-10 gap-y-1 @3xl:grid-cols-2">
              {node.children.slice(0, LISTED).map((c) => (
                <li key={c.transaction_id} className="flex items-baseline gap-3">
                  <span className="w-20 shrink-0 text-xs text-muted-foreground tabular-nums">{c.date}</span>
                  <span className="mr-auto min-w-0 truncate" title={c.name}>{c.name}</span>
                  <span className="tabular-nums">{revealed ? fmtMoneyExact(c.value) : MASK}</span>
                </li>
              ))}
            </ul>
            <p className={FAINT}>
              {node.count > LISTED && `The ${LISTED} largest. `}
              <Link to={`/transactions?${new URLSearchParams({ category: row.name, ...dates })}`} className="font-medium text-foreground underline underline-offset-2">
                {node.count === 1 ? 'Show it in Transactions' : `Show all ${node.count.toLocaleString()} in Transactions`}
              </Link>
            </p>
          </>
        )}
      </div>
    );
  }

  const columns = 3 + Number(hasBudget) + Number(hasChange) + Number(hasUsual);
  function line(row: Row) {
    const isOpen = open === row.name, over = row.budget?.kind === 'cap' && row.spent > row.budget.goal;
    const budget = budgetText(row), change = changeText(row);
    return (
      <Fragment key={row.name}>
        <tr className="cursor-pointer border-t transition-colors hover:bg-muted/50" onClick={() => toggle(row.name)}>
          <td className="py-2 pr-3">
            <button type="button" aria-expanded={isOpen} className="flex max-w-full items-center gap-2 text-left" onClick={(e) => { e.stopPropagation(); toggle(row.name); }}>
              <ChevronRight className={cn('size-3.5 shrink-0 text-muted-foreground transition-transform motion-reduce:transition-none', isOpen && 'rotate-90')} />
              <span className="size-2.5 shrink-0 rounded-[3px]" style={{ backgroundColor: row.color }} />
              <span>{row.name}</span>
              {row.spending && row.essential && <span className="hidden rounded-full border px-2 text-[11px] text-muted-foreground @3xl:inline">essential</span>}
            </button>
          </td>
          <td className="w-[20%] py-2 pr-4 @2xl:w-[26%]">
            <div className="relative h-2.5 rounded bg-muted" title={row.budget && revealed ? `${fmtMoney(row.spent)} of ${fmtMoney(row.budget.goal)}` : undefined}>
              <div
                className={cn('absolute inset-y-0 left-0 rounded', over && 'bg-destructive')}
                style={{ width: `${(row.spent / widest) * 100}%`, backgroundColor: over ? undefined : row.color }}
              />
              {row.budget && <div className="absolute -inset-y-1 w-0.5 bg-foreground" style={{ left: `calc(${(row.budget.goal / widest) * 100}% - 2px)` }} />}
            </div>
          </td>
          <td className="py-2 pr-3 text-right whitespace-nowrap tabular-nums">
            <span className="font-medium">{money(row.spent)}</span>
            <span className="ml-2 hidden w-12 text-xs text-muted-foreground @2xl:inline-block">{row.spending && row.spent > 0 && total > 0 && fmtPct(row.spent / total)}</span>
          </td>
          {hasBudget && <td className={cn('hidden py-2 pr-3 text-right whitespace-nowrap tabular-nums @3xl:table-cell', budget.tone)}>{budget.text}</td>}
          {hasChange && (
            <td
              className={cn('py-2 text-right whitespace-nowrap tabular-nums @3xl:pr-3', change.tone)}
              title={row.change && revealed ? `${fmtMoney(row.change.previous)} → ${fmtMoney(row.change.current)}` : undefined}
            >
              {change.text}
            </td>
          )}
          {hasUsual && (
            <td className="hidden py-2 pl-3 whitespace-nowrap tabular-nums @3xl:table-cell">
              {row.usual ? <span className="flex items-center justify-between gap-2">{usualText(row.usual)}</span> : <span className={FAINT}>–</span>}
            </td>
          )}
        </tr>
        {isOpen && <tr><td colSpan={columns} className="pb-4 pl-5.5">{details(row)}</td></tr>}
      </Fragment>
    );
  }

  const opened = rows.find((r) => r.name === open);
  return (
    <Card>
      <CardHeader className="gap-2">
        <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 pr-14">
          <CardTitle className="flex items-center gap-2 text-sm font-semibold"><Tags className="size-4 text-primary" /> Categories, {/^(This|All) /.test(label) ? label.toLowerCase() : label}</CardTitle>
          <ChartTypeToggle value={view} onChange={setView} options={VIEWS} />
        </div>
        {hasChange && (
          <p className="text-sm text-muted-foreground">
            {Math.abs(changed) < 0.5 ? 'As much spent as' : <><span className="font-semibold text-foreground">{money(Math.abs(changed))} {changed > 0 ? 'more' : 'less'}</span> spent than</>} in the same days of {THAN[range]}
            {drivers.length > 0 && <>, mostly {drivers.map((r, i) => (
              <Fragment key={r.name}>
                {i > 0 && (i === drivers.length - 1 ? ' and ' : ', ')}
                <Mover name={r.name} delta={r.change!.delta_abs} revealed={revealed} onOpen={() => show(r.name)} />
              </Fragment>
            ))}</>}.
            {against && <> <Mover name={against.name} delta={against.change!.delta_abs} revealed={revealed} onOpen={() => show(against.name)} /> went the other way.</>}
          </p>
        )}
      </CardHeader>
      <CardContent className="@container flex flex-col gap-4">
        {split && split.essential + split.discretionary > 0 && (
          <div>
            <div className="flex h-3 gap-0.5 overflow-hidden rounded" aria-hidden>
              <div className="bg-teal-600" style={{ width: `${split.essential_pct * 100}%` }} />
              <div className="flex-1 bg-muted-foreground/35" />
            </div>
            <div className="mt-2 flex flex-wrap gap-x-6 gap-y-1 text-sm">
              {[
                { name: 'Essential', value: split.essential, pct: split.essential_pct, dot: 'bg-teal-600' },
                { name: 'Other', value: split.discretionary, pct: split.discretionary_pct, dot: 'bg-muted-foreground/35' },
              ].map((p) => (
                <span key={p.name} className="flex items-center gap-1.5">
                  <span className={cn('size-2.5 rounded-[3px]', p.dot)} />{p.name}
                  <span className="font-semibold tabular-nums">{money(p.value)}</span>
                  <span className="text-xs text-muted-foreground">{fmtPct(p.pct)}</span>
                </span>
              ))}
            </div>
          </div>
        )}
        {view !== 'table' ? (
          <>
            <ReactECharts option={option} className="w-full" style={{ height }} notMerge onEvents={{ click: pressed }} />
            {opened
              ? <div className="border-t pt-3"><p className="mb-2 text-sm font-semibold">{opened.name} {money(opened.spent)}</p>{details(opened)}</div>
              : <p className="text-xs text-muted-foreground">Press a category to see its transactions.</p>}
          </>
        ) : rows.length === 0 ? <p className="text-sm text-muted-foreground">Nothing spent in this period.</p> : (
          <table className="w-full border-collapse text-sm">
            <thead>
              <tr className="text-xs text-muted-foreground [&>th]:pb-1.5 [&>th]:font-medium">
                <th className="text-left">Category</th>
                <th className="text-left"><span className="sr-only @3xl:not-sr-only">{hasBudget ? 'Spent, and its budget' : ''}</span></th>
                <th className="pr-3 text-right">Spent<span className="ml-2 hidden w-12 @2xl:inline-block">Share</span></th>
                {hasBudget && <th className="hidden pr-3 text-right @3xl:table-cell">Budget</th>}
                {hasChange && <th className="text-right @3xl:pr-3">Than {THAN[range]}</th>}
                {hasUsual && <th className="hidden pl-3 text-left @3xl:table-cell">Usually, over 6 months</th>}
              </tr>
            </thead>
            <tbody>
              {spending.map(line)}
              {aside.length > 0 && (
                <tr><th colSpan={columns} scope="rowgroup" className="pt-4 pb-1.5 text-left text-xs font-medium text-muted-foreground">Set aside, not counted as spent</th></tr>
              )}
              {aside.map(line)}
            </tbody>
          </table>
        )}
      </CardContent>
    </Card>
  );
}

/** A category in the sentence on what changed: its name opens it below. */
function Mover({ name, delta, revealed, onOpen }: { name: string; delta: number; revealed: boolean; onOpen: () => void }) {
  return (
    <span className="whitespace-nowrap">
      <button type="button" onClick={onOpen} className="text-foreground underline decoration-dotted underline-offset-2">{name}</button>{' '}
      <span className={delta > 0 ? 'text-destructive' : 'text-emerald-700 dark:text-emerald-400'}>({revealed ? fmtMoneySigned(delta) : MASK})</span>
    </span>
  );
}
