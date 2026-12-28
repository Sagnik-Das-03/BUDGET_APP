/** Sorting and searching for small tables (Admin > Speed and errors). */
export type SortDir = 'asc' | 'desc';
export interface Sort<K extends string> { key: K; dir: SortDir }

/** Rows ordered by one column; text compares by name, numbers by size. Ties keep their order. */
export function sortRows<T, K extends string>(rows: T[], sort: Sort<K> | null, value: (row: T, key: K) => string | number): T[] {
  if (!sort) return rows;
  const sign = sort.dir === 'asc' ? 1 : -1;
  return rows
    .map((row, i) => ({ row, i }))
    .sort((a, b) => {
      const x = value(a.row, sort.key);
      const y = value(b.row, sort.key);
      const c = typeof x === 'number' && typeof y === 'number' ? x - y : String(x).localeCompare(String(y), undefined, { numeric: true });
      return c * sign || a.i - b.i;
    })
    .map(({ row }) => row);
}

/** Clicking a column: sort by it (numbers biggest first), then the other way, then back to as it came. */
export function nextSort<K extends string>(current: Sort<K> | null, key: K, numeric: boolean): Sort<K> | null {
  const first: SortDir = numeric ? 'desc' : 'asc';
  if (!current || current.key !== key) return { key, dir: first };
  return current.dir === first ? { key, dir: first === 'asc' ? 'desc' : 'asc' } : null;
}

/** Every word of the search somewhere in the text, case ignored. */
export function matches(text: string, search: string): boolean {
  const hay = text.toLowerCase();
  return search.toLowerCase().split(/\s+/).filter(Boolean).every((w) => hay.includes(w));
}
