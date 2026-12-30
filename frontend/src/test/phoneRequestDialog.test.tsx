// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, expect, test, vi } from 'vitest';

const mutate = vi.fn();
let items: object[] = [];
vi.mock('../lib/usePhoneInbox', () => ({
  usePhoneInbox: () => ({ data: { phone: 'Phone', phones: [{}], items } }),
  useDecide: () => ({ mutate, isPending: false, isError: false }),
}));
const { PhoneRequestDialog } = await import('../components/PhoneRequestDialog');

afterEach(() => { cleanup(); mutate.mockReset(); });

const before = { date: '2026-12-01', description: 'Coffee', amount: 120.5, category: 'Food' };
const add = { id: 'a', profile: 'Asha', date: '2026-12-02', description: 'Tea', amount: 20, category: 'Food', transaction_type: 'Expense', duplicate: null, currency: null };
const change = { id: 'c', profile: 'Asha', change: { kind: 'delete', transaction_id: 'T1', before }, duplicate: null, currency: null };

const show = () => render(<MemoryRouter><PhoneRequestDialog /></MemoryRouter>);

test('Accept in the pop-up takes only new transactions, never a change', () => {
  items = [add, change];
  show();
  expect(screen.getByText(/wants to add a transaction and change a transaction/)).toBeTruthy();
  fireEvent.click(screen.getByRole('button', { name: 'Accept' }));
  expect(mutate).toHaveBeenCalledWith([{ id: 'a', add: true }]);
});

test('only changes: nothing to accept here, just Review', () => {
  items = [change];
  show();
  expect(screen.queryByRole('button', { name: 'Accept' })).toBeNull();
  expect(screen.getByRole('button', { name: 'Review' })).toBeTruthy();
});
