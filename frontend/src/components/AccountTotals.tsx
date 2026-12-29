import { fmtMoney, fmtPct } from '../lib/format';
import type { ProfileOverview } from '../lib/types';
import { Card } from '@/components/ui/card';

/** The whole account for the period: every profile added up. Money moved
 *  between its own profiles cancels out, so it is left out. Only when every
 *  profile keeps the same currency: there is no conversion. */
export function AccountTotals({ profiles }: { profiles: ProfileOverview[] }) {
  if (profiles.length < 2) return null;
  const currency = profiles[0].currency;
  if (profiles.some((p) => p.currency.code !== currency.code)) {
    return <p className="text-sm text-muted-foreground">The profiles keep different currencies, so they aren't added up.</p>;
  }
  const sum = (pick: (p: ProfileOverview) => number) => profiles.reduce((t, p) => t + pick(p), 0);
  const income = sum((p) => p.income), spent = sum((p) => p.expenses);
  const kept = income - spent;
  const before = profiles.every((p) => p.before) ? sum((p) => p.before!.income - p.before!.expenses) : null;
  const worth = profiles.filter((p) => p.net_worth);
  const items: { label: string; value: string; note?: string }[] = [
    { label: 'Income', value: fmtMoney(income, currency) },
    { label: 'Spent', value: fmtMoney(spent, currency) },
    {
      label: 'Kept', value: fmtMoney(kept, currency),
      note: before === null || kept === before ? undefined
        : `${fmtMoney(Math.abs(kept - before), currency)} ${kept > before ? 'more' : 'less'} than before`,
    },
    { label: 'Share kept', value: income > 0 ? fmtPct(kept / income) : '—' },
  ];
  if (worth.length) {
    items.push({
      label: 'Net worth', value: fmtMoney(worth.reduce((t, p) => t + p.net_worth!.total, 0), currency),
      note: worth.length < profiles.length ? `${worth.length} of ${profiles.length} profiles track a bank balance` : undefined,
    });
  }
  return (
    <Card className="gap-0 px-5 py-4" role="region" aria-label="The whole account">
      <dl className="grid grid-cols-[repeat(auto-fit,minmax(130px,1fr))] gap-4">
        {items.map((i) => (
          <div key={i.label}>
            <dt className="text-xs text-muted-foreground">{i.label}</dt>
            <dd className="text-lg font-semibold tabular-nums">{i.value}</dd>
            {i.note && <dd className="text-xs text-muted-foreground">{i.note}</dd>}
          </div>
        ))}
      </dl>
    </Card>
  );
}
