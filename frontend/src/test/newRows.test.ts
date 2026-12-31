// @vitest-environment jsdom
import { act, renderHook } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

const server = vi.hoisted(() => ({
  suggestion: '' as string, category: '' as string, amount: null as number | null, asked: [] as string[], fail: false,
}));
vi.mock('../lib/api', () => ({ api: {
  autocomplete: async (text: string) => {
    if (server.fail) throw new Error('No local model');
    server.asked.push(text);
    return { suggestion: server.suggestion };
  },
  categorize: async () => ({ category: server.category, amount: server.amount }),
} }));
const { useNewRows } = await import('../lib/useNewRows');

const FAVOURITE = { description: 'Milk', amount: 60, transaction_type: 'Expense', category: 'Food', account: 'Cash', times: 5 };
afterEach(() => { vi.useRealTimers(); Object.assign(server, { suggestion: '', category: '', amount: null, asked: [], fail: false }); });

function rows() {
  return renderHook(() => useNewRows()).result;
}

describe('rows typed in on the Transactions page', () => {
  it('only counts a row with a description, a category and an amount above 0', () => {
    const r = rows();
    const id = r.current.rows[0].id;
    act(() => r.current.update(id, { description: 'Lunch', category: 'Food', amount: '0' }));
    expect(r.current.valid).toEqual([]);
    act(() => r.current.update(id, { amount: '250' }));
    expect(r.current.valid.map((x) => x.description)).toEqual(['Lunch']);
  });

  it('always keeps one row, and reset leaves one empty row', () => {
    const r = rows();
    act(() => r.current.remove(r.current.rows[0].id));
    expect(r.current.rows).toHaveLength(1);
    act(() => r.current.add());
    act(() => r.current.remove(r.current.rows[0].id));
    expect(r.current.rows).toHaveLength(1);
    act(() => r.current.update(r.current.rows[0].id, { description: 'x' }));
    act(() => r.current.reset());
    expect(r.current.rows.map((x) => x.description)).toEqual(['']);
  });

  it('a favourite fills the first blank row, then adds one', () => {
    const r = rows();
    act(() => r.current.addFavourite(FAVOURITE));
    expect(r.current.rows.map((x) => [x.description, x.amount, x.category])).toEqual([['Milk', '60', 'Food']]);
    act(() => r.current.addFavourite({ ...FAVOURITE, description: 'Bread' }));
    expect(r.current.rows.map((x) => x.description)).toEqual(['Milk', 'Bread']);
  });

  it('a recurring income replaces the untouched first row, else is added', () => {
    const income = { description: 'Salary', amount: 90000, category: 'Salary', account: 'Bank' };
    const r = rows();
    act(() => r.current.addRecurringIncome(income as never));
    expect(r.current.rows.map((x) => [x.description, x.transaction_type])).toEqual([['Salary', 'Income']]);
    act(() => r.current.addRecurringIncome(income as never));
    expect(r.current.rows).toHaveLength(2);
  });

  it('typing asks for a suggestion once it pauses, and fills only what was not touched', async () => {
    vi.useFakeTimers();
    Object.assign(server, { suggestion: 'Swiggy order', category: 'Food', amount: 199 });
    const r = rows();
    const id = r.current.rows[0].id;
    act(() => r.current.describe(id, 'S')); // too short to ask
    act(() => r.current.describe(id, 'Sw'));
    act(() => r.current.describe(id, 'Swi'));
    await act(async () => { await vi.advanceTimersByTimeAsync(450); });
    expect(server.asked).toEqual(['Swi']); // once, for the last one
    expect(r.current.rows[0]).toMatchObject({ description: 'Swi', suggestion: 'Swiggy order', category: 'Food', amount: '199' });
    act(() => r.current.acceptSuggestion(id, 'Swiggy order'));
    expect(r.current.rows[0]).toMatchObject({ description: 'Swiggy order', suggestion: undefined });

    act(() => r.current.update(id, { category: 'Shopping', categoryTouched: true, amount: '', amountTouched: true }));
    act(() => r.current.describe(id, 'Swiggy'));
    await act(async () => { await vi.advanceTimersByTimeAsync(450); });
    expect(r.current.rows[0]).toMatchObject({ category: 'Shopping', amount: '' });
  });

  it('without the local model, typing still works', async () => {
    vi.useFakeTimers();
    server.fail = true;
    const r = rows();
    act(() => r.current.describe(r.current.rows[0].id, 'Rent'));
    await act(async () => { await vi.advanceTimersByTimeAsync(450); });
    expect(r.current.rows[0]).toMatchObject({ description: 'Rent', category: '' });
  });

  it("Quick add's category lands unless one was picked meanwhile", () => {
    const r = rows();
    const [a] = r.current.rows;
    act(() => r.current.add());
    const b = r.current.rows[1];
    act(() => r.current.update(b.id, { category: 'Travel', categoryThinking: true }));
    act(() => r.current.categoryFound(a.id, 'Food'));
    act(() => r.current.categoryFound(b.id, 'Food'));
    expect(r.current.rows.map((x) => [x.category, x.categoryThinking])).toEqual([['Food', false], ['Travel', false]]);
  });
});
