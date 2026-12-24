import { useState, type ReactNode } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { ArrowLeftRight, CircleCheck, CircleHelp, OctagonAlert, TrendingUp, TriangleAlert } from 'lucide-react';
import { api } from '../lib/api';
import type { BudgetAlert, Forecast, TransferSuggestion, UnusualSpend } from '../lib/types';
import { fmtMoney } from '../lib/format';
import { MASK } from '../lib/mask';
import { useCapabilities } from '../lib/useCapabilities';
import { useUndo } from '../lib/undo';
import { Card } from '@/components/ui/card';

const SHOWN = 4;
const LOOK = {
  over: { Icon: OctagonAlert, cls: 'text-destructive' },
  soon: { Icon: TriangleAlert, cls: 'text-amber-600 dark:text-amber-400' },
  unpaid: { Icon: CircleHelp, cls: 'text-amber-600 dark:text-amber-400' },
  met: { Icon: CircleCheck, cls: 'text-emerald-700 dark:text-emerald-400' },
  transfer: { Icon: ArrowLeftRight, cls: 'text-muted-foreground' },
  unusual: { Icon: TrendingUp, cls: 'text-amber-600 dark:text-amber-400' },
};

/** A row links somewhere, or (a transfer suggestion) asks yes or no. An unusual
 *  amount can also be waved off with Fine. */
interface Row { id: string; look: keyof typeof LOOK; text: ReactNode; to: string; action: string; ask?: TransferSuggestion; fine?: UnusualSpend }

/** What needs a look this month, worst first. Not there when nothing does. */
export function AttentionList({ alerts = [], forecast, revealed }: {
  alerts: BudgetAlert[] | undefined; forecast: Forecast | undefined; revealed: boolean;
}) {
  const { has, readOnly } = useCapabilities();
  const [all, setAll] = useState(false);
  const recurring = useQuery({ queryKey: ['recurring'], queryFn: api.recurring, enabled: has('recurring') });
  // Only suggested, never marked by itself: the person answers each one.
  const canPair = has('transfers') && !readOnly;
  const suggested = useQuery({ queryKey: ['transfer-suggestions'], queryFn: api.transferSuggestions, enabled: canPair });
  const qc = useQueryClient();
  const offerUndo = useUndo();
  const answer = useMutation({
    mutationFn: ({ s, yes }: { s: TransferSuggestion; yes: boolean }) => {
      const body = { transaction_id: s.transaction.transaction_id, other_profile: s.other_profile, other_transaction_id: s.other.transaction_id };
      return yes ? api.markTransfer(body) : api.dismissTransfer(body);
    },
    onSettled: () => qc.invalidateQueries(),  // every total changes
    onSuccess: (_r, { s, yes }) => {
      if (yes) offerUndo(`Marked "${s.transaction.description}" as transfer with ${s.other_profile}`,
        () => api.unmarkTransfer(s.transaction.transaction_id).then(() => qc.invalidateQueries()));
    },
  });
  const unusual = useQuery({ queryKey: ['unusual'], queryFn: api.unusual });
  const fine = useMutation({
    mutationFn: (u: UnusualSpend) => api.dismissUnusual(u.transaction_id),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['unusual'] }),
  });
  const money = (v: number) => (revealed ? fmtMoney(v) : MASK);
  const day = (iso: string) => new Date(`${iso}T00:00:00`).toLocaleDateString(undefined, { day: 'numeric', month: 'long' });
  const heading = forecast?.ready ? forecast.over_budget : [];
  const budget = { to: '/settings?tab=budgets', action: readOnly ? 'Budgets' : 'Edit budget' };

  const alertRow = (a: BudgetAlert): Row => ({
    id: `budget-${a.category}`, look: a.status === 'met' ? 'met' : a.status === 'critical' ? 'over' : 'soon', ...budget,
    text: a.status === 'met' ? <><b>{a.category}</b> reached its {money(a.goal)} target</>
      : a.actual > a.goal ? <><b>{a.category}</b> is {money(a.actual - a.goal)} over its {money(a.goal)} budget</>
      : a.status === 'critical' ? <><b>{a.category}</b> has used all of its {money(a.goal)} budget</>
      : <><b>{a.category}</b> has {money(a.goal - a.actual)} left of its {money(a.goal)} budget</>,
  });
  const rows: Row[] = [
    ...alerts.filter((a) => a.status === 'critical').map(alertRow),
    ...heading.map((b): Row => ({
      id: `budget-${b.category}`, look: 'soon', ...budget,
      text: <><b>{b.category}</b> is heading for {money(b.heading)} of its {money(b.goal)} budget, with {money(b.goal - b.actual)} left</>,
    })),
    // Once is enough: the forecast says more about the same budget.
    ...alerts.filter((a) => a.status === 'warning' && !heading.some((b) => b.category === a.category)).map(alertRow),
    ...(recurring.data?.items ?? []).filter((r) => r.kind === 'bill' && r.status === 'missing').map((r): Row => ({
      id: `unpaid-${r.key}`, look: 'unpaid', to: '/recurring', action: 'Recurring',
      text: <><b>{r.name}</b> hasn't been paid when it usually is, last on {new Date(`${r.last_date}T00:00:00`).toLocaleDateString(undefined, { day: 'numeric', month: 'long' })}</>,
    })),
    ...(unusual.data?.items ?? []).map((u): Row => ({
      id: `unusual-${u.transaction_id}`, look: 'unusual', to: `/transactions?from=${u.date}&to=${u.date}`, action: 'See it',
      fine: readOnly ? undefined : u,
      text: u.compared_with === 'merchant'
        ? <><b>{u.description}</b> cost {money(u.amount)} on {day(u.date)}, about {u.multiple}× its usual {money(u.usual)}</>
        : <><b>{u.description}</b> cost {money(u.amount)} on {day(u.date)}, about {u.multiple}× a usual {u.category} spend of {money(u.usual)}</>,
    })),
    ...(canPair ? suggested.data?.items ?? [] : []).map((s): Row => ({
      id: `transfer-${s.transaction.transaction_id}`, look: 'transfer', to: '/transactions', action: '', ask: s,
      text: <><b>{s.transaction.description}</b> ({money(s.transaction.amount)}) and <b>{s.other.description}</b> in {s.other_profile} look like one transfer{s.why.length > 0 && <span className="text-muted-foreground"> ({s.why.join(', ')})</span>}. Count it as moved, not spent and earned?</>,
    })),
    ...alerts.filter((a) => a.status === 'met').map(alertRow),
  ];
  if (!rows.length) return null;

  return (
    <Card className="mb-4 gap-0 px-5 py-1.5" role="region" aria-label="Needs attention this month">
      <h2 className="pt-2 text-xs text-muted-foreground">Needs attention this month</h2>
      <ul className="divide-y text-sm">
        {(all ? rows : rows.slice(0, SHOWN)).map(({ id, look, text, to, action, ask, fine: unusualRow }) => {
          const { Icon, cls } = LOOK[look];
          return (
            <li key={id} className="flex items-center gap-3 py-2.5">
              <Icon className={`size-4 shrink-0 ${cls}`} aria-hidden />
              <span className="min-w-0 flex-1 [&_b]:font-semibold">{text}</span>
              {ask ? (
                <span className="flex shrink-0 gap-3 text-xs font-medium">
                  <button type="button" disabled={answer.isPending} onClick={() => answer.mutate({ s: ask, yes: true })}
                    className="underline underline-offset-2">Yes, a transfer</button>
                  <button type="button" disabled={answer.isPending} onClick={() => answer.mutate({ s: ask, yes: false })}
                    className="underline underline-offset-2">No</button>
                </span>
              ) : (
                <span className="flex shrink-0 gap-3 text-xs font-medium">
                  <Link to={to} className="underline underline-offset-2">{action}</Link>
                  {unusualRow && (
                    <button type="button" disabled={fine.isPending} onClick={() => fine.mutate(unusualRow)}
                      title="It was expected: don't show it again" className="underline underline-offset-2">Fine</button>
                  )}
                </span>
              )}
            </li>
          );
        })}
      </ul>
      {rows.length > SHOWN && (
        <button type="button" onClick={() => setAll(!all)} className="border-t py-2.5 text-left text-xs font-medium underline underline-offset-2">
          {all ? 'Show fewer' : `Show ${rows.length - SHOWN} more`}
        </button>
      )}
    </Card>
  );
}
