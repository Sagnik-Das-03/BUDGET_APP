// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, describe, expect, it, vi } from 'vitest';
import type { EChartsOption } from 'echarts';
import type { BalancesView } from '../lib/types';
import { MASK } from '../lib/mask';
import { setNumbersShown } from '../lib/numbers';

const server = vi.hoisted(() => ({ view: null as unknown, chart: null as EChartsOption | null }));
vi.mock('../lib/api', () => ({ api: { balances: async () => server.view } }));
vi.mock('@/lib/echarts', () => ({ default: ({ option }: { option: EChartsOption }) => { server.chart = option; return null; } }));
const { BalancesCard } = await import('../components/BalancesCard');

const point = (month: string, balance: number) => ({ date: `${month}-28`, month, balance });
const account = (name: string, balance: number) =>
  ({ account: name, balance, checked: { date: '2026-11-01', balance }, checks: 1 });

function show(revealed = true) {
  setNumbersShown(true);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><MemoryRouter><BalancesCard revealed={revealed} /></MemoryRouter></QueryClientProvider>);
}
type Line = { name: string; data: (number | null)[] };
const lines = () => (server.chart!.series as Line[]).map((s) => [s.name, s.data]);

afterEach(() => { cleanup(); server.chart = null; });

describe('balances card', () => {
  it('is not there until a balance is typed in', async () => {
    server.view = { accounts: [], total: null, series: [] } satisfies BalancesView;
    show();
    await new Promise((r) => setTimeout(r, 20));
    expect(screen.queryByText('Balances')).toBeNull();
  });

  it("one account: its line, no total, and the last month is 'Now'", async () => {
    server.view = { accounts: [account('Bank', 12000)], total: 12000,
      series: [{ account: 'Bank', points: [point('2026-11', 10000), point('2026-12', 12000)] }] } satisfies BalancesView;
    show();
    expect(await screen.findByText('Balances')).toBeTruthy();
    expect(screen.queryByText('Total')).toBeNull();
    expect(lines()).toEqual([['Bank', [10000, 12000]]]);
    expect((server.chart!.xAxis as { data: string[] }).data).toEqual(['Nov', 'Now']);
  });

  it('adds up the accounts each month, counting one that started later as nothing before', async () => {
    server.view = { accounts: [account('Bank', 12000), account('Cash', 500.1)], total: 12500.1, series: [
      { account: 'Bank', points: [point('2026-10', 9000), point('2026-11', 10000), point('2026-12', 12000)] },
      { account: 'Cash', points: [point('2026-11', 300.05), point('2026-12', 500.1)] },
    ] } satisfies BalancesView;
    show();
    expect(await screen.findByText('Total')).toBeTruthy();
    expect(lines()).toEqual([
      ['Bank', [9000, 10000, 12000]],
      ['Cash', [null, 300.05, 500.1]],
      ['Total', [9000, 10300.05, 12500.1]],
    ]);
  });

  it('hidden amounts stay hidden, in the card and the chart', async () => {
    server.view = { accounts: [account('Bank', 12000), account('Cash', 500)], total: 12500,
      series: [{ account: 'Bank', points: [point('2026-12', 12000)] }, { account: 'Cash', points: [point('2026-12', 500)] }] } satisfies BalancesView;
    show(false);
    await screen.findByText('Total');
    expect(screen.getAllByText(MASK)).toHaveLength(3);
    const tooltip = server.chart!.tooltip as { valueFormatter: (v: number | null) => string };
    expect(tooltip.valueFormatter(12000)).toBe(MASK);
    expect(tooltip.valueFormatter(null)).toBe('–');
  });
});
