import { useState, type ReactNode } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { CircleCheck, CircleHelp, OctagonAlert, TriangleAlert } from 'lucide-react';
import { api } from '../lib/api';
import type { BudgetAlert, Forecast } from '../lib/types';
import { fmtMoney } from '../lib/format';
import { MASK } from '../lib/mask';
import { useCapabilities } from '../lib/useCapabilities';
import { Card } from '@/components/ui/card';

const SHOWN = 4;
const LOOK = {
  over: { Icon: OctagonAlert, cls: 'text-destructive' },
  soon: { Icon: TriangleAlert, cls: 'text-amber-600 dark:text-amber-400' },
  unpaid: { Icon: CircleHelp, cls: 'text-amber-600 dark:text-amber-400' },
  met: { Icon: CircleCheck, cls: 'text-emerald-700 dark:text-emerald-400' },
};

interface Row { id: string; look: keyof typeof LOOK; text: ReactNode; to: string; action: string }

/** What needs a look this month, worst first. Not there when nothing does. */
export function AttentionList({ alerts = [], forecast, revealed }: {
  alerts: BudgetAlert[] | undefined; forecast: Forecast | undefined; revealed: boolean;
}) {
  const { has, readOnly } = useCapabilities();
  const [all, setAll] = useState(false);
  const recurring = useQuery({ queryKey: ['recurring'], queryFn: api.recurring, enabled: has('recurring') });
  const money = (v: number) => (revealed ? fmtMoney(v) : MASK);
  const heading = forecast?.ready ? forecast.over_budget : [];
  const budget = { to: '/settings', action: readOnly ? 'Budgets' : 'Edit budget' };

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
    ...alerts.filter((a) => a.status === 'met').map(alertRow),
  ];
  if (!rows.length) return null;

  return (
    <Card className="mb-4 gap-0 px-5 py-1.5" role="region" aria-label="Needs attention this month">
      <h2 className="pt-2 text-xs text-muted-foreground">Needs attention this month</h2>
      <ul className="divide-y text-sm">
        {(all ? rows : rows.slice(0, SHOWN)).map(({ id, look, text, to, action }) => {
          const { Icon, cls } = LOOK[look];
          return (
            <li key={id} className="flex items-center gap-3 py-2.5">
              <Icon className={`size-4 shrink-0 ${cls}`} aria-hidden />
              <span className="min-w-0 flex-1 [&_b]:font-semibold">{text}</span>
              <Link to={to} className="shrink-0 text-xs font-medium underline underline-offset-2">{action}</Link>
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
