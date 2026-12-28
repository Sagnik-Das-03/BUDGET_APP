import { useCallback, useRef, useState } from 'react';
import {
  AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent,
  AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle,
} from '@/components/ui/alert-dialog';
import { buttonVariants } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { cn } from '@/lib/utils';

interface ConfirmOptions {
  title?: string;
  /** Styles the confirm button red - on by default, since this hook exists mainly for
   * "are you sure you want to delete/permanently remove this" prompts. */
  destructive?: boolean;
  confirmLabel?: string;
}

interface ConfirmState extends ConfirmOptions {
  message: string;
  /** Asks for a password too (confirmPassword). */
  password?: boolean;
}

// Drop-in replacement for `if (confirm("...")) { ... }` that renders the app's own
// dialog instead of the browser's native one - use as `if (await confirm("...")) { ... }`
// inside an async handler, and render `{dialog}` once somewhere in the component's JSX.
export function useConfirmDialog() {
  const [state, setState] = useState<ConfirmState | null>(null);
  const [typed, setTyped] = useState('');
  const resolverRef = useRef<((value: string | null) => void) | undefined>(undefined);

  const ask = useCallback((message: string, password: boolean, options?: ConfirmOptions) => {
    setTyped('');
    setState({ message, destructive: true, ...options, password });
    return new Promise<string | null>((resolve) => {
      resolverRef.current = resolve;
    });
  }, []);
  const confirm = useCallback(
    async (message: string, options?: ConfirmOptions) => (await ask(message, false, options)) !== null, [ask],
  );
  /** The same, with a password box: what was typed, or null for Cancel. */
  const confirmPassword = useCallback((message: string, options?: ConfirmOptions) => ask(message, true, options), [ask]);

  function settle(ok: boolean) {
    const answer = ok ? typed : null;
    setState(null);
    setTyped('');
    resolverRef.current?.(answer);
  }

  const dialog = (
    <AlertDialog open={state !== null} onOpenChange={(open) => { if (!open) settle(false); }}>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>{state?.title ?? 'Are you sure?'}</AlertDialogTitle>
          <AlertDialogDescription>{state?.message}</AlertDialogDescription>
        </AlertDialogHeader>
        {state?.password && (
          <Input
            type="password" autoFocus placeholder="Admin password" aria-label="Admin password"
            value={typed} onChange={(e) => setTyped(e.target.value)}
            onKeyDown={(e) => { if (e.key === 'Enter' && typed) { e.preventDefault(); settle(true); } }}
          />
        )}
        <AlertDialogFooter>
          <AlertDialogCancel onClick={() => settle(false)}>Cancel</AlertDialogCancel>
          <AlertDialogAction
            className={cn(state?.destructive !== false && buttonVariants({ variant: 'destructive' }))}
            disabled={state?.password && !typed}
            onClick={() => settle(true)}
          >
            {state?.confirmLabel ?? 'Confirm'}
          </AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  );

  return { confirm, confirmPassword, dialog };
}
