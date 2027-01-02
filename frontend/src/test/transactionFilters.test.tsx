// @vitest-environment jsdom
import { act, renderHook } from '@testing-library/react';
import type { ReactNode } from 'react';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it } from 'vitest';
import { useTransactionFilters } from '../lib/useTransactionFilters';
import { CURRENT_MONTH, CURRENT_YEAR } from '../lib/transactionRows';

function start(url = '/transactions') {
  const wrapper = ({ children }: { children: ReactNode }) => <MemoryRouter initialEntries={[url]}>{children}</MemoryRouter>;
  return renderHook(() => useTransactionFilters(), { wrapper }).result;
}

describe('the Transactions filters', () => {
  it('open on this month, unchanged', () => {
    const f = start();
    expect(f.current.when).toEqual({ year: CURRENT_YEAR, month: CURRENT_MONTH, from: '', to: '' });
    expect(f.current.changed).toBe(false);
    expect(f.current.applied).toMatchObject({ year: CURRENT_YEAR, month: CURRENT_MONTH, category: undefined, search: undefined });
  });

  it('show a whole month or year as one, and other spans as dates', () => {
    const f = start();
    act(() => f.current.showPeriod({ date_from: '2026-02-01', date_to: '2026-02-28' }));
    expect(f.current.when).toEqual({ year: '2026', month: '2', from: '', to: '' });
    act(() => f.current.showPeriod({ date_from: '2025-01-01', date_to: '2025-12-31' }));
    expect(f.current.when).toEqual({ year: '2025', month: '', from: '', to: '' });
    act(() => f.current.showPeriod({ date_from: '2026-02-03', date_to: '2026-02-09' }));
    expect(f.current.when).toEqual({ year: '', month: '', from: '2026-02-03', to: '2026-02-09' });
    act(() => f.current.showDates('', ''));
    expect(f.current.when).toEqual({ year: CURRENT_YEAR, month: CURRENT_MONTH, from: '', to: '' });
  });

  it('open what the Dashboard asked for: one category of a period', () => {
    const f = start('/transactions?from=2026-11-01&to=2026-11-30&category=Food');
    expect(f.current.category).toEqual(['Food']);
    expect(f.current.when).toMatchObject({ year: '2026', month: '11' });
    expect(f.current.narrowed).toBe(true);
  });

  it('open the amounts an Ask answer was about', () => {
    const f = start('/transactions?from=2026-11-01&to=2026-11-30&type=Expense&min=500');
    expect(f.current.amount).toEqual({ min: '500', max: '' });
    expect(f.current.narrowed).toBe(true);
  });

  it('look at not-synced rows over all time, and reset back to this month', () => {
    const f = start();
    act(() => { f.current.setSearch('swiggy'); f.current.toggleNotSynced(); });
    expect(f.current.when).toMatchObject({ year: '', month: '' });
    expect(f.current.notSynced).toBe(true);
    act(() => f.current.reset());
    expect(f.current.changed).toBe(false);
    expect(f.current.search).toBe('');
  });

  it('save a view without its time, and open it on this month', () => {
    const f = start();
    act(() => { f.current.setCategory(['Food']); f.current.setType('Expense'); f.current.setAmount({ min: '100', max: '' }); f.current.showAllTime(); });
    const kept = f.current.snapshot();
    expect(kept).toMatchObject({ year: '', month: '', category: ['Food'], type: 'Expense', amountMin: '100' });
    act(() => f.current.reset());
    act(() => f.current.applyView({ id: 1, name: 'Food', filters: kept } as never));
    expect(f.current.when).toMatchObject({ year: CURRENT_YEAR, month: CURRENT_MONTH });
    expect(f.current.category).toEqual(['Food']);
    expect(f.current.amount).toEqual({ min: '100', max: '' });
  });

  it('take the filters AI search read from a sentence', () => {
    const f = start();
    act(() => f.current.applyParsed({ date_from: '2026-03-01', date_to: '2026-03-31', amount_min: 500, amount_max: null,
      category: ['Travel'], category_exclude: false, account: [], account_exclude: false, type: 'Expense', search: 'uber' } as never));
    expect(f.current.when).toMatchObject({ year: '2026', month: '3' });
    expect(f.current.amount).toEqual({ min: '500', max: '' });
    expect(f.current.search).toBe('uber');
  });
});
