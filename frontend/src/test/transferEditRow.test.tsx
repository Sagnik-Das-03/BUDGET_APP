// @vitest-environment jsdom
import { cleanup, render, screen } from '@testing-library/react';
import { afterEach, expect, test, vi } from 'vitest';
import { EditTransactionRow } from '../components/transactions/TransactionRow';
import type { Transaction } from '../lib/types';

afterEach(cleanup);

const draft = { date: '2026-12-01', description: 'NEFT to SBI', amount: '700', transaction_type: 'Expense', category: 'Transfer', account: 'Cash' };
const row = (extra: object) => ({ transaction_id: 'T1', sync_status: 'pending', ...draft, amount: 700, ...extra }) as unknown as Transaction;
const show = (t: Transaction) => render(<table><tbody><EditTransactionRow t={t} draft={draft} onChange={vi.fn()}
  categories={[]} valid saving={false} error={null} onSave={vi.fn()} onCancel={vi.fn()} /></tbody></table>);

test('one side of a transfer: date and amount change on the other side too, category and type stay', () => {
  show(row({ transfer_profile: 'Asha-SBI' }));
  expect(screen.getByText('A new date or amount changes in Asha-SBI too.')).toBeTruthy();
  for (const box of screen.getAllByLabelText('Category')) expect(box.hasAttribute('disabled')).toBe(true);
  for (const box of screen.getAllByLabelText('Type')) expect(box.hasAttribute('disabled')).toBe(true);
  expect(screen.getByLabelText('Amount').hasAttribute('disabled')).toBe(false);
});

test('any other row: nothing locked, no note', () => {
  show(row({ transfer_profile: null }));
  expect(screen.queryByText(/changes in .* too/)).toBeNull();
  for (const box of screen.getAllByLabelText('Category')) expect(box.hasAttribute('disabled')).toBe(false);
});
