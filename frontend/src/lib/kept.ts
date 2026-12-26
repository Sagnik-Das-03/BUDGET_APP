import { useCallback, useSyncExternalStore } from 'react';

// State that outlives its component: the page area is rebuilt when the eye
// hides or shows amounts (App.tsx keys <main> on it), which wiped a half-done
// import. Kept in memory only, so a reload or a profile switch (which reloads)
// starts fresh. An answer that arrives while the page is being rebuilt lands
// here too, and the new page shows it.
const kept = new Map<string, unknown>();
const listeners = new Set<() => void>();

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

/** Like useState, for a value that has to survive the page being rebuilt. `initial`: a constant. */
export function useKept<T>(key: string, initial: T): [T, (next: T | ((prev: T) => T)) => void] {
  const read = useCallback(() => (kept.has(key) ? kept.get(key) : initial) as T, [key, initial]);
  const value = useSyncExternalStore(subscribe, read);
  const set = useCallback((next: T | ((prev: T) => T)) => {
    kept.set(key, typeof next === 'function' ? (next as (prev: T) => T)(read()) : next);
    listeners.forEach((listener) => listener());
  }, [key, read]);
  return [value, set];
}
