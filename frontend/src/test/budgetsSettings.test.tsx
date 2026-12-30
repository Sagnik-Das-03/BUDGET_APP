// @vitest-environment jsdom
// Settings > Budgets: goals typed as a percent or an amount, and a goal
// locked to a fixed amount, go to the server as what they are.
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { BudgetList } from '../lib/types';
import { setNumbersShown } from '../lib/numbers';

const server = vi.hoisted(() => ({ budgets: null as unknown, saved: [] as unknown[], cleared: [] as string[] }));
vi.mock('@/components/ui/select', () => import('./nativeSelect'));
vi.mock('echarts-for-react', () => ({ default: () => null }));
vi.mock('../lib/api', () => {
  const known: Record<string, unknown> = {
    capabilities: async () => ({ read_only: false, features: {} }),
    listBudgets: async () => server.budgets,
    budgetSuggestions: async () => [],
    listCategories: async () => [
      { id: 1, name: 'RENT', color: '#f00', is_essential: true, counts_as_expense: true },
      { id: 2, name: 'Food', color: '#0f0', is_essential: false, counts_as_expense: true },
    ],
    listUsers: async () => [{ username: 'Home', is_active: true, is_admin: false }],
    setBudget: async (category: string, goal: unknown) => { server.saved.push({ category, goal }); return {}; },
    clearBudget: async (category: string) => { server.cleared.push(category); return {}; },
  };
  // Everything else the page asks for answers with nothing.
  const api = new Proxy(known, {
    get: (t, name: string) => t[name] ?? (name.endsWith('Url') ? '' : async () => (name.startsWith('list') ? [] : {})),
  });
  return { api, ApiError: Error };
});
const { Settings } = await import('../pages/Settings');

const LIST: BudgetList = {
  base: { median: 100000, average: 100000, months: [] },
  goals: [
    { category: 'RENT', period_key: null, goal_amount: 26000, goal_percent: null, fixed: true },
    { category: 'Food', period_key: null, goal_amount: 10000, goal_percent: 10 },
  ],
} as unknown as BudgetList;

function show() {
  setNumbersShown(true);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><MemoryRouter initialEntries={['/settings?tab=budgets']}><Settings /></MemoryRouter></QueryClientProvider>);
}
const row = (category: string) => screen.getByLabelText(new RegExp(`^${category} goal`)).closest('tr') as HTMLElement;
const save = (category: string) => fireEvent.click(within(row(category)).getByRole('button', { name: 'Save' }));

beforeEach(() => { server.budgets = LIST; server.saved = []; server.cleared = []; });
afterEach(cleanup);

describe('Settings > Budgets', () => {
  it('shows a fixed goal as its amount, locked, and the others as a percent', async () => {
    show();
    const rent = await screen.findByLabelText('RENT goal amount') as HTMLInputElement;
    expect(rent.value).toBe('26000');
    expect(screen.getByRole('button', { name: /^RENT: a fixed amount/ }).getAttribute('aria-pressed')).toBe('true');
    expect((screen.getByLabelText('Food goal, percent of the monthly budget') as HTMLInputElement).value).toBe('10');
  });

  it('saves a percent as a percent, and an amount typed in Amount as its percent', async () => {
    show();
    const food = await screen.findByLabelText('Food goal, percent of the monthly budget');
    fireEvent.change(food, { target: { value: '12.5' } });
    save('Food');
    await waitFor(() => expect(server.saved).toHaveLength(1));
    expect(server.saved[0]).toEqual({ category: 'Food', goal: { goal_percent: 12.5 } });

    fireEvent.click(screen.getByRole('button', { name: 'Amount', exact: true } as never));
    fireEvent.change(screen.getByLabelText('Food goal amount'), { target: { value: '15000' } });
    save('Food');
    await waitFor(() => expect(server.saved).toHaveLength(2));
    expect(server.saved[1]).toEqual({ category: 'Food', goal: { goal_percent: 15 } });
  });

  it('keeps a locked row in money when the unit switches, and saves it fixed', async () => {
    show();
    await screen.findByLabelText('RENT goal amount');
    fireEvent.click(screen.getByRole('button', { name: 'Amount', exact: true } as never));
    fireEvent.click(screen.getByRole('button', { name: '% of budget', exact: true } as never));
    const rent = screen.getByLabelText('RENT goal amount') as HTMLInputElement;
    expect(rent.value).toBe('26000');
    fireEvent.change(rent, { target: { value: '27000' } });
    save('RENT');
    await waitFor(() => expect(server.saved).toHaveLength(1));
    expect(server.saved[0]).toEqual({ category: 'RENT', goal: { goal_amount: 27000, fixed: true } });
  });

  it('locks a percent goal to the amount it comes to, and unlocks back to a percent', async () => {
    show();
    await screen.findByLabelText('Food goal, percent of the monthly budget');
    fireEvent.click(screen.getByRole('button', { name: /^Food: follows your income/ }));
    expect((screen.getByLabelText('Food goal amount') as HTMLInputElement).value).toBe('10000');
    save('Food');
    await waitFor(() => expect(server.saved).toHaveLength(1));
    expect(server.saved[0]).toEqual({ category: 'Food', goal: { goal_amount: 10000, fixed: true } });

    fireEvent.click(screen.getByRole('button', { name: /^RENT: a fixed amount/ }));
    expect((screen.getByLabelText('RENT goal, percent of the monthly budget') as HTMLInputElement).value).toBe('26');
  });

  it('refuses a fixed goal of nothing, and clears a goal', async () => {
    const alert = vi.spyOn(window, 'alert').mockImplementation(() => {});
    show();
    fireEvent.change(await screen.findByLabelText('RENT goal amount'), { target: { value: '0' } });
    save('RENT');
    expect(alert).toHaveBeenCalledWith('Enter an amount above 0');
    expect(server.saved).toHaveLength(0);
    fireEvent.click(within(row('Food')).getByRole('button', { name: 'Clear' }));
    await waitFor(() => expect(server.cleared).toEqual(['Food']));
    alert.mockRestore();
  });
});
