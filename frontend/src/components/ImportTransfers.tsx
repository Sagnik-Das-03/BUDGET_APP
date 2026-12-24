import { useQuery } from '@tanstack/react-query';
import { ArrowLeftRight } from 'lucide-react';
import { api } from '@/lib/api';
import { fmtMoney } from '@/lib/format';
import { useAnswerTransfer } from '@/lib/useAnswerTransfer';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';

const day = (iso: string) => new Date(`${iso}T00:00:00`).toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' });

/** After an import: the rows it added that look like money moved to or from
 *  another of the account's profiles, whatever their dates. */
export function ImportTransfers({ transactionIds }: { transactionIds: string[] }) {
  const found = useQuery({
    queryKey: ['transfer-suggestions', 'import', transactionIds],
    queryFn: () => api.transferSuggestionsAmong(transactionIds),
    enabled: transactionIds.length > 0,
  });
  const answer = useAnswerTransfer();
  const items = found.data?.items ?? [];
  if (!items.length) return null;
  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-sm font-semibold">Transfers in this import?</CardTitle>
        <CardDescription>
          {items.length} imported row{items.length === 1 ? '' : 's'} look{items.length === 1 ? 's' : ''} like money moved
          between your profiles. Marked as a transfer, it counts as moved, not spent and earned.
        </CardDescription>
      </CardHeader>
      <CardContent>
        <ul className="divide-y text-sm">
          {items.map((s) => (
            <li key={s.transaction.transaction_id} className="flex items-center gap-3 py-2.5">
              <ArrowLeftRight className="size-4 shrink-0 text-muted-foreground" aria-hidden />
              <span className="min-w-0 flex-1 [&_b]:font-semibold">
                <b>{s.transaction.description}</b> ({fmtMoney(s.transaction.amount)}, {day(s.transaction.date)}) and{' '}
                <b>{s.other.description}</b> in {s.other_profile} ({day(s.other.date)})
                {s.why.length > 0 && <span className="text-muted-foreground"> ({s.why.join(', ')})</span>}
              </span>
              <span className="flex shrink-0 gap-3 text-xs font-medium">
                <button type="button" disabled={answer.isPending} onClick={() => answer.mutate({ s, yes: true })}
                  className="underline underline-offset-2">Yes, a transfer</button>
                <button type="button" disabled={answer.isPending} onClick={() => answer.mutate({ s, yes: false })}
                  className="underline underline-offset-2">No</button>
              </span>
            </li>
          ))}
        </ul>
      </CardContent>
    </Card>
  );
}
