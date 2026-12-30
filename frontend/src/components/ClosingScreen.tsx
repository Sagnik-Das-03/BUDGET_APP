import { useCallback, useEffect, useRef, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Check, CheckCircle2, Power, TriangleAlert } from 'lucide-react';
import { api, ApiError } from '../lib/api';
import { stopClosing } from '../lib/closing';
import type { CloseResult } from '../lib/types';
import { describe } from '../lib/accountSync';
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

  const working = phase.k === 'sending' || phase.k === 'stopping';
  const syncing = (live.data ?? []).filter((p) => p.state !== 'not_configured' && p.state !== 'off');
  const mark = phase.k === 'closed' ? 'done' : phase.k === 'failed' || phase.k === 'refused' ? 'warn' : null;

  return (
    <main
      id="main"
      className="flex min-h-screen items-center justify-center bg-background p-4"
      style={{ backgroundImage: 'radial-gradient(60rem 40rem at 50% 30%, color-mix(in oklab, #10b981 10%, transparent), transparent)' }}
    >
      <Card className="bt-rise w-full max-w-md gap-4 px-8 pb-7 pt-9 text-center shadow-lg" role="status" aria-live="polite">
        <Logo working={working} mark={mark} />

        {phase.k === 'sending' && (
          <>
            <Heading text="New rows in the Sheet come in, your changes go out. This can take a minute; the app closes when it's done.">
              Syncing each profile with its Sheet
            </Heading>
            <Bar />
            {syncing.length > 0 && <ul className="divide-y rounded-md border text-left text-sm">
              {syncing.map((p, i) => {
                const { text, tone, Icon, spin } = describe(p);
                return (
                  <li key={p.name} className="bt-in flex items-center gap-3 px-3 py-2" style={{ animationDelay: `${i * 70}ms` }}>
                    <span className="min-w-0 flex-1 truncate font-medium">{p.name}</span>
                    <span className={cn('flex items-center gap-1.5 text-xs', tone)}><Icon className={cn('size-3.5', spin && 'animate-spin')} />{text}</span>
                  </li>
                );
              })}
            </ul>}
          </>
        )}

        {phase.k === 'failed' && (
          <>
            <Heading text="Nothing is lost: they stay on this computer and go at the next sync. Keep the app open to let it try again, or close it now and they go the next time it starts.">
              Some changes didn't reach their Sheet
            </Heading>
            <Results profiles={phase.profiles} />
            <div className="flex flex-wrap justify-center gap-2">
              <Button size="sm" onClick={keepOpen}>Keep it open</Button>
              <Button size="sm" variant="outline" onClick={() => send(true)}><Power className="size-4" /> Close anyway</Button>
            </div>
          </>
        )}

        {phase.k === 'stopping' && (
          <>
            <Heading text={phase.slow ? 'Still closing: the last sync can take up to two minutes.' : 'Waiting for the app to stop.'}>Closing</Heading>
            <Bar />
            {phase.profiles && <Results profiles={phase.profiles} />}
          </>
        )}

        {phase.k === 'closed' && (
          <>
            <Heading text={`${phase.profiles === null
              ? 'It stopped before saying how the sync went. Anything not sent goes the next time it starts.'
              : phase.profiles.some((p) => p.error)
                ? "The changes that didn't go out are kept and go the next time it starts."
                : phase.profiles.length ? 'Every profile is in step with its Sheet.' : 'There was nothing to sync.'} You can close this tab.`}>
              Budget Tracker is closed
            </Heading>
            {phase.profiles && <Results profiles={phase.profiles} />}
            <p className="text-xs text-muted-foreground">
              {installed ? 'To open it again, use the Start menu or the desktop shortcut.' : 'To open it again, start it the way you usually do (run.bat or python -m app).'}
            </p>
          </>
        )}

        {phase.k === 'refused' && (
          <>
            <Heading text={phase.message}>The app didn't close</Heading>
            <div><Button size="sm" onClick={keepOpen}>Back to the app</Button></div>
          </>
        )}
      </Card>
    </main>
  );
}

/** The app's logo: breathing with rings going out while it works, then a
 *  check (closed) or a warning. Always the same element, so the picture,
 *  loaded while the app still answered, stays once it has stopped. */
export function Logo({ working, mark }: { working: boolean; mark: 'done' | 'warn' | null }) {
  return (
    <div className="relative mx-auto size-[76px]" aria-hidden="true">
      {working && <>
        <span className="bt-ring absolute inset-0 rounded-[22px] border-2 border-emerald-500 opacity-0" />
        <span className="bt-ring bt-ring-late absolute inset-0 rounded-[22px] border-2 border-emerald-500 opacity-0" />
      </>}
      <img
        src={`${import.meta.env.BASE_URL}favicon.svg?v=2`} alt=""
        className={cn('relative size-[76px] drop-shadow-[0_6px_14px_rgb(6_78_59/0.35)]', working && 'bt-breathe')}
      />
      {mark && (
        <span className={cn('bt-pop absolute -bottom-1.5 -right-1.5 grid size-7 place-items-center rounded-full text-white ring-[3px] ring-card',
          mark === 'done' ? 'bg-emerald-500' : 'bg-amber-500')}>
          {mark === 'done' ? <Check className="size-4" strokeWidth={3} /> : <TriangleAlert className="size-3.5" strokeWidth={2.5} />}
        </span>
      )}
    </div>
  );
}

export function Heading({ text, children }: { text: string; children: React.ReactNode }) {
  return (
    <div>
      <h1 className="text-lg font-semibold tracking-tight">{children}</h1>
      <p className="mt-1 text-sm text-muted-foreground">{text}</p>
    </div>
  );
}

/** Something is going on, with no fake percentage. */
export function Bar() {
  return (
    <div className="mx-auto h-1 w-3/4 overflow-hidden rounded-full bg-emerald-500/15" aria-hidden="true">
      <i className="bt-shimmer block h-full w-2/5 rounded-full bg-gradient-to-r from-transparent via-emerald-500 to-transparent" />
    </div>
  );
}

function Results({ profiles }: { profiles: Sent }) {
  if (!profiles.length) return null;
  return (
    <ul className="divide-y rounded-md border text-left text-sm">
      {profiles.map((p, i) => (
        <li key={p.name} className="bt-in px-3 py-2" style={{ animationDelay: `${i * 70}ms` }}>
          <div className="flex items-center gap-3">
            <span className="min-w-0 flex-1 truncate font-medium">{p.name}</span>
            {p.error
              ? <span className="flex items-center gap-1.5 text-xs text-destructive"><TriangleAlert className="size-3.5" /> Not sent</span>
              : <span className="flex items-center gap-1.5 text-xs text-emerald-700 dark:text-emerald-400"><CheckCircle2 className="size-3.5" /> Synced</span>}
          </div>
          {p.error && <p className="mt-0.5 break-words text-xs text-muted-foreground">{p.error}</p>}
          {p.conflicts > 0 && (
            <p className="mt-0.5 text-xs text-amber-700 dark:text-amber-400">
              {p.conflicts} conflict{p.conflicts === 1 ? '' : 's'} kept: changed both here and in the Sheet. Choose on the Conflicts page next time.
            </p>
          )}
        </li>
      ))}
    </ul>
  );
}
