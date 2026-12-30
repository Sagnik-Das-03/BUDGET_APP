import { expect, test } from 'vitest';
import { budgetSplit, goalKind } from '../lib/budgetSplit';
import type { Category } from '../lib/types';

const cat = (name: string, extra: Partial<Category>) => ({
  id: 0, name, color_hex: '#000', is_active: true, counts_as_expense: true, is_essential: true,
  is_income: false, is_transfer: false, group_id: null, ...extra,
}) as Category;

const cats = [
  cat('RENT', {}), cat('Utilities', {}),
  cat('Shopping', { is_essential: false }), cat('Food-Order', { is_essential: false }),
  cat('Savings', { counts_as_expense: false }), cat('SIP', { counts_as_expense: false, is_essential: false }),
  cat('Income', { is_income: true }), cat('Travel', { is_essential: false }),
];

test('each goal counts as essential, discretionary or kept (savings and investments)', () => {
  expect(goalKind(cats[0])).toBe('essential');
  expect(goalKind(cats[2])).toBe('discretionary');
  expect(goalKind(cats[5])).toBe('kept');  // not spending, whatever its essential flag says
});

test('the split is a share of the monthly budget', () => {
  const goals = { RENT: 26000, Utilities: 2000, Shopping: 4000, 'Food-Order': 1000, Savings: 20000, SIP: 10000, Income: 5 };
  expect(budgetSplit(cats, goals, 100000)).toEqual([
    { kind: 'essential', amount: 28000, share: 0.28 },
    { kind: 'discretionary', amount: 5000, share: 0.05 },
    { kind: 'kept', amount: 30000, share: 0.3 },
  ]);
});

test('without a budget, a share of what is planned; nothing planned, nothing shared', () => {
  expect(budgetSplit(cats, { RENT: 3000, Shopping: 1000 }, null).map((p) => p.share)).toEqual([0.75, 0.25, 0]);
  expect(budgetSplit(cats, {}, null).map((p) => p.share)).toEqual([0, 0, 0]);
});
