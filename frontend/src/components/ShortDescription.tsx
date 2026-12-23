import { useState } from 'react';

/** The bank's narration shortened ("UPI to Ravi Kumar"), with the full text on
 * hover; a tap shows it too, for the phone, which has no hover. */
export function ShortDescription({ full, short }: { full: string; short?: string }) {
  const [open, setOpen] = useState(false);
  if (!short || short === full) return <>{full}</>;
  return (
    <button type="button" title={full} aria-expanded={open} onClick={() => setOpen((v) => !v)}
      className="cursor-help text-left underline decoration-dotted decoration-muted-foreground/50 underline-offset-4">
      {open ? full : short}
    </button>
  );
}
