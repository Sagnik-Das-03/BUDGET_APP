import { useMutation } from '@tanstack/react-query';
import { useRef, useState } from 'react';
import { Sparkles } from 'lucide-react';
import { api } from '@/lib/api';
import { emptyRow, type NewRow } from '@/lib/transactionRows';
import type { NewRows } from '@/lib/useNewRows';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { ModelBadge } from '@/components/ModelBadge';

/** A sentence ("Zomato 250 today") turned into a row below, by the local AI. */
export function QuickAdd({ rows }: { rows: NewRows }) {
  const [text, setText] = useState('');
  const startedAt = useRef(0);
  const [took, setTook] = useState<number | null>(null);
  const quickAdd = useMutation({
    mutationFn: (sentence: string) => api.quickAdd(sentence),
    onSuccess: (parsed) => {
      setTook((Date.now() - startedAt.current) / 1000);
      setText('');
      const filled: NewRow = {
        ...emptyRow(), date: parsed.date, description: parsed.description, amount: String(parsed.amount),
        transaction_type: parsed.transaction_type, category: parsed.category, account: parsed.account,
        categoryTouched: !!parsed.category, categoryThinking: !parsed.category,
      };
      if (!parsed.category) {
        api.quickAddCategory(parsed.description).catch(() => ({ category: '' }))
          .then(({ category: found }) => rows.categoryFound(filled.id, found));
      }
      rows.put(filled);
    },
  });

  function run() {
    const sentence = text.trim();
    if (!sentence || quickAdd.isPending) return;
    startedAt.current = Date.now();
    setTook(null);
    quickAdd.mutate(sentence);
  }

  const thinking = rows.rows.some((r) => r.categoryThinking);
  return (
    <div className="flex flex-wrap items-center gap-2 border-b px-6 py-3">
      <div className="relative min-w-0 flex-1 basis-64">
        <Sparkles className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-primary" aria-hidden />
        <Input
          autoFocus aria-label="Quick add" placeholder="Type it in a sentence: Zomato 250 today" value={text}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => { if (e.key === 'Enter') run(); }}
          className="pl-9"
        />
      </div>
      <Button variant="outline" disabled={quickAdd.isPending || !text.trim()} onClick={run}>
        {quickAdd.isPending ? 'Filling in…' : 'Fill in'}
      </Button>
      {thinking && <ModelBadge task="query_parse" />}
      {quickAdd.isError && <span className="w-full text-sm text-destructive">{(quickAdd.error as Error).message}</span>}
      {!quickAdd.isPending && took !== null && (
        <span className="w-full text-xs text-muted-foreground">{thinking
          ? 'Filled in below. These words are new, so AI is choosing the category. Pick one yourself if you like.'
          : 'Filled in below. Check it, then save.'}</span>
      )}
    </div>
  );
}
