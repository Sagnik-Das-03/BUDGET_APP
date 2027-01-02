import { useState } from 'react';
import { ChevronLeft, ChevronRight } from 'lucide-react';
import type { AskRow } from '@/lib/types';
import { fmtMoney } from '@/lib/format';
import { Button } from '@/components/ui/button';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';

const ROW_PAGE_SIZE_OPTIONS = [10, 25, 50];

// The backend always sends every matching transaction, not a capped preview -
// this is the answer's actual evidence, so pagination here is purely a
// display convenience over the full set, never a truncation of it.
export function FoundRows({ rows }: { rows: AskRow[] }) {
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(10);
  const totalPages = Math.max(1, Math.ceil(rows.length / pageSize));
  const currentPage = Math.min(page, totalPages);
  const paged = rows.slice((currentPage - 1) * pageSize, currentPage * pageSize);

  return (
    <details className="mt-2" onToggle={() => setPage(1)}>
      <summary className="cursor-pointer text-xs text-muted-foreground hover:text-foreground">
        {rows.length} matching transaction{rows.length !== 1 ? 's' : ''} found (evidence)
      </summary>
      <div className="mt-1.5 rounded-md border bg-background p-2">
        <div className="flex flex-col gap-1">
          {paged.map((r, ri) => (
            <div key={ri} className="flex items-center justify-between gap-2 text-xs">
              <span className="text-muted-foreground">{r.date}</span>
              <span className="flex-1 truncate">{r.description}</span>
              <span className="text-muted-foreground">{r.category}</span>
              <span className="tabular-nums">{fmtMoney(r.amount)}</span>
            </div>
          ))}
        </div>
        {rows.length > ROW_PAGE_SIZE_OPTIONS[0] && (
          <div className="mt-2 flex flex-wrap items-center justify-between gap-2 border-t pt-2 text-xs text-muted-foreground">
            <div className="flex items-center gap-1.5">
              <span>
                {(currentPage - 1) * pageSize + 1}–{Math.min(currentPage * pageSize, rows.length)} of {rows.length}
              </span>
              <Select value={String(pageSize)} onValueChange={(v) => { setPageSize(Number(v)); setPage(1); }}>
                <SelectTrigger size="sm" className="h-6 w-[84px] text-xs"><SelectValue /></SelectTrigger>
                <SelectContent>
                  {ROW_PAGE_SIZE_OPTIONS.map((n) => <SelectItem key={n} value={String(n)}>{n} / page</SelectItem>)}
                </SelectContent>
              </Select>
            </div>
            <div className="flex items-center gap-1">
              <Button variant="outline" size="sm" className="h-6 px-1.5" disabled={currentPage <= 1} onClick={() => setPage((p) => Math.max(1, p - 1))}>
                <ChevronLeft className="size-3" />
              </Button>
              <span>Page {currentPage} of {totalPages}</span>
              <Button variant="outline" size="sm" className="h-6 px-1.5" disabled={currentPage >= totalPages} onClick={() => setPage((p) => Math.min(totalPages, p + 1))}>
                <ChevronRight className="size-3" />
              </Button>
            </div>
          </div>
        )}
      </div>
    </details>
  );
}
