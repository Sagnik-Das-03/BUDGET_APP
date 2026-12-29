// @vitest-environment jsdom
import { cleanup, render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, describe, expect, it } from 'vitest';
import { AccountAttention } from '../components/AccountAttention';
import { AccountTotals } from '../components/AccountTotals';
import { setNumbersShown } from '../lib/numbers';
import type { AccountAttention as Attention, ProfileOverview } from '../lib/types';

const INR = { code: 'INR', symbol: '₹', grouping: 'en-IN' };

function profile(name: string, income: number, expenses: number, extra: Partial<ProfileOverview> = {}): ProfileOverview {
  return {
    name, income, expenses, moved_in: 0, moved_out: 0, net: income - expenses, savings_rate: null, groups: [],
    currency: INR, ...extra,
  } as ProfileOverview;
}

afterEach(cleanup);

describe('the whole account strip', () => {
  it('adds the profiles up, leaving out money moved between them', () => {
    setNumbersShown(true);
    render(<AccountTotals profiles={[
      profile('HDFC', 50000, 20000, { moved_out: 5000 }),
      profile('SBI', 10000, 15000, { moved_in: 5000 }),
    ]} />);
    const strip = screen.getByRole('region', { name: 'The whole account' }).textContent!;
    expect(strip).toContain('Income₹60,000');
    expect(strip).toContain('Spent₹35,000');
    expect(strip).toContain('Kept₹25,000');
    expect(strip).toContain('Share kept41.7%');
    expect(strip).not.toContain('Net worth');  // nobody tracks a balance
  });

  it("isn't shown for one profile, nor added up across currencies", () => {
    const { container } = render(<AccountTotals profiles={[profile('HDFC', 1, 1)]} />);
    expect(container.textContent).toBe('');
    render(<AccountTotals profiles={[profile('HDFC', 1, 1), profile('Wise', 1, 1, { currency: { ...INR, code: 'EUR' } })]} />);
    expect(screen.getByText(/different currencies/)).toBeTruthy();
  });
});

const ATTENTION: Attention = {
  phone_waiting: 2, soon_days: 7, stale_days: 10,
  profiles: [
    { name: 'HDFC', repeating: [{ name: 'Flat rent', amount: 15000, due: '2026-12-05', late: false }],
      budgets: [{ category: 'Transport', goal: 500, actual: 600, over: true }], last_transaction: '2026-12-02', stale: false,
      waiting: 0, sync_state: 'idle', sync_error: '', synced_at: null },
    { name: 'SBI', repeating: [], budgets: [], last_transaction: '2026-11-01', stale: true,
      waiting: 3, sync_state: 'error', sync_error: 'Google said no', synced_at: null },
  ],
};

describe('needs attention', () => {
  it('lists each thing with its profile', () => {
    setNumbersShown(true);
    render(<MemoryRouter><AccountAttention data={ATTENTION} currencyOf={() => INR} /></MemoryRouter>);
    const card = screen.getByRole('region', { name: 'Needs attention' }).textContent!;
    expect(card).toContain('2 entries from the phone');
    expect(card).toMatch(/Flat rent, ₹15,000, due (5 Dec|Dec 5)\s*HDFC/);  // the day as this computer writes it
    expect(card).toContain('Transport: ₹600 of ₹500 spent, over budget');
    expect(card).toMatch(/Sync failed: Google said no\s*SBI/);
    expect(card).toMatch(/Nothing new since (1 Nov|Nov 1)/);
  });

  it('says when there is nothing to look at', () => {
    const calm = { ...ATTENTION, phone_waiting: 0, profiles: [{ ...ATTENTION.profiles[0], repeating: [], budgets: [] }] };
    render(<MemoryRouter><AccountAttention data={calm} currencyOf={() => INR} /></MemoryRouter>);
    expect(screen.getByText(/Nothing to look at/)).toBeTruthy();
  });
});
