import { useSyncExternalStore } from 'react';

// "Sync and close" or a restart was asked for: the whole app gives way to its
// screen (components/ClosingScreen.tsx, RestartScreen.tsx), so nothing else
// keeps asking a server that is about to stop, and no "isn't answering"
// errors show.
export type Leaving = 'close' | 'restart' | null;
let leaving: Leaving = null;
const listeners = new Set<() => void>();

function set(value: Leaving) {
  leaving = value;
  listeners.forEach((l) => l());
}

export const startClosing = () => set('close');
export const startRestarting = () => set('restart');
export const stopClosing = () => set(null);

export function useClosing(): Leaving {
  return useSyncExternalStore(
    (l) => { listeners.add(l); return () => listeners.delete(l); },
    () => leaving,
  );
}
