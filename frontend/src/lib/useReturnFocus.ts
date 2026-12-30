import { useRef } from 'react';

type FocusEvent = { preventDefault(): void; defaultPrevented: boolean };

/** A dialog opened from state, with no Radix Trigger, has nothing to give
 *  focus back to when it closes: the keyboard lands at the top of the page.
 *  This keeps what had focus as it opened and goes back to it on closing,
 *  if it's still on the page (a row deleted in the dialog isn't). Spread the
 *  handlers on the dialog's Content; a caller's own handlers still run first. */
export function useReturnFocus(own: { onOpenAutoFocus?: (e: Event) => void; onCloseAutoFocus?: (e: Event) => void }) {
  const opener = useRef<HTMLElement | null>(null);
  return {
    onOpenAutoFocus: (e: Event) => {
      // Radix asks before it moves focus in: what has focus now opened it.
      opener.current = document.activeElement instanceof HTMLElement && document.activeElement !== document.body
        ? document.activeElement : null;
      own.onOpenAutoFocus?.(e);
    },
    onCloseAutoFocus: (e: Event) => {
      own.onCloseAutoFocus?.(e);
      const el = opener.current;
      opener.current = null;
      if ((e as unknown as FocusEvent).defaultPrevented || !el?.isConnected) return;
      e.preventDefault();
      el.focus();
    },
  };
}
