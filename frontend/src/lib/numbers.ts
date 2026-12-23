import { useSyncExternalStore } from 'react';

/** Whether amounts are shown, on every page at once: the eye in the top bar.
 * Hidden until shown, then remembered on this device, whichever profile is
 * open. While hidden, lib/format.ts writes MASK in place of every amount. */

/** In place of an amount while numbers are hidden. Always the same, so its
 * length doesn't give away how large the amount is. */
export const MASK = '••••••';

const KEY = 'shared:numbers.shown';
const listeners = new Set<() => void>();

function read(): boolean {
  try {
    return localStorage.getItem(KEY) === 'true';
  } catch {
    return false;
  }
}

let shown = read();

export const numbersHidden = () => !shown;

export function setNumbersShown(value: boolean) {
  shown = value;
  try {
    localStorage.setItem(KEY, String(value));
  } catch {
    /* still applies until the page is reloaded */
  }
  listeners.forEach((l) => l());
}

export function useNumbersShown(): boolean {
  return useSyncExternalStore((l) => { listeners.add(l); return () => listeners.delete(l); }, () => shown);
}
