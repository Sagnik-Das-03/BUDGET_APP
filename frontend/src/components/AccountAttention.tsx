import { CalendarClock, Inbox, PiggyBank, Smartphone, TriangleAlert } from 'lucide-react';
import type { ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { fmtMoney } from '../lib/format';
import type { AccountAttention as Attention, Currency } from '../lib/types';
import { Card } from '@/components/ui/card';
import { cn } from '@/lib/utils';

const BAD = 'text-destructive';
const WAIT = 'text-amber-700 dark:text-amber-400';

function day(iso: string): string {
  return new Date(`${iso}T00:00:00`).toLocaleDateString(undefined, { day: 'numeric', month: 'short' });
}

/** One line to look at: what it is, in which profile. */
function Line({ icon, tone, profile, children }: { icon: ReactNode; tone?: string; profile?: string; children: ReactNode }) {
  return (
    <li className="flex items-start gap-2 text-sm">
      <span className={cn('mt-0.5 shrink-0', tone ?? 'text-muted-foreground')} aria-hidden>{icon}</span>
      <span className="min-w-0">
        {children}
        {profile && <span className="ml-2 rounded bg-muted px-1.5 py-0.5 text-xs text-muted-foreground">{profile}</span>}
      </span>
    </li>
  );
}

/** What needs a look across the account's profiles: repeating payments due
 *  or late, budgets used up, sync failing, phone entries waiting, and profiles
 *  nothing new has come into lately. Nothing to look at says so in one line. */
export function AccountAttention({ data, currencyOf }: { data: Attention; currencyOf: (profile: string) => Currency | undefined }) {
  const lines: ReactNode[] = [];
  if (data.phone_waiting) {
    lines.push(<Line key="phone" icon={<Smartphone className="size-4" />} tone={WAIT}>
      {data.phone_waiting} {data.phone_waiting === 1 ? 'entry' : 'entries'} from the phone to look at, on the <Link to="/phone" className="underline">Phone page</Link>
    </Line>);
  }
  for (const p of data.profiles) {
    const money = (v: number) => fmtMoney(v, currencyOf(p.name));
    if (p.sync_state === 'error') {
      lines.push(<Line key={`${p.name}-sync`} icon={<TriangleAlert className="size-4" />} tone={BAD} profile={p.name}>
        Sync failed{p.sync_error ? `: ${p.sync_error}` : ''}
      </Line>);
    }
    for (const r of p.repeating) {
      lines.push(<Line key={`${p.name}-r-${r.name}`} icon={<CalendarClock className="size-4" />} tone={r.late ? BAD : WAIT} profile={p.name}>
        {r.name}, {money(r.amount)}, {r.late ? `was due ${day(r.due)}` : `due ${day(r.due)}`}
      </Line>);
    }
    for (const b of p.budgets) {
      lines.push(<Line key={`${p.name}-b-${b.category}`} icon={<PiggyBank className="size-4" />} tone={b.over ? BAD : WAIT} profile={p.name}>
        {b.category}: {money(b.actual)} of {money(b.goal)} {b.over ? 'spent, over budget' : 'spent'}
      </Line>);
    }
    if (p.stale) {
      lines.push(<Line key={`${p.name}-stale`} icon={<Inbox className="size-4" />} profile={p.name}>
        {p.last_transaction ? `Nothing new since ${day(p.last_transaction)}` : 'No transactions yet'}
      </Line>);
    }
  }
  return (
    <Card className="gap-2 px-5 py-4" role="region" aria-label="Needs attention">
      <h2 className="text-sm font-semibold">Needs attention</h2>
      {lines.length
        ? <ul className="flex flex-col gap-2">{lines}</ul>
        : <p className="text-sm text-muted-foreground">Nothing to look at: no payments due in the next {data.soon_days} days, no budget near its limit.</p>}
      <p className="mt-3 border-t pt-2 text-xs text-muted-foreground">
        Last transaction: {data.profiles.map((p) => `${p.name} ${p.last_transaction ? day(p.last_transaction) : '—'}`).join(' · ')}
      </p>
    </Card>
  );
}
