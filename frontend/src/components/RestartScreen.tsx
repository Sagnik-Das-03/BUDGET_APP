import { useEffect, useRef, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { api } from '../lib/api';
import { stopClosing } from '../lib/closing';
import { Bar, Heading, Logo } from './ClosingScreen';
import { Button } from '@/components/ui/button';
import { Card } from '@/components/ui/card';

type Phase = 'asking' | 'closing' | 'starting' | 'ready' | 'stuck' | { refused: string };

const STOP_WITHIN_MS = 200_000;   // the launcher's close waits up to 150 s for the last sync
const START_WITHIN_MS = 120_000;

/** Whether the app answers: an error, or the dev server's 502 once it's gone, is "no". */
async function answers(): Promise<boolean> {
  try {
    const res = await fetch('/api/capabilities', { cache: 'no-store' });
    return res.status < 500;
  } catch {
    return false;
  }
}

/** A restart for a setting read only at the start (Wi-Fi sharing): the
 *  launcher closes the app the usual way (every profile synced first) and
 *  starts it again; this waits for both, then opens the page again. */
export function RestartScreen() {
  const queryClient = useQueryClient();
  const [phase, setPhase] = useState<Phase>('asking');
  const asked = useRef(false);

  useEffect(() => {
    if (asked.current) return;  // once, also in React's development double run
    asked.current = true;
    queryClient.cancelQueries();
    api.restartApp().then(() => setPhase('closing'), (e) => setPhase({ refused: (e as Error).message }));
  }, [queryClient]);

  useEffect(() => {
    if (phase !== 'closing' && phase !== 'starting') return;
    const started = Date.now();
    const timer = window.setInterval(async () => {
      const up = await answers();
      if (phase === 'closing' && !up) setPhase('starting');
      else if (phase === 'starting' && up) {
        setPhase('ready');
        window.setTimeout(() => window.location.reload(), 700);
      } else if (Date.now() - started > (phase === 'closing' ? STOP_WITHIN_MS : START_WITHIN_MS)) setPhase('stuck');
    }, 1000);
    return () => window.clearInterval(timer);
  }, [phase]);

  const working = phase === 'asking' || phase === 'closing' || phase === 'starting';
  const back = () => {
    stopClosing();
    queryClient.invalidateQueries();
  };

  return (
    <main
      id="main"
      className="flex min-h-screen items-center justify-center bg-background p-4"
      style={{ backgroundImage: 'radial-gradient(60rem 40rem at 50% 30%, color-mix(in oklab, #10b981 10%, transparent), transparent)' }}
    >
      <Card className="bt-rise w-full max-w-md gap-4 px-8 pb-7 pt-9 text-center shadow-lg" role="status" aria-live="polite">
        <Logo working={working} mark={phase === 'ready' ? 'done' : typeof phase === 'object' || phase === 'stuck' ? 'warn' : null} />
        {(phase === 'asking' || phase === 'closing') && (
          <Heading text="Each profile is synced with its Sheet first, then it starts again by itself.">Restarting Budget Tracker</Heading>
        )}
        {phase === 'starting' && <Heading text="Closed. Starting it again…">Restarting Budget Tracker</Heading>}
        {phase === 'ready' && <Heading text="Opening the app…">Ready</Heading>}
        {working && <Bar />}
        {phase === 'stuck' && (
          <Heading text="It's taking much longer than usual. If the app doesn't come back, open it from the Start menu or the desktop shortcut.">
            Still restarting
          </Heading>
        )}
        {typeof phase === 'object' && (
          <>
            <Heading text={phase.refused}>It didn't restart</Heading>
            <div><Button size="sm" onClick={back}>Back to the app</Button></div>
          </>
        )}
      </Card>
    </main>
  );
}
