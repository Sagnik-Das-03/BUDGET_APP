import { useSyncExternalStore } from 'react';

// "Sync and close" was pressed: the whole app gives way to the closing
// screen (components/ClosingScreen.tsx), so nothing else keeps asking a
// server that is about to stop, and no "isn't answering" errors show.
let closing = false;
const listeners = new Set<() => void>();

function set(value: boolean) {
  closing = value;
  listeners.forEach((l) => l());
}

export const startClosing = () => set(true);
export const stopClosing = () => set(false);

export function useClosing(): boolean {
  return useSyncExternalStore(
    (l) => { listeners.add(l); return () => listeners.delete(l); },
    () => closing,
  );
}
