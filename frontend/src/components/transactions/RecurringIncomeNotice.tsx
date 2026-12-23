import { ChevronDown, Sparkles } from 'lucide-react';
import { fmtMoney } from '@/lib/format';
import type { RecurringIncomeSuggestion } from '@/lib/types';
import { Button } from '@/components/ui/button';
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from '@/components/ui/collapsible';

/** A fixed-amount income (salary, say) seen 3+ months that hasn't come in this month. */
export function RecurringIncomeNotice({ items, open, onOpenChange, onAdd, onDiscard, discarding }: {
  items: RecurringIncomeSuggestion[];
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onAdd: (s: RecurringIncomeSuggestion) => void;
  onDiscard: (amount: number) => void;
  discarding: boolean;
}) {
  return (
    <Collapsible open={open} onOpenChange={onOpenChange} className="mb-5">
      <CollapsibleTrigger asChild>
        <button
          type="button"
          className="flex w-full items-center gap-2 rounded-lg border border-emerald-200 bg-emerald-50 px-3.5 py-2.5 text-left text-sm text-emerald-900 hover:bg-emerald-100 dark:border-emerald-900/50 dark:bg-emerald-950/40 dark:text-emerald-200 dark:hover:bg-emerald-950/60"
        >
          <Sparkles className="size-4 shrink-0" />
          <span className="font-medium">
            {items.length} recurring income{items.length > 1 ? 's' : ''} not recorded yet this month
          </span>
          <ChevronDown className={`ml-auto size-4 shrink-0 transition-transform ${open ? 'rotate-180' : ''}`} />
        </button>
      </CollapsibleTrigger>
      <CollapsibleContent className="mt-2 flex flex-col gap-2">
        {items.map((s) => (
          <div
            key={`${s.amount}-${s.description}`}
            className="flex flex-wrap items-center gap-2.5 rounded-lg border border-emerald-200 bg-emerald-50 px-3.5 py-2.5 text-sm text-emerald-900 dark:border-emerald-900/50 dark:bg-emerald-950/40 dark:text-emerald-200"
          >
            <span>
              <strong>{fmtMoney(s.amount)}</strong> ({s.description}) — {s.occurrences} months in a row.
            </span>
            <Button size="sm" variant="outline" className="ml-auto" onClick={() => onAdd(s)}>
              Add it
            </Button>
            <Button size="sm" variant="ghost" disabled={discarding} onClick={() => onDiscard(s.amount)}>
              Discard
            </Button>
          </div>
        ))}
      </CollapsibleContent>
    </Collapsible>
  );
}
