import { describe, expect, it } from 'vitest';
import { matches, nextSort, sortRows } from '../lib/tableSort';

const rows = [{ k: 'b', n: 2 }, { k: 'a10', n: 5 }, { k: 'a9', n: 5 }];
const value = (r: { k: string; n: number }, key: 'k' | 'n') => r[key];

describe('table sort', () => {
  it('sorts numbers by size and text by name, ties kept', () => {
    expect(sortRows(rows, { key: 'n', dir: 'desc' }, value).map((r) => r.k)).toEqual(['a10', 'a9', 'b']);
    expect(sortRows(rows, { key: 'k', dir: 'asc' }, value).map((r) => r.k)).toEqual(['a9', 'a10', 'b']);
    expect(sortRows(rows, null, value)).toBe(rows);
  });
  it('cycles a column: first way, other way, as it came', () => {
    const one = nextSort(null, 'n', true);
    expect(one).toEqual({ key: 'n', dir: 'desc' });
    const two = nextSort(one, 'n', true);
    expect(two).toEqual({ key: 'n', dir: 'asc' });
    expect(nextSort(two, 'n', true)).toBeNull();
    expect(nextSort(two, 'k', false)).toEqual({ key: 'k', dir: 'asc' });
  });
  it('finds every word, any case', () => {
    expect(matches('GET /api/sync/status timeout', 'SYNC time')).toBe(true);
    expect(matches('GET /api/sync/status', 'sync ai')).toBe(false);
    expect(matches('anything', '  ')).toBe(true);
  });
});
