import { useCallback, useEffect, useRef, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { CheckCircle2, Loader2, Power, TriangleAlert } from 'lucide-react';
import { api, ApiError } from '../lib/api';
import { stopClosing } from '../lib/closing';
import type { CloseResult } from '../lib/types';
import { describe } from './AccountSync';
import { Button } from '@/components/ui/button';
import { Card } from '@/components/ui/card';
import { cn } from '@/lib/utils';

type Sent = CloseResult['profiles'];
type Phase =
  | { k: 'sending' }
  | { k: 'failed'; profiles: Sent }
  | { k: 'stopping'; profiles: Sent | null; slow: boolean }
  | { k: 'closed'; profiles: Sent | null }
  | { k: 'refused'; message: string };

const SLOW_AFTER_MS = 30_000;

/** Whether the app still answers: an error, or the dev server's 502 once the app is gone, is "no". */
async function answers(): Promise<boolean> {
  try {
    const res = await fetch('/api/capabilities', { cache: 'no-store' });
    return res.status < 500;
  } catch {
    return false;
  }
}

/** "Sync and close", in place of the whole app (App.tsx): sends every
 *  profile's changes, says how each went, then waits for the app to stop and
 *  says so. If a profile's changes didn't go out, the person chooses. */
export function ClosingScreen() {
  const queryClient = useQueryClient();
  const installed = queryClient.getQueryData<{ installed?: boolean }>(['capabilities'])?.installed ?? false;
  const [phase, setPhase] = useState<Phase>({ k: 'sending' });
  const asked = useRef(false);

  const send = useCallback((force: boolean) => {
    setPhase({ k: 'sending' });
    api.syncAndClose(force).then(
      (r) => setPhase(r.closing ? { k: 'stopping', profiles: r.profiles, slow: false } : { k: 'failed', profiles: r.profiles }),
      // No answer at all: it stopped, or is stopping. Anything not sent goes at the next start.
      (e) => setPhase(e instanceof ApiError && e.status !== 0
        ? { k: 'refused', message: e.message }
        : { k: 'stopping', profiles: null, slow: false }),
    );
  }, []);

  useEffect(() => {
    if (asked.current) return;  // once, also in React's development double run
    asked.current = true;
    queryClient.cancelQueries();
    send(false);
  }, [queryClient, send]);

  // Each profile while its changes go out.
  const live = useQuery({
    queryKey: ['accountSync', 'closing'], queryFn: api.accountSync,
    refetchInterval: 1500, retry: false, enabled: phase.k === 'sending',
  });

  const stopping = phase.k === 'stopping';
  useEffect(() => {
    if (!stopping) return;
    const started = Date.now();
    const timer = window.setInterval(async () => {
      if (!(await answers())) {
        window.clearInterval(timer);
        setPhase((p) => ({ k: 'closed', profiles: p.k === 'stopping' ? p.profiles : null }));
        document.title = 'Budget Tracker (closed)';
      } else if (Date.now() - started > SLOW_AFTER_MS) {
        setPhase((p) => (p.k === 'stopping' && !p.slow ? { ...p, slow: true } : p));
      }
    }, 1000);
    return () => window.clearInterval(timer);
  }, [stopping]);

  const keepOpen = () => {
    stopClosing();
    queryClient.invalidateQueries();
  };

  return (
    <main id="main" className="flex min-h-screen items-center justify-center bg-background p-4">
      <Card className="w-full max-w-lg gap-3 px-6 py-6" role="status" aria-live="polite">
        {phase.k === 'sending' && (
          <>
            <Title Icon={Loader2} spin>Sending each profile's changes to its Sheet</Title>
            <p className="text-sm text-muted-foreground">This can take a minute. The app closes when it's done.</p>
            <ul className="divide-y rounded-md border text-sm">
              {(live.data ?? []).filter((p) => p.state !== 'not_configured' && p.state !== 'off').map((p) => {
                const { text, tone, Icon, spin } = describe(p);
                return (
                  <li key={p.name} className="flex items-center gap-3 px-3 py-2">
                    <span className="min-w-0 flex-1 truncate font-medium">{p.name}</span>
                    <span className={cn('flex items-center gap-1.5 text-xs', tone)}><Icon className={cn('size-3.5', spin && 'animate-spin')} />{text}</span>
                  </li>
                );
              })}
            </ul>
          </>
        )}

        {phase.k === 'failed' && (
          <>
            <Title Icon={TriangleAlert} tone="text-destructive">Some changes didn't reach their Sheet</Title>
            <Results profiles={phase.profiles} />
            <p className="text-sm text-muted-foreground">
              Nothing is lost: they stay on this computer and go at the next sync. Keep the app open to let it try again,
              or close it now and they go the next time it starts.
            </p>
            <div className="flex flex-wrap gap-2">
              <Button size="sm" onClick={keepOpen}>Keep it open</Button>
              <Button size="sm" variant="outline" onClick={() => send(true)}><Power className="size-4" /> Close anyway</Button>
            </div>
          </>
        )}

        {phase.k === 'stopping' && (
          <>
            <Title Icon={Loader2} spin>Closing</Title>
            {phase.profiles && <Results profiles={phase.profiles} />}
            <p className="text-sm text-muted-foreground">
              {phase.slow ? 'Still closing: the last sync can take up to two minutes.' : 'Waiting for the app to stop.'}
            </p>
          </>
        )}

        {phase.k === 'closed' && (
          <>
            <Title Icon={CheckCircle2} tone="text-emerald-700 dark:text-emerald-400">Budget Tracker is closed</Title>
            {phase.profiles && <Results profiles={phase.profiles} />}
            <p className="text-sm">
              {phase.profiles === null
                ? "It stopped before saying how the sync went. Anything not sent goes the next time it starts."
                : phase.profiles.some((p) => p.error)
                  ? 'The changes that didn\'t go out are kept and go the next time it starts.'
                  : phase.profiles.length ? 'All changes were sent.' : 'There was nothing to send.'}
              {' '}You can close this tab.
            </p>
            <p className="text-sm text-muted-foreground">
              {installed ? 'To open it again, use the Start menu or the desktop shortcut.' : 'To open it again, start it the way you usually do (run.bat or python -m app).'}
            </p>
          </>
        )}

        {phase.k === 'refused' && (
          <>
            <Title Icon={TriangleAlert} tone="text-destructive">The app didn't close</Title>
            <p className="text-sm">{phase.message}</p>
            <div><Button size="sm" onClick={keepOpen}>Back to the app</Button></div>
          </>
        )}
      </Card>
    </main>
  );
}

function Title({ Icon, spin, tone, children }: { Icon: typeof Loader2; spin?: boolean; tone?: string; children: React.ReactNode }) {
  return (
    <h1 className="flex items-center gap-2 text-base font-semibold">
      <Icon className={cn('size-5 shrink-0', spin && 'animate-spin', tone)} aria-hidden="true" /> {children}
    </h1>
  );
}

function Results({ profiles }: { profiles: Sent }) {
  if (!profiles.length) return null;
  return (
    <ul className="divide-y rounded-md border text-sm">
      {profiles.map((p) => (
        <li key={p.name} className="px-3 py-2">
          <div className="flex items-center gap-3">
            <span className="min-w-0 flex-1 truncate font-medium">{p.name}</span>
            {p.error
              ? <span className="flex items-center gap-1.5 text-xs text-destructive"><TriangleAlert className="size-3.5" /> Not sent</span>
              : <span className="flex items-center gap-1.5 text-xs text-emerald-700 dark:text-emerald-400"><CheckCircle2 className="size-3.5" /> Sent</span>}
          </div>
          {p.error && <p className="mt-0.5 break-words text-xs text-muted-foreground">{p.error}</p>}
        </li>
      ))}
    </ul>
  );
}
