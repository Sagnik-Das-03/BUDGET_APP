// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { setNumbersShown } from '../lib/numbers';

const row = (id: string, description: string, synced = true) => ({
  transaction_id: id, description, date: '2026-12-01', category: 'Food', account: 'SBI', transaction_type: 'Expense',
  amount: 100, deleted_at: '2026-12-20T10:00:00', can_permanently_delete: synced,
});
const server = vi.hoisted(() => ({
  rows: [] as unknown[], restored: [] as string[], deleted: [] as string[], bulk: [] as unknown[], read_only: false,
}));
vi.mock('../lib/api', () => ({
  api: {
    capabilities: async () => ({ read_only: server.read_only, features: {} }),
    listTrash: async () => server.rows,
    restoreTransaction: async (id: string) => { server.restored.push(id); return {}; },
    permanentDeleteTransaction: async (id: string) => { server.deleted.push(id); return {}; },
    bulkRestoreTransactions: async (ids: string[]) => { server.bulk.push({ restore: ids }); return {}; },
    bulkPermanentDeleteTransactions: async (ids: string[]) => { server.bulk.push({ delete: ids }); return { deleted: 1, blocked: 1 }; },
  },
}));
const { Trash } = await import('../pages/Trash');

function show() {
  setNumbersShown(true);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><Trash /></QueryClientProvider>);
}

beforeEach(() => {
  Object.assign(server, { rows: [row('T1', 'Chai'), row('T2', 'Taxi', false)], restored: [], deleted: [], bulk: [], read_only: false });
});
afterEach(cleanup);

describe('the Trash page', () => {
  it('restores a row', async () => {
    show();
    await screen.findByText('Chai');
    fireEvent.click(screen.getAllByRole('button', { name: /Restore/ })[0]);
    await waitFor(() => expect(server.restored).toEqual(['T1']));
  });

  it('deletes for good only after a yes, and not before the Sheet knows', async () => {
    show();
    await screen.findByText('Chai');
    const [chai, taxi] = screen.getAllByRole('button', { name: 'Delete Permanently' }) as HTMLButtonElement[];
    expect(taxi.disabled).toBe(true);
    expect(screen.getByText('awaiting sync')).toBeTruthy();
    fireEvent.click(chai);
    fireEvent.click(await screen.findByRole('button', { name: 'Cancel' }));
    await waitFor(() => expect(screen.queryByRole('button', { name: 'Confirm' })).toBeNull());
    expect(server.deleted).toEqual([]);
    fireEvent.click(chai);
    fireEvent.click(await screen.findByRole('button', { name: 'Confirm' }));
    await waitFor(() => expect(server.deleted).toEqual(['T1']));
  });

  it('acts on all selected rows, and says which were skipped', async () => {
    const alert = vi.spyOn(window, 'alert').mockImplementation(() => {});
    show();
    await screen.findByText('Chai');
    fireEvent.click(screen.getByRole('checkbox', { name: 'Select all trashed transactions' }));
    expect(screen.getByText('2 selected')).toBeTruthy();
    fireEvent.click(screen.getAllByRole('button', { name: 'Delete Permanently' })[0]);  // the bar's, above the rows
    fireEvent.click(await screen.findByRole('button', { name: 'Confirm' }));
    await waitFor(() => expect(server.bulk).toEqual([{ delete: ['T1', 'T2'] }]));
    await waitFor(() => expect(alert).toHaveBeenCalledWith(expect.stringContaining('1 skipped')));
    alert.mockRestore();
  });

  it('only lists, on a read-only copy', async () => {
    server.read_only = true;
    show();
    await screen.findByText('Chai');
    await waitFor(() => expect(screen.queryByRole('button', { name: /Restore/ })).toBeNull());
  });

  it('says when it is empty', async () => {
    server.rows = [];
    show();
    expect(await screen.findByText('The Trash is empty')).toBeTruthy();
  });
});
