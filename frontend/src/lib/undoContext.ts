import { createContext, useContext } from 'react';

export type Offer = (message: string, undo: () => Promise<unknown>) => void;

export const UndoContext = createContext<Offer>(() => {});

/** `offer("Deleted …", () => api.restore…)` after a change: a note at the
 *  bottom for a few seconds with an Undo button. One at a time; a newer one
 *  replaces it. Hovering or focusing it keeps it open. */
export function useUndo(): Offer {
  return useContext(UndoContext);
}
