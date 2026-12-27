import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Plus } from 'lucide-react';
import { api } from '@/lib/api';
import { fmtMoneyExact } from '@/lib/format';
import type { Category } from '@/lib/types';
import type { NewRows } from '@/lib/useNewRows';
import { AI_OFF_NOTE } from '@/lib/useCapabilities';
import { Button } from '@/components/ui/button';
import { Card } from '@/components/ui/card';
import { ModelBadge } from '@/components/ModelBadge';
import { NewRowsTable } from './NewRowsTable';
import { QuickAdd } from './QuickAdd';

/** Adding transactions: in a sentence, from favourites, or row by row. */
export function AddTransactionsCard({ rows, categories, defaultAccountName, ai, onClose }: {
  rows: NewRows;
  categories: Category[];
  defaultAccountName?: string;
  ai: string;
  onClose: () => void;
}) {
  const queryClient = useQueryClient();
  const frequent = useQuery({ queryKey: ['frequent'], queryFn: api.frequent });
  const save = useMutation({
    mutationFn: () => api.bulkCreateTransactions(rows.valid.map((r) => ({
      date: r.date, description: r.description, amount: parseFloat(r.amount),
      transaction_type: r.transaction_type, category: r.category, account: r.account || null,
    }))),
    onSuccess: () => {
      close();
      queryClient.invalidateQueries({ queryKey: ['transactions'] });
      queryClient.invalidateQueries({ queryKey: ['recurringIncome'] });
    },
  });
  function close() {
    rows.reset();
    onClose();
  }
  const count = rows.valid.length;

  return (
    <Card className="mb-4 gap-0 py-0">
      {import.meta.env.MODE === 'demo' && (
        // The website's demo keeps what is added in the page only (src/demo/install.ts).
        <p className="border-b bg-amber-50 px-6 py-2.5 text-sm text-amber-900 dark:bg-amber-950/40 dark:text-amber-200">
          This is a demo: what you add or change is kept only until you reload or close the page.
        </p>
      )}
      {ai === 'off' && (
        <p className="border-b px-6 py-2.5 text-xs text-muted-foreground">Typing it in a sentence (Quick add): {AI_OFF_NOTE}</p>
      )}
      {ai === 'ready' && <QuickAdd rows={rows} />}
      {(frequent.data ?? []).length > 0 && (
        <div className="flex flex-wrap items-center gap-1.5 border-b px-6 py-2.5" role="group" aria-label="Favourites">
          <span className="mr-1 text-xs text-muted-foreground">Often:</span>
          {frequent.data!.map((f) => (
            <button
              key={`${f.description}|${f.transaction_type}|${f.category}|${f.account}`} type="button" onClick={() => rows.addFavourite(f)}
              title={`${f.category}, ${f.account}: entered ${f.times} times lately. Fills a row dated today.`}
              className="rounded-full border px-2.5 py-0.5 text-xs hover:bg-accent"
            >
              {f.description} <span className="text-muted-foreground tabular-nums">{fmtMoneyExact(f.amount)}</span>
            </button>
          ))}
        </div>
      )}
      <NewRowsTable
        rows={rows.rows} categories={categories} defaultAccountName={defaultAccountName}
        onChange={rows.update} onDescriptionChange={rows.describe}
        onAcceptSuggestion={rows.acceptSuggestion} onRemove={rows.remove}
      />
      <div className="flex flex-wrap items-center gap-2 border-t px-6 py-3">
        <Button variant="outline" size="sm" onClick={rows.add}>
          <Plus className="size-4" /> Add row
        </Button>
        <Button size="sm" disabled={count === 0 || save.isPending} onClick={() => save.mutate()}>
          {save.isPending ? 'Saving…' : `Save ${count} Transaction${count === 1 ? '' : 's'}`}
        </Button>
        <Button size="sm" variant="outline" onClick={close}>Cancel</Button>
        <span className="ml-auto flex items-center gap-1.5 text-xs text-muted-foreground">
          Autocomplete <ModelBadge task="autocomplete" />
        </span>
        {save.isError && <span className="text-sm text-destructive">{(save.error as Error).message}</span>}
      </div>
    </Card>
  );
}
