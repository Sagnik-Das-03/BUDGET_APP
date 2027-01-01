// @vitest-environment jsdom
// The Dashboard and All profiles on a period's first days, and the clutter
// they leave out: no comparison or goal share yet, no ₹0 group tiles, one
// hide-numbers button, a Sheets note that can be put away.
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterAll, afterEach, beforeAll, describe, expect, it, vi } from 'vitest';
import type { ProfileOverview } from '../lib/types';
import { setNumbersShown } from '../lib/numbers';
import { daysSoFar, tooEarly } from '../lib/tooEarly';

globalThis.ResizeObserver ??= class { observe() {} unobserve() {} disconnect() {} } as never;
vi.mock('@/lib/echarts', () => ({ default: () => null }));
vi.mock('@/components/ui/select', () => import('./nativeSelect'));
const group = (key: string, name: string, total: number) => ({ key, name, total, counts_as_expense: true, built_in: true, color_hex: '#000', categories: [] });
vi.mock('../lib/api', async () => {
  const { EMPTY } = await import('./emptyServer');
  const mine: Record<string, unknown> = {
    summary: async () => ({ income: 90000, expenses: 13000, sip: 0, cash_savings: 0, net: 77000, savings_rate: 0.85, moved_in: 0, moved_out: 0,
      groups: [group('expense', 'Expenses', 13000), group('emi', 'EMI', 0), group('rent', 'Rent', 9000)] }),
    highlights: async () => ({ top_category: null, transaction_count: 3, avg_daily_spend: 13000, days: 1,
      comparison: { income_delta_pct: null, expenses_delta_pct: null, net_delta_pct: null, net_delta_abs: -13127, previous_range: { date_from: '2026-12-01', date_to: '2026-12-01' } } }),
    syncConfig: async () => ({ credentials_configured: false }),
  };
  const api = new Proxy(EMPTY, { get: (t, name: string) => mine[name] ?? t[name] });
  return { api, ApiError: class extends Error { status = 0; } };
});
const { Dashboard } = await import('../pages/Dashboard');
const { ProfileCard } = await import('../components/ProfileCard');

beforeAll(() => { vi.useFakeTimers({ toFake: ['Date'] }); vi.setSystemTime(new Date('2027-01-02T10:00:00')); });
afterAll(() => vi.useRealTimers());
afterEach(() => { cleanup(); localStorage.clear(); });

function open() {
  setNumbersShown(true);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><MemoryRouter><Dashboard /></MemoryRouter></QueryClientProvider>);
}
async function tile(label: string) {
  const hide = await screen.findByRole('button', { name: `Hide ${label} tile` }, { timeout: 3000 });
  return within(hide.parentElement!.parentElement!);
}

describe('how far into a period', () => {
  it('counts the days so far, today included', () => {
    expect(daysSoFar('this_month', '2027-01-02')).toBe(2);
    expect(daysSoFar('this_week', '2027-01-04')).toBe(1);  // a Monday
    expect(daysSoFar('this_year', '2027-02-01')).toBe(32);
    expect(daysSoFar('this_fy', '2027-04-03')).toBe(3);
    expect(daysSoFar('this_fy', '2027-01-01')).toBe(276);
    expect(daysSoFar('all_time', '2027-01-01')).toBeNull();
    expect([tooEarly('this_month', '2027-01-03'), tooEarly('this_month', '2027-01-04'), tooEarly('all_time', '2027-01-01')]).toEqual([true, false, false]);
  });
});

describe('the Dashboard on 2 January', () => {
  it('waits to compare, and leaves out a group with nothing in it', async () => {
    open();
    const vs = await tile('Net vs before');
    expect(vs.getByText('—')).toBeTruthy();
    expect(vs.getByText('Too early to compare')).toBeTruthy();
    expect(screen.queryByText('-₹13,127')).toBeNull();
    expect(await screen.findByRole('button', { name: 'Hide Rent tile' })).toBeTruthy();
    expect(screen.queryByRole('button', { name: 'Hide EMI tile' })).toBeNull();
  });

  it('has no second hide-numbers button, and the Sheets note can be put away for good', async () => {
    open();
    await tile('Net savings');
    expect(screen.queryByRole('button', { name: /^(Hide|Show) numbers$/ })).toBeNull();
    fireEvent.click(await screen.findByRole('button', { name: 'Hide this note' }));
    expect(screen.queryByText(/No Google Sheet yet/)).toBeNull();
    cleanup();
    open();
    await tile('Net savings');
    expect(screen.queryByText(/No Google Sheet yet/)).toBeNull();
  });
});

describe('a profile card on All profiles', () => {
  const p = (extra: Partial<ProfileOverview>) => ({
    name: 'Home', income: 90000, expenses: 13000, moved_in: 0, moved_out: 0, net: 77000, savings_rate: 0.85, groups: [], tags: [],
    color_slot: null, currency: { code: 'INR', symbol: '₹', grouping: 'en-IN' }, top_category: null, balance: null,
    before: { income: 90000, expenses: 370, moved_in: 0, moved_out: 0, net: 89630, savings_rate: 0.996, groups: [] }, ...extra,
  }) as ProfileOverview;
  const card = (compare: boolean) => render(<ProfileCard p={p({})} best={false} groups={[]} moves={{ in: false, out: false }} compare={compare} />);

  it('says a big jump as "35×", not as thousands of percent', () => {
    setNumbersShown(true);
    card(true);
    expect(screen.getByText('35×')).toBeTruthy();
    expect(screen.queryByText(/3\d{3}%/)).toBeNull();
  });

  it('shows no changes at all when it is too early to compare', () => {
    card(false);
    expect(screen.queryByText(/×|%.*points|points/)).toBeNull();
    expect(screen.queryByText('up')).toBeNull();
  });
});
