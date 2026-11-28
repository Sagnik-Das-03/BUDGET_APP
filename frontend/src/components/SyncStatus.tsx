import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect, useRef } from 'react';
import { CheckCircle2, Loader2, RefreshCw, Settings2, TriangleAlert } from 'lucide-react';
import { api } from '../lib/api';
import { Button } from '@/components/ui/button';
import { cn } from '@/lib/utils';

export function SyncStatusWidget() {
  const queryClient = useQueryClient();
  const { data: status } = useQuery({
    queryKey: ['syncStatus'],
    queryFn: api.syncStatus,
    refetchInterval: 15000,
  });

  // This widget polls syncStatus on its own timer regardless of WHO started
  // the cycle - the background scheduler's own tick finishes just as often
  // as a manual "Sync now" click, and both need the same refresh. Without
  // this, every OTHER query (the Transactions table's per-row synced/
  // pending state above all) kept showing whatever it looked like before
  // the cycle ran until something else happened to refetch it - a page
  // reload, in practice, which is exactly the bug report this fixes.
  // Watching last_synced_at (not status.state) is what catches a cycle
  // that ran automatically, not just one this tab's own mutation kicked off.
  const lastSyncedAtRef = useRef<string | null | undefined>(undefined);
  useEffect(() => {
    if (status?.last_synced_at && status.last_synced_at !== lastSyncedAtRef.current) {
      if (lastSyncedAtRef.current !== undefined) {
        queryClient.invalidateQueries();
      }
      lastSyncedAtRef.current = status.last_synced_at;
    }
  }, [status?.last_synced_at, queryClient]);

  const syncNow = useMutation({
    mutationFn: api.syncNow,
    onSettled: () => queryClient.invalidateQueries({ queryKey: ['syncStatus'] }),
  });

  if (!status) return null;

  let label: string;
  let icon = <RefreshCw className="size-3.5" />;
  let cls = 'text-muted-foreground';

  if (status.state === 'not_configured') {
    label = 'Sync not configured';
    icon = <Settings2 className="size-3.5" />;
  } else if (status.state === 'syncing') {
    label = 'Syncing…';
    icon = <Loader2 className="size-3.5 animate-spin" />;
  } else if (status.state === 'error') {
    label = 'Sync failed';
    icon = <TriangleAlert className="size-3.5" />;
    cls = 'text-destructive';
  } else {
    const when = status.last_synced_at ? new Date(status.last_synced_at).toLocaleTimeString() : 'never';
    label = `Synced — ${when}`;
    icon = <CheckCircle2 className="size-3.5" />;
    cls = 'text-emerald-600 dark:text-emerald-400';
  }

  return (
    <div className={cn('flex flex-wrap items-center gap-1.5 text-xs font-medium', cls)}>
      {icon}
      <span>{label}</span>
      <Button
        variant="ghost"
        size="sm"
        className="h-6 px-2 text-xs"
        onClick={() => syncNow.mutate()}
        disabled={syncNow.isPending}
      >
        {syncNow.isPending ? '…' : 'Sync now'}
      </Button>
    </div>
  );
}
