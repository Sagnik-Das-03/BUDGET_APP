import { CheckCircle2, Clock, Loader2, MinusCircle, PauseCircle, TriangleAlert } from 'lucide-react';
import { fmtWhen } from './format';
import type { ProfileSync } from './types';

const GOOD = 'text-emerald-700 dark:text-emerald-400';
const WAIT = 'text-amber-700 dark:text-amber-400';

/** How one profile's sync stands, in words, a colour and an icon (All profiles, closing). */
export function describe(p: ProfileSync): { text: string; tone: string; Icon: typeof Clock; spin?: boolean } {
  const changes = `${p.waiting} change${p.waiting === 1 ? '' : 's'} to send`;
  if (p.state === 'not_configured') return { text: 'No Google Sheet', tone: 'text-muted-foreground', Icon: MinusCircle };
  if (p.state === 'syncing') return { text: 'Syncing…', tone: 'text-muted-foreground', Icon: Loader2, spin: true };
  if (p.state === 'off') return { text: 'Sync off', tone: 'text-muted-foreground', Icon: PauseCircle };
  if (p.state === 'queued') return { text: 'Next in line', tone: 'text-muted-foreground', Icon: Clock };
  if (p.state === 'reports_left') return { text: 'Synced · report tabs next', tone: GOOD, Icon: CheckCircle2 };
  if (p.state === 'error') return { text: `Failed, will retry${p.waiting ? ` · ${changes}` : ''}`, tone: 'text-destructive', Icon: TriangleAlert };
  if (p.waiting) return { text: changes, tone: WAIT, Icon: Clock };
  if (p.synced_at) return { text: `Synced at ${fmtWhen(p.synced_at)}`, tone: GOOD, Icon: CheckCircle2 };
  return { text: 'Nothing to send', tone: 'text-muted-foreground', Icon: CheckCircle2 };
}
