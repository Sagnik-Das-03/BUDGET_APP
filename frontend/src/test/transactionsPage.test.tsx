// @vitest-environment jsdom
// The Transactions page with rows in it: deleting (one or many) and editing
// each offer Undo, and the edit lock really stops changes.
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { Transaction } from '../lib/types';
import { setNumbersShown } from '../lib/numbers';
import { dayLabel } from '../lib/dates';

globalThis.ResizeObserver ??= class { observe() {} unobserve() {} disconnect() {} } as never;
vi.mock('echarts-for-react', () => ({ default: () => null }));
vi.mock('@/components/ui/select', () => import('./nativeSelect'));

const row = (id: string, description: string, amount: number, date: string): Transaction => ({
  transaction_id: id, date, description, amount, transaction_type: 'Expense', category: 'Food', account: 'Primary',
  period_key: date.slice(0, 7), notes: null, source: 'manual', sync_status: 'synced', created_at: date, updated_at: date,
});
const server = vi.hoisted(() => ({ calls: [] as unknown[][], rows: [] as unknown[], sheet: true }));
vi.mock('../lib/api', async () => {
  const { EMPTY } = await import('./emptyServer');
  const mine: Record<string, unknown> = {
    listTransactions: async () => server.rows,
    syncStatus: async () => ({ state: server.sheet ? 'idle' : 'not_configured' }),
    listCategories: async () => [{ id: 1, name: 'Food', color: '#f00', is_income: false, group_id: null }, { id: 2, name: 'Travel', color: '#00f', is_income: false, group_id: null }],
    deleteTransaction: async (id: string) => { server.calls.push(['delete', id]); return {}; },
    restoreTransaction: async (id: string) => { server.calls.push(['restore', id]); return {}; },
    bulkDeleteTransactions: async (ids: string[]) => { server.calls.push(['bulkDelete', ids]); return {}; },
    bulkRestoreTransactions: async (ids: string[]) => { server.calls.push(['bulkRestore', ids]); return {}; },
    updateTransaction: async (id: string, body: Record<string, unknown>) => { server.calls.push(['update', id, body]); return {}; },
  };
  const api = new Proxy({}, { get: (_t, name: string) => mine[name] ?? (EMPTY as Record<string, unknown>)[name] });
  return { api, ApiError: class extends Error { status = 0; } };
});
const { Transactions } = await import('../pages/Transactions');
const { UndoProvider } = await import('../lib/undo');

function show() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter><UndoProvider><Transactions /></UndoProvider></MemoryRouter>
    </QueryClientProvider>,
  );
}
const rowOf = async (description: string) => (await screen.findByText(description)).closest('tr')!;
/** The row's "More" menu (split, transfer, delete), opened from the keyboard as Radix allows in jsdom. */
async function menuOf(description: string) {
  fireEvent.keyDown(within(await rowOf(description)).getByRole('button', { name: `More for ${description}` }), { key: 'Enter' });
  return within(await screen.findByRole('menu'));
}

beforeEach(() => {
  localStorage.clear();
  server.rows = [row('T1', 'Swiggy dinner', 450, '2026-12-20'), row('T2', 'Metro card', 200, '2026-12-22'), row('T3', 'Groceries', 1300, '2026-12-24')];
});
afterEach(() => { cleanup(); server.calls = []; server.sheet = true; setNumbersShown(false); });

describe('the Transactions page', () => {
  it('lists the rows newest first, with the totals', async () => {
    show();
    await screen.findByText('Groceries');
    const order = screen.getAllByRole('row').map((r) => r.textContent).filter((t) => /Swiggy|Metro|Groceries/.test(t ?? ''));
    expect(order.map((t) => t!.match(/Swiggy dinner|Metro card|Groceries/)![0])).toEqual(['Groceries', 'Metro card', 'Swiggy dinner']);
  });

  it('Delete moves a row to the Trash, and Undo brings it back', async () => {
    show();
    fireEvent.click((await menuOf('Metro card')).getByRole('menuitem', { name: 'Delete' }));
    fireEvent.click(await screen.findByRole('button', { name: 'Undo' }));
    await vi.waitFor(() => expect(server.calls).toEqual([['delete', 'T2'], ['restore', 'T2']]));
  });

  it('editing a row saves only what is valid, and Undo puts the old values back', async () => {
    show();
    fireEvent.click(within(await rowOf('Swiggy dinner')).getByRole('button', { name: 'Edit Swiggy dinner' }));
    const amount = screen.getByLabelText('Amount');
    fireEvent.change(amount, { target: { value: '0' } });
    expect(screen.getByRole('button', { name: /Save/ })).toHaveProperty('disabled', true);
    fireEvent.change(amount, { target: { value: '475.5' } });
    fireEvent.change(screen.getByLabelText('Description'), { target: { value: 'Swiggy dinner, friends' } });
    fireEvent.click(screen.getByRole('button', { name: /Save/ }));
    await vi.waitFor(() => expect(server.calls[0]).toMatchObject(['update', 'T1', { amount: 475.5, description: 'Swiggy dinner, friends' }]));
    fireEvent.click(await screen.findByRole('button', { name: 'Undo' }));
    await vi.waitFor(() => expect(server.calls[1]).toMatchObject(['update', 'T1', { amount: 450, description: 'Swiggy dinner' }]));
  });

  it('select all, Delete selected asks first, then Undo restores them all', async () => {
    show();
    await screen.findByText('Groceries');
    fireEvent.click(screen.getByLabelText('Select all visible transactions'));
    expect(screen.getByText('3 selected')).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: /Delete selected/ }));
    expect(await screen.findByText(/Delete 3 selected transactions\? They go to the Trash\./)).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'Confirm' }));
    await vi.waitFor(() => expect(server.calls).toEqual([['bulkDelete', ['T3', 'T2', 'T1']]]));
    expect(screen.queryByText('3 selected')).toBeNull();
    fireEvent.click(await screen.findByRole('button', { name: 'Undo' }));
    await vi.waitFor(() => expect(server.calls.at(-1)).toEqual(['bulkRestore', ['T3', 'T2', 'T1']]));
  });

  it('with edits locked, nothing can be changed', async () => {
    show();
    fireEvent.click(await screen.findByLabelText('Enable editing transactions'));
    expect(screen.getByText('Edits locked')).toBeTruthy();
    const metro = await rowOf('Metro card');
    for (const name of ['Edit Metro card', 'More for Metro card']) {
      expect(within(metro).getByRole('button', { name })).toHaveProperty('disabled', true);
    }
    expect(screen.getByRole('button', { name: /Add/ })).toHaveProperty('disabled', true);
  });

  it('puts the rows under their day, and in amount order each row says its own day', async () => {
    show();
    await screen.findByText('Groceries');
    const heads = () => screen.getAllByRole('row').filter((r) => r.querySelectorAll('td').length === 1).map((r) => r.textContent);
    expect(heads()).toEqual(['2026-12-24', '2026-12-22', '2026-12-20'].map((d) => dayLabel(d)));  // in the browser's own date style
    fireEvent.click(within(screen.getByRole('columnheader', { name: /Amount/ })).getByRole('button'));
    expect(heads()).toEqual([]);
    expect(within(await rowOf('Groceries')).getByText(dayLabel('2026-12-24'))).toBeTruthy();
  });

  it('shows money in green with a plus, and amounts to the paisa', async () => {
    server.rows = [{ ...row('T9', 'Salary', 50000, '2026-12-01'), transaction_type: 'Income' }, row('T8', 'Metro card', 406.5, '2026-12-02')];
    setNumbersShown(true);
    show();
    expect(within(await rowOf('Salary')).getByText('+₹50,000').className).toMatch(/emerald/);
    expect(within(await rowOf('Metro card')).getByText('₹406.50')).toBeTruthy();
    expect(screen.queryByRole('columnheader', { name: 'Type' })).toBeNull();
  });

  it('has no Sync column or Not synced filter without a Google Sheet', async () => {
    show();
    expect(await screen.findByRole('columnheader', { name: 'Sync' })).toBeTruthy();
    expect(screen.getByRole('button', { name: /Not synced/ })).toBeTruthy();
    cleanup();
    server.sheet = false;
    show();
    await screen.findByText('Groceries');
    await vi.waitFor(() => expect(screen.queryByRole('columnheader', { name: 'Sync' })).toBeNull());
    expect(screen.queryByRole('button', { name: /Not synced/ })).toBeNull();
  });
});
