// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import type { Envelopes } from '../lib/types';
import { setNumbersShown } from '../lib/numbers';

const server = vi.hoisted(() => ({ view: null as unknown }));
vi.mock('../lib/api', () => ({ api: { envelopes: async () => server.view, getPalette: async () => ({}) } }));
vi.mock('echarts-for-react', () => ({ default: () => <div data-testid="chart" /> }));
const { EnvelopesCard } = await import('../components/EnvelopesCard');

const VIEW: Envelopes = {
  period_key: '2026-12', days_left: 9,
  base: { median: 50000, average: 52000, months: Array.from({ length: 6 }, (_, i) => ({ period_key: `2026-0${i + 4}`, income: 50000 })) },
  envelopes: [
    { category: 'Food', color: '#3b82f6', kind: 'cap', percent: 10, goal: 5000, spent: 1400, left: 3600, per_day: 400,
      last_month: { goal: 5000, spent: 4200, left: 800 } },
    { category: 'Shopping', color: '#f43f5e', kind: 'cap', percent: 4, goal: 2000, spent: 2500, left: -500, per_day: 0,
      last_month: { goal: 2000, spent: 2300, left: -300 } },
    { category: 'SIP', color: '#d97706', kind: 'target', percent: 20, goal: 10000, spent: 4000, left: 6000, per_day: null, last_month: null },
  ],
  goals_total: 17000, assigned_percent: 34, unassigned: 33000, safe_to_spend: 3600, safe_per_day: 400, net_left: 3100, unplanned_spent: 700,
  unspent: [{ period_key: '2026-11', unspent: 800, over: 300 }], unspent_total: 800,
};

function show(revealed = true) {
  setNumbersShown(true);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><EnvelopesCard revealed={revealed} /></QueryClientProvider>);
}

afterEach(cleanup);

describe('envelopes card', () => {
  it("shows what's left, what's over, what's to go, last month and the unspent total", async () => {
    server.view = VIEW;
    show();
    expect(await screen.findByText(/Envelopes, December/)).toBeTruthy();
    expect(screen.getByText(/3,600 left/)).toBeTruthy();
    expect(screen.getByText(/500 over/)).toBeTruthy();
    expect(screen.getByText(/6,000 to go/)).toBeTruthy();
    expect(screen.getByText(/Last month: .*800 unspent/)).toBeTruthy();
    expect(screen.getByText(/Last month: .*300 over/)).toBeTruthy();
    expect(screen.getByText(/Spent outside any envelope/)).toBeTruthy();
    expect(screen.getByText(/Unspent, last 12 months/)).toBeTruthy();
  });

  it('hides the amounts when they are hidden elsewhere', async () => {
    server.view = VIEW;
    show(false);
    await screen.findByText(/Envelopes, December/);
    expect(screen.queryByText(/3,600/)).toBeNull();
  });

  it('shows nothing without envelopes', async () => {
    server.view = { ...VIEW, envelopes: [] };
    const { container } = render(
      <QueryClientProvider client={new QueryClient()}><EnvelopesCard revealed /></QueryClientProvider>);
    await new Promise((r) => setTimeout(r, 0));
    expect(container.textContent).toBe('');
  });

  it('shows all the envelopes together, overspending taken off: under or over', async () => {
    server.view = VIEW;
    show();
    expect((await screen.findByText(/3,100 under/)).className).toContain('emerald');
    cleanup();
    server.view = { ...VIEW, net_left: -1250 };
    show();
    expect((await screen.findByText(/1,250 over/)).className).toContain('destructive');
  });
});
