// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { Transaction } from '../lib/types';
import { UndoContext } from '../lib/undoContext';
import { setNumbersShown } from '../lib/numbers';

const server = vi.hoisted(() => ({ splits: [] as unknown[], unsplits: [] as string[], refuse: '' }));
vi.mock('@/components/ui/select', () => import('./nativeSelect'));
vi.mock('@/lib/api', () => ({
  api: {
    listCategories: async () => [
      { id: 1, name: 'Food' }, { id: 2, name: 'Shopping' }, { id: 3, name: 'Transfer', is_transfer: true }],
    splitTransaction: async (id: string, parts: unknown) => {
      if (server.refuse) throw new Error(server.refuse);
      server.splits.push({ id, parts });
      return {};
    },
    unsplitTransaction: async (id: string) => { server.unsplits.push(id); return {}; },
  },
}));
const { SplitDialog } = await import('../components/transactions/SplitDialog');

const TXN = { transaction_id: 'TXN-1', description: 'Big Bazaar', amount: 1000, date: '2026-12-20', category: 'Food' } as Transaction;
let offered: { message: string; undo: () => Promise<unknown> }[] = [];
let closed = 0;

function show() {
  setNumbersShown(true);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <UndoContext.Provider value={(message, undo) => offered.push({ message, undo })}>
        <SplitDialog txn={TXN} onClose={() => { closed += 1; }} />
      </UndoContext.Provider>
    </QueryClientProvider>);
}
const amount = (n: number) => screen.getByLabelText(`Amount of part ${n}`) as HTMLInputElement;
const category = (n: number) => screen.getByLabelText(`Category of part ${n}`) as HTMLSelectElement;
const splitButton = () => screen.getByRole('button', { name: /^Split into/ }) as HTMLButtonElement;

beforeEach(() => { server.splits = []; server.unsplits = []; server.refuse = ''; offered = []; closed = 0; });
afterEach(cleanup);

describe('the Split dialog', () => {
  it('lets the first part take what the others leave, to the paisa', async () => {
    show();
    expect(amount(1).value).toBe('1000');
    fireEvent.change(amount(2), { target: { value: '333.33' } });
    expect(amount(1).value).toBe('666.67');
    expect(screen.getByText('Adds up')).toBeTruthy();
  });

  it('stops filling the first part once it is typed, and says what is left or too much', async () => {
    show();
    fireEvent.change(amount(1), { target: { value: '600' } });
    fireEvent.change(amount(2), { target: { value: '300' } });
    expect(amount(1).value).toBe('600');
    expect(screen.getByText(/100.*left to share/)).toBeTruthy();
    fireEvent.change(amount(2), { target: { value: '500' } });
    expect(screen.getByText(/100.*too much/)).toBeTruthy();
    expect(splitButton().disabled).toBe(true);
  });

  it('needs a category on every part, and offers no Transfer category', async () => {
    show();
    await screen.findAllByRole('option', { name: 'Shopping' });
    expect(screen.queryByRole('option', { name: 'Transfer' })).toBeNull();
    fireEvent.change(amount(2), { target: { value: '400' } });
    expect(splitButton().disabled).toBe(true);
    fireEvent.change(category(2), { target: { value: 'Shopping' } });
    expect(splitButton().disabled).toBe(false);
  });

  it('sends the parts, closes, and offers an undo that puts the row back', async () => {
    show();
    await screen.findAllByRole('option', { name: 'Shopping' });
    fireEvent.change(amount(2), { target: { value: '400' } });
    fireEvent.change(category(2), { target: { value: 'Shopping' } });
    fireEvent.click(splitButton());
    await waitFor(() => expect(server.splits).toHaveLength(1));
    expect(server.splits[0]).toEqual({ id: 'TXN-1', parts: [{ category: 'Food', amount: 600 }, { category: 'Shopping', amount: 400 }] });
    await waitFor(() => expect(closed).toBe(1));
    expect(offered[0].message).toBe('Split "Big Bazaar" into 2 parts');
    await offered[0].undo();
    expect(server.unsplits).toEqual(['TXN-1']);
  });

  it('keeps a removed part out of the sum and shows a refusal', async () => {
    server.refuse = 'This row was changed on another device.';
    show();
    await screen.findAllByRole('option', { name: 'Shopping' });
    fireEvent.click(screen.getByRole('button', { name: /Add part/ }));
    fireEvent.change(amount(2), { target: { value: '200' } });
    fireEvent.change(amount(3), { target: { value: '300' } });
    expect(amount(1).value).toBe('500.00');
    fireEvent.click(screen.getByRole('button', { name: 'Remove part 3' }));
    expect(amount(1).value).toBe('800.00');
    fireEvent.change(category(2), { target: { value: 'Shopping' } });
    fireEvent.click(splitButton());
    expect(await screen.findByText('This row was changed on another device.')).toBeTruthy();
    expect(closed).toBe(0);
  });
});
