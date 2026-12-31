import { fmtMoney, fmtPct } from '@/lib/format';
import { KIND_BAR, KIND_LABEL, type SplitPart } from '@/lib/budgetSplit';

/** The goals added up: essential and discretionary spending, and money kept,
 *  each as a part of the monthly budget `base` (or of what is planned, without
 *  one). The grey rest of the bar is what isn't planned yet: Unallocated. Over
 *  the budget, the bar is the goals (so it doesn't run off), and the overshoot
 *  says so. */
export function GoalSplit({ parts, base }: { parts: SplitPart[]; base: number | null }) {
  const shown = parts.filter((p) => p.amount > 0);
  const ofBudget = !!base;
  const planned = parts.reduce((t, p) => t + p.share, 0);
  const scale = planned > 1 ? 1 / planned : 1;
  const rest = ofBudget ? 1 - planned : 0;
  return (
    <div className="space-y-1.5 pt-2" aria-label="Goals by kind">
      <div className="flex h-2 w-full max-w-xl gap-0.5 overflow-hidden rounded-full bg-muted" aria-hidden="true">
        {shown.map((p) => <span key={p.kind} className={KIND_BAR[p.kind]} style={{ width: `${p.share * scale * 100}%` }} />)}
      </div>
      <ul className="flex flex-wrap gap-x-4 gap-y-1 text-sm">
        {parts.map((p) => (
          <li key={p.kind} className="flex items-center gap-1.5">
            <span className={`inline-block size-2 rounded-full ${KIND_BAR[p.kind]}`} aria-hidden="true" />
            <span>{KIND_LABEL[p.kind]}</span>
            <span className="font-medium tabular-nums">{fmtPct(p.share)}</span>
            <span className="text-muted-foreground tabular-nums">({fmtMoney(p.amount)})</span>
          </li>
        ))}
        {rest > 0.0005 && (
          <li className="flex items-center gap-1.5">
            <span className="inline-block size-2 rounded-full bg-muted-foreground/40" aria-hidden="true" />
            <span className="text-muted-foreground">Unallocated</span>
            <span className="font-medium tabular-nums">{fmtPct(rest)}</span>
            <span className="text-muted-foreground tabular-nums">({fmtMoney(rest * base!)})</span>
          </li>
        )}
        <li className="text-muted-foreground">{ofBudget ? 'of the monthly budget' : 'of what is planned'}</li>
        {ofBudget && planned > 1.0005 && (
          <li className="w-full font-medium text-destructive">
            Over the monthly budget by {fmtPct(planned - 1)} ({fmtMoney((planned - 1) * base!)}): lower a goal, since more is planned than comes in.
          </li>
        )}
      </ul>
    </div>
  );
}
