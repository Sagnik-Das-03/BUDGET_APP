import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react';
import { UndoContext, type Offer } from './undoContext';
import { X } from 'lucide-react';

const SHOWN_MS = 6000;

interface Note { id: number; message: string; undo: () => Promise<unknown> }
export function UndoProvider({ children }: { children: ReactNode }) {
  const [note, setNote] = useState<Note | null>(null);
  const [state, setState] = useState<'idle' | 'undoing' | 'failed'>('idle');
  const [why, setWhy] = useState('');
  const [heldNote, setHeldNote] = useState<number | null>(null);
  const held = !!note && heldNote === note.id;  // a removed note never gets its mouseleave
  const next = useRef(1);

  const offer = useCallback<Offer>((message, undo) => {
    setNote({ id: next.current++, message, undo });
    setState('idle');
  }, []);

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
            onMouseEnter={() => setHeldNote(note.id)} onMouseLeave={() => setHeldNote(null)}
            onFocus={() => setHeldNote(note.id)} onBlur={() => setHeldNote(null)}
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
