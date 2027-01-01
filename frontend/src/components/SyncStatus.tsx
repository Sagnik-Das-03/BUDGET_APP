import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect, useRef } from 'react';
import { Link } from 'react-router-dom';
import { CheckCircle2, Circle, PauseCircle, Play, Clock, Info, Loader2, MinusCircle, RefreshCw, Settings2, TriangleAlert, XCircle } from 'lucide-react';
import { api } from '../lib/api';
import { fmtWhen } from '../lib/format';
import type { SyncStatus, SyncStep } from '../lib/types';
import { Button } from '@/components/ui/button';
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover';
import { cn } from '@/lib/utils';
import { useNow } from '../lib/useNow';

const STEP_LABEL: Record<SyncStep['key'], string> = {
  pull: 'Read your Google Sheet',
  push: 'Send your changes',
  tidy: 'Tidy the Transactions tab',
  months: 'Look for new month tabs',
  reports: 'Update report tabs',
  tab_order: 'Put tabs in order',
};

const plural = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;

function stepDetail(step: SyncStep): string {
  if (step.state === 'failed') return 'Failed';
  if (step.paused) return 'Sending new changes first';
  if (step.state === 'skipped') return step.key === 'push' ? 'Not sent' : 'Nothing changed';
  if (step.key === 'push' && step.state === 'running' && step.total) return `${step.done?.toLocaleString()} of ${step.total.toLocaleString()}`;
  if (step.key === 'reports' && step.state === 'running' && step.total) return `${step.done} of ${step.total}`;
  if (step.state !== 'done') return '';
  if (step.key === 'push') return step.pushed ? `${step.pushed} sent` : 'Nothing to send';
  if (step.key === 'pull') {
    const parts = [step.created ? `${step.created} new` : '', step.updated ? `${step.updated} changed` : ''].filter(Boolean);
    return parts.join(', ') || 'No changes';
  }
  return 'Done';
}

const TONE = {
  muted: 'text-muted-foreground',
  good: 'text-emerald-700 dark:text-emerald-400',
  wait: 'text-amber-700 dark:text-amber-400',
  bad: 'text-destructive',
};

/** The one line in the sidebar. Transactions being safe in the Sheet and the
 * Sheet's report tabs being redrawn are reported apart: the second can take
 * minutes, or fail, long after the first is done. */
function summarize(status: SyncStatus): { label: string; tone: keyof typeof TONE; Icon: typeof Clock; spin?: boolean } {
  const step = (key: SyncStep['key']) => status.steps.find((s) => s.key === key);
  const sent = step('push')?.state === 'done';
  const waiting = status.waiting > 0 ? `${plural(status.waiting, 'change')} waiting` : '';

  if (status.state === 'not_configured') return { label: 'Sync not configured', tone: 'muted', Icon: Settings2 };
  if (status.state === 'off') return { label: waiting ? `Sync off · ${waiting}` : 'Sync off', tone: 'muted', Icon: PauseCircle };
  if (status.state === 'syncing') {
    if (!sent) return { label: 'Syncing transactions…', tone: 'muted', Icon: Loader2, spin: true };
    const reports = step('reports');
    const tabs = reports?.state === 'running' && reports.total ? ` ${reports.done}/${reports.total}` : '';
    if (waiting) return { label: `${waiting} · sending next`, tone: 'wait', Icon: Loader2, spin: true };
    return { label: tabs ? `Synced · updating reports${tabs}` : 'Synced · finishing up', tone: 'good', Icon: Loader2, spin: true };
  }
  if (status.state === 'rate_limited' || status.state === 'error') {
    const limited = status.state === 'rate_limited';
    if (sent) return { label: 'Synced · report tabs will retry', tone: 'wait', Icon: limited ? Clock : TriangleAlert };
    return limited
      ? { label: 'Rate limited — retrying soon', tone: 'wait', Icon: Clock }
      : { label: 'Sync failed', tone: 'bad', Icon: TriangleAlert };
  }
  if (waiting) return { label: waiting, tone: 'wait', Icon: Clock };
  if (status.transactions_synced_at) return { label: `Synced — ${fmtWhen(status.transactions_synced_at)}`, tone: 'good', Icon: CheckCircle2 };
  return { label: 'Waiting for first sync', tone: 'muted', Icon: Clock };
}

/** Agrees with the line in the sidebar: nothing is "in the Sheet" before a first sync. */
function whereChangesAre(status: SyncStatus): string {
  if (status.state === 'not_configured') return "Sync isn't set up for this profile.";
  if (status.off) {
    const kept = status.waiting > 0 ? `${plural(status.waiting, 'change')} kept here. ` : '';
    return `${kept}Sync is off: nothing goes to or comes from the Sheet until you turn it on.`;
  }
  if (status.waiting > 0) {
    return `${plural(status.waiting, 'change')} not sent yet. ${status.waiting === 1 ? 'It goes' : 'They go'} with the next sync.`;
  }
  return status.transactions_synced_at ? 'All your changes are in the Sheet.' : "This profile hasn't synced with its Sheet yet.";
}

function StepIcon({ state }: { state: SyncStep['state'] }) {
  if (state === 'running') return <Loader2 className="size-3.5 animate-spin" />;
  if (state === 'done') return <CheckCircle2 className={cn('size-3.5', TONE.good)} />;
  if (state === 'failed') return <XCircle className={cn('size-3.5', TONE.bad)} />;
  if (state === 'skipped') return <MinusCircle className="size-3.5 text-muted-foreground" />;
  return <Circle className="size-3.5 text-muted-foreground/50" />;
}

export function SyncStatusWidget() {
  const queryClient = useQueryClient();
  const { data: status, isError } = useQuery({
    queryKey: ['syncStatus'],
    queryFn: api.syncStatus,
    staleTime: 0,
    // Quick while something is happening, so it never says "Syncing" long
    // after the sync is over.
    refetchInterval: (query) => (query.state.data?.state === 'syncing' ? 1500 : 10_000),
  });

  // Refreshes everything on the page (each transaction's synced/pending badge
  // above all) as soon as transactions are through, whoever started the sync:
  // this tab, another one, or the timer.
  const lastSyncedAtRef = useRef<string | null | undefined>(undefined);
  const syncedAt = status?.transactions_synced_at;
  useEffect(() => {
    if (syncedAt && syncedAt !== lastSyncedAtRef.current) {
      if (lastSyncedAtRef.current !== undefined) queryClient.invalidateQueries();
      lastSyncedAtRef.current = syncedAt;
    }
  }, [syncedAt, queryClient]);

  const refreshStatus = () => queryClient.invalidateQueries({ queryKey: ['syncStatus'] });
  const syncNow = useMutation({
    mutationFn: api.syncNow,
    // The request only returns when the whole cycle is over, so look right
    // after it has begun.
    onMutate: () => { setTimeout(refreshStatus, 300); },
    onSettled: refreshStatus,
  });
  const switchOff = useMutation({ mutationFn: api.syncOff, onSettled: refreshStatus });
  const now = useNow(status?.state === 'syncing');

  if (!status) return null;

  const { label, tone, Icon, spin } = isError
    ? { label: "Can't reach the server", tone: 'bad' as const, Icon: TriangleAlert, spin: false }
    : summarize(status);
  const syncing = status.state === 'syncing';
  const elapsed = syncing && status.started_at ? Math.max(0, Math.round((now - Date.parse(status.started_at)) / 1000)) : 0;

  return (
    // The status on its own line, its buttons on the next: -ml-2 takes back the
    // buttons' own padding, so their icons start where the status icon does.
    <div className="flex flex-col gap-1 text-xs font-medium">
      <div className={cn('flex items-center', TONE[tone])}>
      <Popover>
        <PopoverTrigger asChild>
          <button type="button" className="flex min-w-0 items-center gap-1.5 rounded-sm text-left hover:underline" title="Show sync details">
            <Icon className={cn('size-3.5 shrink-0', spin && 'animate-spin')} />
            <span>{label}</span>
            <Info className="size-3 shrink-0 opacity-60" />
          </button>
        </PopoverTrigger>
        <PopoverContent side="top" align="start" className="w-80 text-xs">
          <div className="flex flex-col gap-3">
            <div className="flex items-baseline justify-between gap-2">
              <span className="text-sm font-semibold">Google Sheets sync</span>
              {syncing && <span className="text-muted-foreground tabular-nums">{elapsed}s</span>}
            </div>

            {status.steps.length > 0 && (
              <ul className="flex flex-col gap-1.5">
                {status.steps.map((step) => (
                  <li key={step.key} className="flex items-center gap-2">
                    <StepIcon state={step.state} />
                    <span className={cn('flex-1', step.state === 'waiting' && 'text-muted-foreground')}>{STEP_LABEL[step.key]}</span>
                    <span className="text-muted-foreground tabular-nums">{stepDetail(step)}</span>
                  </li>
                ))}
              </ul>
            )}

            {status.google_wait_seconds > 0 && (
              <p className={TONE.wait}>
                Google allows a limited number of calls a minute. Continuing in {status.google_wait_seconds}s.
              </p>
            )}
            {status.last_error && !syncing && (
              <p className="max-h-24 overflow-y-auto break-words text-destructive">{status.last_error}</p>
            )}

            <div className="flex flex-col gap-1 border-t pt-2.5 text-muted-foreground">
              <span>{whereChangesAre(status)}</span>
              {status.off && syncing && <span className={TONE.wait}>Turning off after this round.</span>}
              {status.transactions_synced_at && <span>Transactions last synced at {fmtWhen(status.transactions_synced_at)}</span>}
              {status.conflicts > 0 && (
                <Link to="/conflicts" className={cn('underline', TONE.wait)}>
                  {plural(status.conflicts, 'conflict needs', 'conflicts need')} your decision
                </Link>
              )}
            </div>
          </div>
        </PopoverContent>
      </Popover>
      </div>
      <div className="-ml-2 flex items-center gap-0.5 text-muted-foreground empty:hidden">
      {status.state !== 'not_configured' && !status.off && (
        <Button
          variant="ghost" size="sm" className="h-6 gap-1.5 px-2 text-xs text-muted-foreground hover:text-foreground"
          onClick={() => syncNow.mutate()} disabled={syncNow.isPending || syncing}
        >
          <RefreshCw className="size-3.5" /> Sync now
        </Button>
      )}
      {syncNow.data?.queued && !syncing && (
        <span className="text-muted-foreground" title="Another profile is syncing: this one follows as soon as it's done">Queued</span>
      )}
      {status.state !== 'not_configured' && (
        <Button
          variant="ghost" size="sm" className="h-6 gap-1.5 px-2 text-xs text-muted-foreground hover:text-foreground"
          title={status.off ? 'Turn Google Sheets sync back on for this profile' : 'Stop syncing this profile with its Sheet. A round already running finishes first.'}
          onClick={() => switchOff.mutate(!status.off)} disabled={switchOff.isPending}
        >
          {status.off ? <><Play className="size-3.5" /> Turn on</> : <><PauseCircle className="size-3.5" /> Sync off</>}
        </Button>
      )}
      </div>
    </div>
  );
}
