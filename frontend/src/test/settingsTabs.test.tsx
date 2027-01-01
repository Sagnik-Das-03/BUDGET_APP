// @vitest-environment jsdom
// Settings with something in it: categories and bank accounts are added and
// deactivated (after asking), a category's kind and group change, and a
// backup file is read before it goes to the server.
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, describe, expect, it, vi } from 'vitest';

globalThis.ResizeObserver ??= class { observe() {} unobserve() {} disconnect() {} } as never;
vi.mock('echarts-for-react', () => ({ default: () => null }));
vi.mock('@/components/ui/select', () => import('./nativeSelect'));

const server = vi.hoisted(() => ({ calls: [] as unknown[][] }));
vi.mock('../lib/api', async () => {
  const { EMPTY } = await import('./emptyServer');
  const log = (name: string, answer: unknown = {}) => async (...args: unknown[]) => { server.calls.push([name, ...args]); return answer; };
  const mine: Record<string, unknown> = {
    listCategories: async () => [
      { id: 1, name: 'Food', color_hex: '#f00', is_income: false, is_transfer: false, is_essential: false, group_id: 10 },
      { id: 2, name: 'Salary', color_hex: '#0f0', is_income: true, is_transfer: false, is_essential: false, group_id: null },
    ],
    listCategoryGroups: async () => [{ id: 10, key: 'expense', name: 'Expenses' }, { id: 11, key: 'investment', name: 'Investments' }],
    listAccounts: async () => [{ id: 7, name: 'Primary' }],
    addCategory: log('addCategory'), deactivateCategory: log('deactivateCategory'),
    setCategoryEssential: log('setCategoryEssential'), setCategoryGroup: log('setCategoryGroup'),
    addAccount: log('addAccount'), deactivateAccount: log('deactivateAccount'),
    importTenantData: log('importTenantData', { transactions_created: 2, transactions_skipped_existing: 1 }),
    deletePendingTransactions: log('deletePendingTransactions', { total: 4 }),
  };
  const api = new Proxy({}, { get: (_t, name: string) => mine[name] ?? (EMPTY as Record<string, unknown>)[name] });
  return { api, ApiError: class extends Error { status = 0; } };
});
const { Settings } = await import('../pages/Settings');

function show(tab: string, cached: [string, unknown][] = []) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity }, mutations: { retry: false } } });
  for (const [key, data] of cached) client.setQueryData([key], data);
  render(<QueryClientProvider client={client}><MemoryRouter initialEntries={[`/settings?tab=${tab}`]}><Settings /></MemoryRouter></QueryClientProvider>);
}
const confirmIt = async () => fireEvent.click(await screen.findByRole('button', { name: 'Confirm' }));

afterEach(() => { cleanup(); server.calls = []; });

describe('Settings', () => {
  // Each tab is its own component, mounted when it's opened: by then what it
  // shows may already be loaded (another page asked first), and the boxes
  // must still start from it, not empty.
  it('a tab opened with its data already loaded fills its boxes from it', async () => {
    show('budgets', [['savingsGoal', { goal_amount: 25000 }]]);
    expect((await screen.findByPlaceholderText('e.g. 30000') as HTMLInputElement).value).toBe('25000');
    cleanup();
    show('sync', [['syncConfig', { sync_interval_seconds: 90, google_spreadsheet_id: 'sheet-1' }]]);
    expect((await screen.findByLabelText('Sync every') as HTMLInputElement).value).toBe('90');
    expect((screen.getByLabelText('Spreadsheet ID') as HTMLInputElement).value).toBe('sheet-1');
  });

  it('categories: add one, mark Food essential, move it to a group, deactivate it after asking', async () => {
    show('categories');
    fireEvent.change(await screen.findByPlaceholderText('New category name'), { target: { value: 'Pets' } });
    fireEvent.click(screen.getByRole('button', { name: 'Add Category' }));
    fireEvent.click(await screen.findByRole('button', { name: 'Discretionary' }));
    fireEvent.change(screen.getByLabelText('Food group'), { target: { value: 'investment' } });
    // Income has no kind or group to pick.
    expect(screen.queryByLabelText('Salary group')).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: 'Deactivate Food' }));
    await confirmIt();
    await vi.waitFor(() => expect(server.calls).toEqual([
      ['addCategory', 'Pets', '#898781'],
      ['setCategoryEssential', 1, true],
      ['setCategoryGroup', 1, 'investment'],
      ['deactivateCategory', 1],
    ]));
  });

  it('bank accounts: add one, and deactivating asks first', async () => {
    show('accounts');
    fireEvent.change(await screen.findByPlaceholderText('New account name'), { target: { value: 'Savings' } });
    fireEvent.click(screen.getByRole('button', { name: 'Add Account' }));
    fireEvent.click(await screen.findByRole('button', { name: 'Deactivate Primary' }));
    fireEvent.click(await screen.findByRole('button', { name: 'Cancel' }));
    await vi.waitFor(() => expect(server.calls).toEqual([['addAccount', 'Savings']]));
    fireEvent.click(screen.getByRole('button', { name: 'Deactivate Primary' }));
    await confirmIt();
    await vi.waitFor(() => expect(server.calls.at(-1)).toEqual(['deactivateAccount', 7]));
  });

  it('data: a file that is not JSON never reaches the server; a good one says what came in', async () => {
    show('data');
    const input = (await screen.findByRole('button', { name: 'Import from file' })).parentElement!.querySelector('input[type=file]')!;
    fireEvent.change(input, { target: { files: [new File(['not json'], 'backup.json')] } });
    expect(await screen.findByText('That file is not valid JSON.')).toBeTruthy();
    expect(server.calls).toEqual([]);
    fireEvent.change(input, { target: { files: [new File(['{"transactions": []}'], 'backup.json')] } });
    expect(await screen.findByText(/Imported 2 new transactions\s*\(1 already present, skipped\)\./)).toBeTruthy();
    expect(server.calls).toEqual([['importTenantData', { transactions: [] }]]);
  });

  it('data: deleting pending transactions asks first and says how many went', async () => {
    show('data');
    fireEvent.click(await screen.findByRole('button', { name: /Delete all pending transactions/ }));
    expect(await screen.findByText(/This cannot be undone from the UI/)).toBeTruthy();
    await confirmIt();
    await vi.waitFor(() => expect(server.calls).toEqual([['deletePendingTransactions']]));
    expect(await screen.findByText('Deleted 4 transactions.')).toBeTruthy();
  });
});
