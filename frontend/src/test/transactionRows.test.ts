import { describe, expect, it } from 'vitest';
import { buildQueryParams, computeTotals } from '../lib/transactionRows';
import type { Category, Transaction } from '../lib/types';

const cat = (name: string, o: Partial<Category> = {}): Category => ({
  id: 0, name, color_hex: '#000', is_active: true, counts_as_expense: true, is_essential: false, is_income: false,
  is_transfer: false, group_id: null, ...o,
});
const tx = (category: string, amount: number, type: 'Income' | 'Expense' = 'Expense') =>
  ({ transaction_id: category + amount, date: '2026-12-01', description: category, category, amount, transaction_type: type }) as Transaction;

describe('the Transactions page', () => {
  it('adds up income, spending, savings, investments and transfers apart', () => {
    const cats = new Map([
      ['Food', cat('Food')], ['SIP', cat('SIP', { counts_as_expense: false, group_id: 7 })],
      ['FD', cat('FD', { counts_as_expense: false, group_id: 3 })], ['Transfer', cat('Transfer', { is_transfer: true })],
    ]);
    const totals = computeTotals([tx('Salary', 1000, 'Income'), tx('Food', 200), tx('SIP', 100), tx('FD', 50),
      tx('Transfer', 30), tx('Transfer', 20, 'Income')], cats, 7);
    expect(totals).toMatchObject({ income: 1000, expenses: 200, investments: 100, savings: 50, movedOut: 30, movedIn: 20, net: 650 });
  });

  it('leaves out filters that are not set', () => {
    expect(buildQueryParams({ year: '2026', month: '', category: [], categoryExclude: false, account: ['SBI'], accountExclude: true,
      type: '', search: 'zomato', amountMin: '', amountMax: '500' })).toEqual({
      year: '2026', month: undefined, category: undefined, category_exclude: false, account: ['SBI'], account_exclude: true,
      type: undefined, search: 'zomato', amount_min: undefined, amount_max: '500',
    });
  });
});
