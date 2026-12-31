// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { EChartsOption } from 'echarts';
import { averages, flowMonths, partsShown, setAsideShare, share } from '../lib/incomeFlow';
import type { MonthlyBreakdownRow } from '../lib/types';
import { MASK } from '../lib/mask';
import { setNumbersShown } from '../lib/numbers';

const drawn = vi.hoisted(() => ({ option: null as EChartsOption | null }));
vi.mock('../lib/api', () => ({ api: { listUsers: async () => [{ username: 'demo', is_active: true }], palette: async () => ({}) } }));
vi.mock('@/lib/echarts', () => ({ default: ({ option }: { option: EChartsOption }) => { drawn.option = option; return <div data-testid="chart" />; } }));
const { IncomeFlowChart } = await import('../components/IncomeFlowChart');

const row = (period_key: string, income: number, expenses: number, sip: number, cash_savings: number, other = 0): MonthlyBreakdownRow =>
  ({ period_key, income, expenses, sip, cash_savings, other, net: income - expenses, savings_rate: 0 });
const ROWS = [
  row('2026-10', 100000, 50000, 20000, 10000),
  row('2026-11', 80000, 90000, 5000, 0), // spent more than came in
  row('2026-12', 0, 3000, 0, 0), // nothing came in
];

describe('where income went: the numbers', () => {
  it('works out what was left, below 0 when more went out than came in', () => {
    expect(flowMonths(ROWS).map((m) => m.left)).toEqual([20000, -15000, -3000]);
  });

  it('shows "own groups" only when one was used', () => {
    expect(partsShown(flowMonths(ROWS)).map((p) => p.key)).toEqual(['spent', 'invested', 'saved', 'left']);
    expect(partsShown(flowMonths([row('2026-12', 1000, 100, 0, 0, 50)])).map((p) => p.key)).toContain('other');
  });

  it("each part's share of income: none without income, and Left never below 0", () => {
    const [oct, nov, dec] = flowMonths(ROWS);
    expect([share(oct, 'spent'), share(oct, 'invested'), share(oct, 'left')]).toEqual([0.5, 0.2, 0.2]);
    expect(share(nov, 'left')).toBe(0);
    expect(share(nov, 'spent')).toBe(1.125); // over 100%: overspent
    expect(share(dec, 'spent')).toBeNull();
  });

  it('averages each figure, and what was put aside as a share of income', () => {
    const avg = averages(flowMonths(ROWS.slice(0, 2)))!;
    expect(avg).toEqual({ income: 90000, spent: 70000, invested: 12500, saved: 5000, other: 0, left: 2500 });
    expect(setAsideShare(avg)).toBeCloseTo(17500 / 90000);
    expect(setAsideShare({ ...avg, income: 0 })).toBeNull();
    expect(averages([])).toBeNull();
  });
});

type Series = { name: string; type: string; stack?: string; data: (number | null)[] };
const series = () => (drawn.option!.series as Series[]).map((s) => [s.name, s.type, s.data]);

function show(revealed = true) {
  setNumbersShown(true);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><IncomeFlowChart rows={ROWS} revealed={revealed} /></QueryClientProvider>);
}
const pick = (view: string) => fireEvent.click(screen.getByRole('radio', { name: view }));

beforeEach(() => localStorage.clear());
afterEach(() => { cleanup(); drawn.option = null; });

describe('where income went: the views', () => {
  it('starts on amounts: the parts stacked, income as a line', () => {
    show();
    expect(series()).toEqual([
      ['Spent', 'bar', [50000, 90000, 3000]],
      ['Invested', 'bar', [20000, 5000, 0]],
      ['Saved', 'bar', [10000, 0, 0]],
      ['Left', 'bar', [20000, 0, 0]],
      ['Income', 'line', [100000, 80000, 0]],
    ]);
  });

  it('share: each part as a % of its month, nothing for a month without income, no income line', () => {
    show();
    pick('Share');
    expect(series()).toEqual([
      ['Spent', 'bar', [50, 112.5, null]],
      ['Invested', 'bar', [20, 6.3, null]],
      ['Saved', 'bar', [10, 0, null]],
      ['Left', 'bar', [20, 0, null]],
    ]);
    const y = drawn.option!.yAxis as { axisLabel: { formatter: (v: number) => string }; max: (v: { max: number }) => number };
    expect(y.axisLabel.formatter(50)).toBe('50%');
    expect([y.max({ max: 80 }), y.max({ max: 118.8 })]).toEqual([100, 125]); // room for an overspent month
  });

  it('trend: a line for each part, plus income', () => {
    show();
    pick('Trend');
    expect(series().map(([name, type]) => `${name} ${type}`)).toEqual(
      ['Spent line', 'Invested line', 'Saved line', 'Left line', 'Income line']);
  });

  it('table: newest month first, overspent in red, an average row, and it stays chosen', () => {
    show();
    pick('Table');
    expect(screen.queryByTestId('chart')).toBeNull();
    const table = screen.getByRole('region', { name: 'Where income went, by month' });
    const rows = within(table).getAllByRole('row').map((r) => within(r).queryAllByRole('cell').map((c) => c.textContent));
    expect(rows[1][0]).toBe('Dec 2026');
    expect(rows[2]).toEqual(['Nov 2026', '₹80,000', '₹90,000', '₹5,000', '₹0', '−₹15,000', '6.3%']);
    expect(rows[3].at(-1)).toBe('30.0%'); // October: 20,000 invested + 10,000 saved of 100,000
    expect(rows[1].at(-1)).toBe('–'); // no income that month
    expect(rows.at(-1)![0]).toBe('Average');
    cleanup();
    show();
    expect(screen.getByRole('region', { name: 'Where income went, by month' })).toBeTruthy();
  });

  it('hidden amounts stay hidden in the table and the tooltip; shares still show', () => {
    show(false);
    const tooltip = drawn.option!.tooltip as { formatter: (p: { dataIndex: number }[]) => string };
    expect(tooltip.formatter([{ dataIndex: 0 }])).toContain(`Spent: ${MASK}`);
    expect(tooltip.formatter([{ dataIndex: 1 }])).toContain(`Over income by: ${MASK}`);
    pick('Table');
    const table = screen.getByRole('region', { name: 'Where income went, by month' });
    expect(within(table).queryByText('₹80,000')).toBeNull();
    expect(within(table).getAllByText('30.0%').length).toBeGreaterThan(0);
  });
});
