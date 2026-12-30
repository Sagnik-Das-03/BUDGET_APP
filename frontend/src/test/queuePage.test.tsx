// @vitest-environment jsdom
// The phone's Queue page: what is noted down there goes to the desktop.
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { PhoneQueue } from '../lib/types';
import { setNumbersShown } from '../lib/numbers';

const INR = { code: 'INR', symbol: '₹', grouping: 'en-IN' };
const server = vi.hoisted(() => ({
  queue: null as unknown as PhoneQueue, added: [] as unknown[], sent: 0, removed: [] as string[],
  due: [] as unknown[], searches: [] as boolean[], remembered: '' as string,
}));
vi.mock('@/components/ui/select', () => import('./nativeSelect'));
vi.mock('../components/PhoneRadar', () => ({ PhoneRadar: () => null }));
vi.mock('../lib/api', () => ({
  api: {
    phoneQueue: async () => server.queue,
    listUsers: async () => [{ username: 'Home', is_active: true }],
    queueCategory: async () => ({ category: server.remembered || null }),
    queueAdd: async (profile: string, t: unknown) => { server.added.push({ profile, ...(t as object) }); return server.queue; },
    queueSend: async () => { server.sent += 1; return server.queue; },
    queueRemove: async (id: string) => { server.removed.push(id); return server.queue; },
    queueDue: async (profile: string, key: string, add: boolean) => { server.due.push({ profile, key, add }); return server.queue; },
    queueSearch: async (on: boolean) => { server.searches.push(on); return server.queue; },
    queueFile: async () => ({ file: new File(['x'], 'queue.btq'), queue: server.queue }),
  },
}));
const { Queue } = await import('../pages/Queue');

function queue(over: Partial<PhoneQueue> = {}): PhoneQueue {
  return {
    link: { desktop: 'Desk', nearby: true, seconds_left: 30 },
    profiles: [
      { name: 'Home', currency: INR, accounts: ['SBI', 'HDFC'],
        categories: [{ name: 'Food', is_income: false }, { name: 'Salary', is_income: true }] },
      { name: 'Work', currency: INR, accounts: ['ICICI'], categories: [{ name: 'Travel', is_income: false }] },
    ],
    items: [
      { id: 'q1', profile: 'Home', date: '2026-12-29', description: 'Chai', amount: 20, transaction_type: 'Expense',
        category: 'Food', account: null, notes: null, state: 'waiting', created_at: 1 },
      { id: 'q2', profile: 'Home', date: '2026-12-28', description: 'Rent', amount: 26000, transaction_type: 'Expense',
        category: 'Food', account: null, notes: null, state: 'delivered', created_at: 2 },
    ],
    due: [],
    ...over,
  };
}

function show() {
  setNumbersShown(true);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><Queue /></QueryClientProvider>);
}

beforeEach(() => {
  Object.assign(server, { queue: queue(), added: [], sent: 0, removed: [], due: [], searches: [], remembered: '' });
});
afterEach(cleanup);

describe('the phone Queue page', () => {
  it('adds a typed expense to the queue of the open profile, with its account', async () => {
    show();
    await screen.findByText('Chai');
    fireEvent.change(screen.getByLabelText('Description'), { target: { value: '  Lunch ' } });
    fireEvent.change(screen.getByLabelText(/Amount/), { target: { value: '150' } });
    fireEvent.change(screen.getByLabelText('Date'), { target: { value: '2026-12-30' } });
    const addButton = screen.getByRole('button', { name: /Add to queue/ }) as HTMLButtonElement;
    expect(addButton.disabled).toBe(true);  // no category yet
    fireEvent.change(screen.getByLabelText('Category'), { target: { value: 'Food' } });
    fireEvent.change(screen.getByLabelText('Bank account'), { target: { value: 'HDFC' } });
    fireEvent.click(addButton);
    await waitFor(() => expect(server.added).toHaveLength(1));
    expect(server.added[0]).toEqual({ profile: 'Home', date: '2026-12-30', description: 'Lunch', amount: 150,
      transaction_type: 'Expense', category: 'Food', account: 'HDFC' });
    await waitFor(() => expect((screen.getByLabelText('Description') as HTMLInputElement).value).toBe(''));
  });

  it("drops a category the other profile doesn't have", async () => {
    show();
    await screen.findByText('Chai');
    fireEvent.change(screen.getByLabelText('Category'), { target: { value: 'Food' } });
    fireEvent.change(screen.getByLabelText('Profile'), { target: { value: 'Work' } });
    expect((screen.getByLabelText('Category') as HTMLSelectElement).value).toBe('');
    expect(screen.queryByLabelText('Bank account')).toBeNull();  // one account: no choice
  });

  it('picks the category from past transactions after a pause in typing', async () => {
    server.remembered = 'Food';
    show();
    await screen.findByText('Chai');
    fireEvent.change(screen.getByLabelText('Description'), { target: { value: 'Swiggy' } });
    expect(await screen.findByText('Category picked from your past transactions.', {}, { timeout: 2000 })).toBeTruthy();
    expect((screen.getByLabelText('Category') as HTMLSelectElement).value).toBe('Food');
  });

  it('sends what waits, and removes only what the desktop has not got', async () => {
    show();
    fireEvent.click(await screen.findByRole('button', { name: 'Send 1' }));
    await waitFor(() => expect(server.sent).toBe(1));
    expect(screen.getByText('Waiting for your yes on the desktop')).toBeTruthy();
    expect(screen.queryByRole('button', { name: 'Remove Rent' })).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: 'Remove Chai' }));
    await waitFor(() => expect(server.removed).toEqual(['q1']));
  });

  it('looks for the desktop when it is not near', async () => {
    server.queue = queue({ link: { desktop: 'Desk', nearby: false, seconds_left: 0 } });
    show();
    fireEvent.click(await screen.findByRole('button', { name: /Look for desktop/ }));
    await waitFor(() => expect(server.searches).toEqual([true]));
  });

  it('answers a payment that is due: add it, or not this month', async () => {
    server.queue = queue({ due: [{ profile: 'Home', key: 'rent', description: 'Flat rent', amount: 26000,
      category: 'Food', transaction_type: 'Expense', day: 1 }] });
    show();
    expect(await screen.findByText(/1st · Food · Home/)).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'Add Flat rent' }));
    fireEvent.click(screen.getByRole('button', { name: 'Not this month: Flat rent' }));
    await waitFor(() => expect(server.due).toHaveLength(2));
    expect(server.due).toEqual([{ profile: 'Home', key: 'rent', add: true }, { profile: 'Home', key: 'rent', add: false }]);
  });

  it('says how to link a desktop when there is none', async () => {
    server.queue = queue({ link: { desktop: '', nearby: false, seconds_left: 0 }, items: [] });
    show();
    expect(await screen.findByText(/open Devices and tap "Scan QR code"/)).toBeTruthy();
    expect(screen.queryByRole('button', { name: /as a file/ })).toBeNull();
  });
});
