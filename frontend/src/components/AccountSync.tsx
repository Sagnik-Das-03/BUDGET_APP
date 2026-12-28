import { useEffect, useRef } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { CheckCircle2, Clock, Loader2, MinusCircle, PauseCircle, Power, RefreshCw, TriangleAlert } from 'lucide-react';
import { api } from '../lib/api';
import { fmtWhen } from '../lib/format';
import type { ProfileSync } from '../lib/types';
import { SheetLink } from './SheetLink';
import { useCapabilities } from '../lib/useCapabilities';
import { Button } from '@/components/ui/button';
import { Card } from '@/components/ui/card';
import { cn } from '@/lib/utils';

const GOOD = 'text-emerald-700 dark:text-emerald-400';
const WAIT = 'text-amber-700 dark:text-amber-400';

export function describe(p: ProfileSync): { text: string; tone: string; Icon: typeof Clock; spin?: boolean } {
  const changes = `${p.waiting} change${p.waiting === 1 ? '' : 's'} to send`;
  if (p.state === 'not_configured') return { text: 'No Google Sheet', tone: 'text-muted-foreground', Icon: MinusCircle };
  if (p.state === 'syncing') return { text: 'Syncing…', tone: 'text-muted-foreground', Icon: Loader2, spin: true };
  if (p.state === 'off') return { text: 'Sync off', tone: 'text-muted-foreground', Icon: PauseCircle };
  if (p.state === 'queued') return { text: 'Next in line', tone: 'text-muted-foreground', Icon: Clock };
  if (p.state === 'error') return { text: `Failed, will retry${p.waiting ? ` · ${changes}` : ''}`, tone: 'text-destructive', Icon: TriangleAlert };
  if (p.waiting) return { text: changes, tone: WAIT, Icon: Clock };
  if (p.synced_at) return { text: `Synced at ${fmtWhen(p.synced_at)}`, tone: GOOD, Icon: CheckCircle2 };
  return { text: 'Nothing to send', tone: 'text-muted-foreground', Icon: CheckCircle2 };
}

/** Every profile's sync at once. Only the open one syncs by itself; the rest
 * do it here, or when something is added to them from the phone. */
export function AccountSync() {
  const queryClient = useQueryClient();
  const sync = useQuery({
    queryKey: ['accountSync'], queryFn: api.accountSync,
    refetchInterval: (q) => (q.state.data?.some((p) => p.state === 'syncing' || p.state === 'queued') ? 1500 : 15_000),
  });
  const start = useMutation({
    mutationFn: api.accountSyncNow,
    onSuccess: (d) => queryClient.setQueryData(['accountSync'], d),
  });
  const { canClose } = useCapabilities();
  const close = useMutation({ mutationFn: api.syncAndClose });
  const profiles = sync.data ?? [];
  const busy = profiles.some((p) => p.state === 'syncing' || p.state === 'queued');
  const configured = profiles.filter((p) => p.state !== 'not_configured').length;

  // The Sheets may have brought something new for the figures.
  const wasBusy = useRef(false);
  useEffect(() => {
    if (wasBusy.current && !busy) {
      queryClient.invalidateQueries({ queryKey: ['accountView'] });
      queryClient.invalidateQueries({ queryKey: ['syncStatus'] });
    }
    wasBusy.current = busy;
  }, [busy, queryClient]);

  if (!sync.data) return null;
  if (close.isSuccess) {
    return (
      <Card className="gap-1 px-6 py-5">
        <div className="flex items-center gap-2 text-sm font-semibold"><Loader2 className="size-4 animate-spin" /> Sending every profile's changes, then closing</div>
        <p className="text-xs text-muted-foreground">
          Each profile's new and changed transactions go to its Sheet first; the report tabs are made at the next start.
          The app stops by itself after that, and this page won't answer any more: you can close it.
        </p>
      </Card>
    );
  }
  return (
    <Card className="gap-0 py-0">
      <div className="flex flex-wrap items-center gap-3 px-6 py-4">
        <div className="min-w-0 flex-1 basis-56">
          <div className="text-sm font-semibold">Google Sheets sync</div>
          <p className="text-xs text-muted-foreground">The open profile syncs by itself. This does them all, one after another.</p>
        </div>
        <Button size="sm" variant="outline" disabled={busy || !configured || start.isPending} onClick={() => start.mutate()}>
          <RefreshCw className={cn('size-4', busy && 'animate-spin')} /> {busy ? 'Syncing…' : 'Sync all'}
        </Button>
        {canClose && (
          <Button
            size="sm" variant="outline" disabled={close.isPending}
            title="Send every profile's unsent changes to its Sheet, then stop the app on this computer"
            onClick={() => close.mutate()}
          >
            <Power className="size-4" /> Sync and close
          </Button>
        )}
      </div>
      {start.isError && <p className="px-6 pb-3 text-sm text-destructive">{(start.error as Error).message}</p>}
      {close.isError && <p className="px-6 pb-3 text-sm text-destructive">{(close.error as Error).message}</p>}
      <ul className="divide-y border-t text-sm">
        {profiles.map((p) => {
          const { text, tone, Icon, spin } = describe(p);
          return (
            <li key={p.name} className="px-6 py-2.5">
              <div className="flex items-center gap-3">
                <span className="min-w-0 flex-1 truncate font-medium">{p.name}</span>
                <span className={cn('flex items-center gap-1.5 text-xs', tone)}>
                  <Icon className={cn('size-3.5', spin && 'animate-spin')} /> {text}
                </span>
                {p.spreadsheet_id ? <SheetLink id={p.spreadsheet_id} profile={p.name} /> : <span className="size-6 shrink-0" />}
              </div>
              {p.state === 'error' && p.error && <p className="mt-1 text-xs break-words text-muted-foreground">{p.error}</p>}
            </li>
          );
        })}
      </ul>
    </Card>
  );
}
