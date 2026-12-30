import { useEffect, useRef } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Power, RefreshCw } from 'lucide-react';
import { api } from '../lib/api';
import { describe } from '../lib/accountSync';
import { SheetLink } from './SheetLink';
import { useCapabilities } from '../lib/useCapabilities';
import { startClosing } from '../lib/closing';
import { Button } from '@/components/ui/button';
import { Card } from '@/components/ui/card';
import { cn } from '@/lib/utils';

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
            size="sm" variant="outline"
            title="Send every profile's unsent changes to its Sheet, then stop the app on this computer"
            onClick={startClosing}
          >
            <Power className="size-4" /> Sync and close
          </Button>
        )}
      </div>
      {start.isError && <p className="px-6 pb-3 text-sm text-destructive">{(start.error as Error).message}</p>}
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
