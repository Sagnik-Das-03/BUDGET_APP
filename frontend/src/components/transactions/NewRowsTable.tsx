import { X } from 'lucide-react';
import { ANY, type NewRow } from '@/lib/transactionRows';
import type { Category } from '@/lib/types';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';

/** The rows being typed in under Add, before they are saved. */
export function NewRowsTable({ rows, categories, defaultAccountName, onChange, onDescriptionChange, onAcceptSuggestion, onRemove }: {
  rows: NewRow[];
  categories: Category[];
  /** Shown in a blank Account field: that's where the row goes. */
  defaultAccountName: string | undefined;
  onChange: (id: number, patch: Partial<NewRow>) => void;
  onDescriptionChange: (id: number, value: string) => void;
  onAcceptSuggestion: (id: number, suggestion: string) => void;
  onRemove: (id: number) => void;
}) {
  return (
    <div className="max-h-[420px] overflow-y-auto">
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead className="pl-6">Date</TableHead>
            <TableHead>Description</TableHead>
            <TableHead>Amount</TableHead>
            <TableHead>Type</TableHead>
            <TableHead>Category</TableHead>
            <TableHead>Bank account</TableHead>
            <TableHead className="pr-6"><span className="sr-only">Actions</span></TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {rows.map((row) => (
            <TableRow key={row.id}>
              <TableCell className="pl-6">
                <Input type="date" aria-label="Date" value={row.date} onChange={(e) => onChange(row.id, { date: e.target.value })} className="w-40" />
              </TableCell>
              <TableCell>
                <Input type="text" placeholder="Description" value={row.description}
                  onChange={(e) => onDescriptionChange(row.id, e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === 'Tab' && row.suggestion) {
                      e.preventDefault();
                      onAcceptSuggestion(row.id, row.suggestion);
                    }
                  }}
                  className="min-w-[160px]" />
                {row.suggestion && (
                  <button
                    type="button"
                    className="mt-1 block text-xs text-muted-foreground hover:text-foreground"
                    onClick={() => onAcceptSuggestion(row.id, row.suggestion!)}
                  >
                    → {row.suggestion} <span className="opacity-60">(Tab)</span>
                    {row.suggestionDurationSec !== undefined && (
                      <span className="opacity-60"> · {row.suggestionDurationSec.toFixed(1)}s</span>
                    )}
                  </button>
                )}
              </TableCell>
              <TableCell>
                <Input type="number" placeholder="Amount" step="0.01" value={row.amount}
                  onChange={(e) => onChange(row.id, { amount: e.target.value, amountTouched: true })} className="w-28" />
              </TableCell>
              <TableCell>
                <Select value={row.transaction_type} onValueChange={(v) => onChange(row.id, { transaction_type: v })}>
                  <SelectTrigger size="sm" className="w-[110px]" aria-label="Type"><SelectValue /></SelectTrigger>
                  <SelectContent>
                    <SelectItem value="Expense">Expense</SelectItem>
                    <SelectItem value="Income">Income</SelectItem>
                  </SelectContent>
                </Select>
              </TableCell>
              <TableCell>
                <Select value={row.category || ANY} onValueChange={(v) => onChange(row.id, { category: v === ANY ? '' : v, categoryTouched: true })}>
                  <SelectTrigger size="sm" className="w-[150px]" aria-label="Category"><SelectValue placeholder="Category…" /></SelectTrigger>
                  <SelectContent>
                    <SelectItem value={ANY}>{row.categoryThinking ? 'AI is choosing…' : 'Category…'}</SelectItem>
                    {categories.filter((c) => !c.is_transfer).map((c) => <SelectItem key={c.id} value={c.name}>{c.name}</SelectItem>)}
                  </SelectContent>
                </Select>
              </TableCell>
              <TableCell>
                <Input type="text" aria-label="Bank account" placeholder={defaultAccountName ?? 'Bank account'} value={row.account}
                  onChange={(e) => onChange(row.id, { account: e.target.value })} className="w-28" />
              </TableCell>
              <TableCell className="pr-6">
                <Button variant="ghost" size="sm" disabled={rows.length === 1} onClick={() => onRemove(row.id)} aria-label="Remove this row">
                  <X className="size-4" />
                </Button>
              </TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  );
}
