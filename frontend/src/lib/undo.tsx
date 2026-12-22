import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from 'react';
import { X } from 'lucide-react';

const SHOWN_MS = 6000;

interface Note { id: number; message: string; undo: () => Promise<unknown> }
type Offer = (message: string, undo: () => Promise<unknown>) => void;

const UndoContext = createContext<Offer>(() => {});

/** `offer("Deleted …", () => api.restore…)` after a change: a note at the
 *  bottom for a few seconds with an Undo button. One at a time; a newer one
 *  replaces it. Hovering or focusing it keeps it open. */
export function useUndo(): Offer {
  return useContext(UndoContext);
}

export function UndoProvider({ children }: { children: ReactNode }) {
  const [note, setNote] = useState<Note | null>(null);
  const [state, setState] = useState<'idle' | 'undoing' | 'failed'>('idle');
  const [why, setWhy] = useState('');
  const [held, setHeld] = useState(false);
  const next = useRef(1);

  const offer = useCallback<Offer>((message, undo) => {
    setNote({ id: next.current++, message, undo });
    setState('idle');
  }, []);

  useEffect(() => {
    if (!note) setHeld(false);  // a removed note never gets its mouseleave
  }, [note]);

  useEffect(() => {
    if (!note || held || state === 'undoing') return;
    const timer = setTimeout(() => setNote(null), state === 'failed' ? SHOWN_MS * 2 : SHOWN_MS);
    return () => clearTimeout(timer);
  }, [note, held, state]);

  async function undo() {
    if (!note) return;
    setState('undoing');
    try {
      await note.undo();
      setNote(null);
    } catch (e) {
      setWhy((e as Error).message);
      setState('failed');
    }
  }

  return (
    <UndoContext.Provider value={offer}>
      {children}
      <div aria-live="polite" className="pointer-events-none fixed inset-x-0 bottom-4 z-50 flex justify-center px-4">
        {note && (
          <div
            key={note.id} role="status"
            onMouseEnter={() => setHeld(true)} onMouseLeave={() => setHeld(false)}
            onFocus={() => setHeld(true)} onBlur={() => setHeld(false)}
            className="pointer-events-auto flex max-w-xl min-w-0 items-center gap-4 rounded-lg border bg-popover px-4 py-2.5 text-sm text-popover-foreground shadow-lg"
          >
            <span className="min-w-0 truncate">
              {state === 'failed' ? `Couldn't undo that${why ? `: ${why}` : '.'}` : note.message}
            </span>
            {state !== 'failed' && (
              <button type="button" disabled={state === 'undoing'} onClick={undo} className="shrink-0 font-semibold underline underline-offset-2">
                {state === 'undoing' ? 'Undoing…' : 'Undo'}
              </button>
            )}
            <button type="button" aria-label="Close" onClick={() => setNote(null)} className="-mr-1 shrink-0 rounded p-1 text-muted-foreground hover:text-foreground">
              <X className="size-3.5" />
            </button>
          </div>
        )}
      </div>
    </UndoContext.Provider>
  );
}
