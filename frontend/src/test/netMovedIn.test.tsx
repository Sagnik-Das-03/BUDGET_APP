// @vitest-environment jsdom
// A profile with no income of its own, living on money moved in from the
// account's other profiles: the Net savings and Savings rate tiles show what
// it kept of what came in, not minus its spending and 0%.
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, render, screen, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, describe, expect, it, vi } from 'vitest';
import type { EChartsOption } from 'echarts';
import type { MonthlyBreakdownRow, Totals } from '../lib/types';
import { setNumbersShown } from '../lib/numbers';

globalThis.ResizeObserver ??= class { observe() {} unobserve() {} disconnect() {} } as never;
const server = vi.hoisted(() => ({ summary: null as unknown }));
const drawn = vi.hoisted(() => ({ option: null as EChartsOption | null }));
vi.mock('@/lib/echarts', () => ({ default: ({ option }: { option: EChartsOption }) => { drawn.option = option; return null; } }));
vi.mock('@/components/ui/select', () => import('./nativeSelect'));
vi.mock('../lib/api', async () => {
  const { EMPTY } = await import('./emptyServer');
  const api = new Proxy(EMPTY, {
    get: (t, name: string) => (name === 'summary' ? async () => structuredClone(server.summary) : t[name]),
  });
  return { api, ApiError: class extends Error { status = 0; } };
});
const { Dashboard } = await import('../pages/Dashboard');
const { SavingsRateTrendChart } = await import('../components/SavingsRateTrendChart');

const totals = (t: Partial<Totals>) => ({ income: 0, expenses: 0, sip: 0, cash_savings: 0, net: 0, savings_rate: 0, groups: [], moved_in: 0, moved_out: 0, ...t });

/** One tile only: its header row holds the Hide button, the tile holds the row. */
async function tile(label: string) {
  const hide = await screen.findByRole('button', { name: `Hide ${label} tile` }, { timeout: 3000 });
  return within(hide.parentElement!.parentElement!);
}

function open() {
  setNumbersShown(true);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><MemoryRouter><Dashboard /></MemoryRouter></QueryClientProvider>);
}

afterEach(cleanup);

describe('Net savings and Savings rate with money moved in', () => {
  it('count the money moved in when nothing else came in', async () => {
    server.summary = totals({ expenses: 15000, moved_in: 20000, net: 5000, savings_rate: 0.25 });
    open();
    const net = await tile('Net savings');
    expect(await net.findByText(/20,000 moved in/)).toBeTruthy();
    const rate = await tile('Savings rate');
    expect(await rate.findByText('25.0%')).toBeTruthy();
    expect(rate.getByText('of what came in')).toBeTruthy();
  });

  it('give no rate when nothing came in at all', async () => {
    server.summary = totals({ expenses: 300, net: -300 });
    open();
    const rate = await tile('Savings rate');
    expect(await rate.findByText('—')).toBeTruthy();
    expect(rate.getByText('Nothing came in this period')).toBeTruthy();
  });

  it('say nothing extra for a profile without moves', async () => {
    server.summary = totals({ income: 1000, expenses: 250, net: 750, savings_rate: 0.75 });
    open();
    const rate = await tile('Savings rate');
    expect(await rate.findByText('75.0%')).toBeTruthy();
    expect(screen.queryByText(/moved in/)).toBeNull();
  });
});

describe('the savings-rate tile month by month', () => {
  it('takes the share of income and money moved in together', () => {
    const row = (period_key: string, r: Partial<MonthlyBreakdownRow>): MonthlyBreakdownRow =>
      ({ period_key, income: 0, expenses: 0, sip: 0, cash_savings: 0, other: 0, net: 0, savings_rate: 0, ...r });
    setNumbersShown(true);
    const client = new QueryClient();
    render(
      <QueryClientProvider client={client}><MemoryRouter>
        <SavingsRateTrendChart revealed rows={[
          row('2026-10', { moved_in: 20000, net: 5000 }),
          row('2026-11', { income: 10000, moved_in: 10000, net: 5000 }),
        ]} />
      </MemoryRouter></QueryClientProvider>);
    const values = ((drawn.option!.series as { data: { value: number }[] }[])[0].data).map((d) => d.value);
    expect(values.slice(-2)).toEqual([0.25, 0.25]);
  });
});
