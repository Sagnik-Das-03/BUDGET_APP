// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import type { Transaction } from '../lib/types';

const server = vi.hoisted(() => ({ asked: [] as unknown[], refuse: '' }));
vi.mock('@/components/ui/select', () => import('./nativeSelect'));
vi.mock('../lib/api', () => ({ api: {
  phoneQueue: async () => ({ link: {}, profiles: [{ name: 'home', currency: {}, accounts: [], categories: [
    { name: 'Food', is_income: false }, { name: 'Travel', is_income: false }, { name: 'Salary', is_income: true }] }],
  items: [], due: [] }),
  queueChange: async (...args: unknown[]) => {
    if (server.refuse) throw new Error(server.refuse);
    server.asked.push(args);
    return { link: {}, profiles: [], items: [], due: [] };
  },
} }));
const { AskChangeDialog } = await import('../components/AskChangeDialog');

const TXN = { transaction_id: 'T-7', date: '2026-12-20', description: 'Lunch', amount: 250, category: 'Food',
  transaction_type: 'Expense' } as Transaction;
let closed = 0;

function show() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><AskChangeDialog txn={TXN} profile="home" onClose={() => { closed += 1; }} /></QueryClientProvider>);
}
const send = () => screen.getByRole('button', { name: 'Ask the desktop' }) as HTMLButtonElement;

afterEach(() => { cleanup(); server.asked = []; server.refuse = ''; closed = 0; });

describe('asking the desktop to change a row, from the phone', () => {
  it('offers only categories of the same kind, and sends only a real change', async () => {
    show();
    await screen.findByRole('option', { name: 'Travel' });
    expect(screen.queryByRole('option', { name: 'Salary' })).toBeNull(); // income, for an expense
    expect(send().disabled).toBe(true); // nothing changed yet
    fireEvent.change(screen.getByLabelText('Amount'), { target: { value: '0' } });
    expect(send().disabled).toBe(true);
    fireEvent.change(screen.getByLabelText('Amount'), { target: { value: '300' } });
    fireEvent.change(screen.getByLabelText('Description'), { target: { value: '  ' } });
    expect(send().disabled).toBe(true); // no description
    fireEvent.change(screen.getByLabelText('Description'), { target: { value: ' Team lunch ' } });
    fireEvent.change(screen.getByLabelText('Category'), { target: { value: 'Travel' } });
    fireEvent.click(send());
    await vi.waitFor(() => expect(server.asked).toEqual([['home', 'T-7',
      { date: '2026-12-20', description: 'Team lunch', amount: 300, category: 'Travel' }]]));
    expect(closed).toBe(1);
  });

  it('asks before asking to delete it', async () => {
    show();
    fireEvent.click(screen.getByRole('button', { name: 'Delete' }));
    const ask = await screen.findByRole('alertdialog');
    expect(within(ask).getByText('Ask the desktop to delete Lunch?')).toBeTruthy();
    fireEvent.click(within(ask).getByRole('button', { name: 'Ask to delete' }));
    await vi.waitFor(() => expect(server.asked).toEqual([['home', 'T-7', null]]));
  });

  it('shows a refusal and stays open', async () => {
    server.refuse = 'Not linked to a desktop';
    show();
    fireEvent.change(screen.getByLabelText('Amount'), { target: { value: '260' } });
    fireEvent.click(send());
    expect(await screen.findByText('Not linked to a desktop')).toBeTruthy();
    expect(closed).toBe(0);
  });
});
