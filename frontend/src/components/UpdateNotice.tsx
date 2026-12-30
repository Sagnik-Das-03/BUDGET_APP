import { useEffect, useRef } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ArrowUpCircle, CheckCircle2, LoaderCircle, RefreshCw } from 'lucide-react';
import { cn } from '@/lib/utils';
import { api } from '../lib/api';
import { Button } from '@/components/ui/button';

const reloadPage = () => window.location.reload();

/** The installed Windows app: a newer version, one click away. Nothing shows
 *  otherwise. The setup closes the app and starts the new one, so this keeps
 *  asking until another version answers, then loads its page. `onlyNew` (the
 *  login screen): no "Check for updates" button while it is up to date. */
export function UpdateNotice({ reload = reloadPage, onlyNew = false }: { reload?: () => void; onlyNew?: boolean }) {
  const queryClient = useQueryClient();
  const start = useMutation({
    mutationFn: api.installUpdate,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['update'] }),
  });
  const update = useQuery({
    queryKey: ['update'], queryFn: api.updateStatus, retry: false, staleTime: 60 * 60 * 1000,
    refetchInterval: (q) => (['downloading', 'installing'].includes(q.state.data?.step ?? '') ? 1000 : 6 * 60 * 60 * 1000),
  });
  const check = useMutation({
    mutationFn: api.checkForUpdate,
    onSuccess: (d) => queryClient.setQueryData(['update'], d),
  });
  const { current, latest, step, progress, error, can_check } = update.data ?? {};
  const first = useRef<string | undefined>(undefined);
  useEffect(() => {
    if (!current) return;
    if (first.current && first.current !== current) reload();
    first.current ??= current;
  }, [current, reload]);

  if (!latest) {
    if (!can_check || onlyNew) return null;
    // Up to date as far as the last look knows: ask now, on request.
    const fine = check.isSuccess;
    return (
      <button
        type="button" disabled={check.isPending} onClick={() => check.mutate()} aria-label="Check for updates"
        className="group flex w-full items-center gap-2.5 rounded-lg border bg-card/60 px-2.5 py-2 text-left transition-all hover:-translate-y-px hover:bg-accent/50 hover:shadow-sm disabled:translate-y-0"
      >
        <span className={cn('grid size-7 shrink-0 place-items-center rounded-full transition-colors',
          fine ? 'bg-emerald-500/15 text-emerald-700 dark:text-emerald-400' : 'bg-muted text-muted-foreground group-hover:text-foreground')} aria-hidden="true">
          {fine ? <CheckCircle2 className="size-4" /> : <RefreshCw className={cn('size-3.5', check.isPending && 'animate-spin')} />}
        </span>
        <span className="min-w-0 flex-1 leading-tight">
          <span className="block truncate text-xs font-medium">{check.isPending ? 'Checking for updates…' : 'Check for updates'}</span>
          <span className={cn('block truncate text-[11px]', fine ? 'text-emerald-700 dark:text-emerald-400'
            : check.isError ? 'text-destructive' : 'text-muted-foreground')} aria-live="polite">
            {fine ? `Up to date (${current})` : check.isError ? (check.error as Error).message : `Budget Tracker ${current}`}
          </span>
        </span>
      </button>
    );
  }
  const working = step === 'downloading' || step === 'installing';
  const problem = step === 'failed' ? error : start.isError ? (start.error as Error).message : null;
  return (
    <div className="flex flex-col gap-2 rounded-lg border border-emerald-500/40 bg-gradient-to-br from-emerald-500/15 to-emerald-500/5 p-2.5 text-xs" role="status">
      <span className="flex items-center gap-2.5 font-medium">
        <span className="relative grid size-7 shrink-0 place-items-center rounded-full bg-emerald-600 text-white" aria-hidden="true">
          {!working && <span className="absolute inset-0 animate-ping rounded-full bg-emerald-500/40 motion-reduce:hidden" />}
          {working ? <LoaderCircle className="relative size-4 animate-spin" /> : <ArrowUpCircle className="relative size-4" />}
        </span>
        <span className="min-w-0 leading-tight">
          {step === 'downloading' ? `Downloading ${latest}: ${Math.round((progress ?? 0) * 100)}%`
            : step === 'installing' ? `Installing ${latest}` : `${latest} is available`}
          {!working && current && <span className="block text-[11px] font-normal text-muted-foreground">You have {current}</span>}
        </span>
      </span>
      {step === 'downloading' && (
        <span className="h-1 overflow-hidden rounded-full bg-emerald-500/20" aria-hidden="true">
          <span className="block h-full rounded-full bg-emerald-600 transition-[width]" style={{ width: `${Math.round((progress ?? 0) * 100)}%` }} />
        </span>
      )}
      {working
        ? <span className="text-muted-foreground">The app closes for a moment, then this page comes back by itself.</span>
        : <Button size="sm" className="h-7 text-xs" disabled={start.isPending} onClick={() => start.mutate()}>
            {problem ? 'Try again' : 'Update'}
          </Button>}
      {problem && !working && <span className="text-destructive">{problem}</span>}
    </div>
  );
}
