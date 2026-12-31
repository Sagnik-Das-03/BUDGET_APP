// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import type { Transaction, TransferCandidates } from '../lib/types';
import { UndoContext } from '../lib/undoContext';
import { setNumbersShown } from '../lib/numbers';

const server = vi.hoisted(() => ({
  found: null as unknown, marked: [] as unknown[], unmarked: [] as string[], refuse: '',
}));
vi.mock('@/components/ui/select', () => import('./nativeSelect'));
vi.mock('../lib/api', () => ({ api: {
  transferCandidates: async () => server.found,
  markTransfer: async (body: unknown) => {
    if (server.refuse) throw new Error(server.refuse);
    server.marked.push(body);
    return {};
  },
  unmarkTransfer: async (id: string) => { server.unmarked.push(id); return {}; },
} }));
const { TransferDialog } = await import('../components/TransferDialog');

const TXN = { transaction_id: 'T-1', description: 'To savings', amount: 5000, date: '2026-12-20',
  transaction_type: 'Expense' } as Transaction;
const side = (id: string, why: string[] = []) =>
  ({ transaction_id: id, description: `Row ${id}`, amount: 5000, date: '2026-12-20', transaction_type: 'Income' as const, category: 'Transfer', why });
const candidates = (profiles: TransferCandidates['profiles']): TransferCandidates =>
  ({ transaction: side('T-1'), currency: 'INR', profiles } as TransferCandidates);

let offered: { message: string; undo: () => Promise<unknown> }[] = [];
let closed = 0;

function show(txn: Transaction | null = TXN) {
  setNumbersShown(true);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <UndoContext.Provider value={(message, undo) => offered.push({ message, undo })}>
        <TransferDialog txn={txn} onClose={() => { closed += 1; }} />
      </UndoContext.Provider>
    </QueryClientProvider>);
}
const profileBox = () => screen.getByLabelText(/^Moved to/) as HTMLSelectElement;
const pairBox = () => screen.getByLabelText(/^The same money in/) as HTMLSelectElement;
const markButton = () => screen.getByRole('button', { name: 'Mark as transfer' }) as HTMLButtonElement;

afterEach(() => { cleanup(); server.marked = []; server.unmarked = []; server.refuse = ''; offered = []; closed = 0; });

describe('mark as transfer', () => {
  it('starts on the profile that has a match, with its likeliest row, and says why', async () => {
    server.found = candidates([
      { profile: 'Home', currency: 'INR', same_currency: true, matches: [] },
      { profile: 'Savings', currency: 'INR', same_currency: true, matches: [side('S-9', ['says "NEFT"']), side('S-3')] },
    ]);
    show();
    await screen.findByText(/Why this one/);
    expect(profileBox().value).toBe('Savings');
    expect(pairBox().value).toBe('S-9');
    expect(screen.getByText('Why this one: says "NEFT"')).toBeTruthy();
    fireEvent.click(markButton());
    await vi.waitFor(() => expect(server.marked).toEqual([
      { transaction_id: 'T-1', other_profile: 'Savings', other_transaction_id: 'S-9' }]));
    expect(closed).toBe(1);
    expect(offered[0].message).toBe('Marked as transfer with Savings');
    await offered[0].undo();
    expect(server.unmarked).toEqual(['T-1']);
  });

  it('adds the other side when that profile has no match yet', async () => {
    server.found = candidates([{ profile: 'Savings', currency: 'INR', same_currency: true, matches: [] }]);
    show();
    await vi.waitFor(() => expect(pairBox().value).toBe('__create__'));
    fireEvent.click(markButton());
    await vi.waitFor(() => expect(server.marked).toEqual([
      { transaction_id: 'T-1', other_profile: 'Savings', create: true }]));
  });

  it('picking another profile starts over on its own rows', async () => {
    server.found = candidates([
      { profile: 'Savings', currency: 'INR', same_currency: true, matches: [side('S-9')] },
      { profile: 'Trip', currency: 'INR', same_currency: true, matches: [side('R-2')] },
    ]);
    show();
    await vi.waitFor(() => expect(pairBox().value).toBe('S-9'));
    fireEvent.change(pairBox(), { target: { value: '__create__' } });
    fireEvent.change(profileBox(), { target: { value: 'Trip' } });
    expect(pairBox().value).toBe('R-2');
  });

  it("can't add the other side in another currency: nothing to send", async () => {
    server.found = candidates([{ profile: 'Abroad', currency: 'EUR', same_currency: false, matches: [] }]);
    show();
    expect(await screen.findByText('Abroad uses EUR, so its side has to be added there first.')).toBeTruthy();
    expect(markButton().disabled).toBe(true);
  });

  it('says so when there is no other profile', async () => {
    server.found = candidates([]);
    show();
    expect(await screen.findByText('This account has no other profile to move money to.')).toBeTruthy();
    expect(markButton().disabled).toBe(true);
  });

  it('shows a refusal and stays open', async () => {
    server.found = candidates([{ profile: 'Savings', currency: 'INR', same_currency: true, matches: [side('S-9')] }]);
    server.refuse = 'That row is already a transfer.';
    show();
    await vi.waitFor(() => expect(markButton().disabled).toBe(false));
    fireEvent.click(markButton());
    expect(await screen.findByText('That row is already a transfer.')).toBeTruthy();
    expect(closed).toBe(0);
    expect(offered).toEqual([]);
  });
});
