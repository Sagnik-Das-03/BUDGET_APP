import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useRef, useState } from 'react';
import { ChevronLeft, ChevronRight, Square, Trash2, Undo2, Upload } from 'lucide-react';
import { Link } from 'react-router-dom';
import { api } from '../lib/api';
import { useKept } from '../lib/kept';
import { fmtMoney } from '../lib/format';
import { useCapabilities } from '../lib/useCapabilities';
import { useConfirmDialog } from '../lib/useConfirmDialog';
import type { ImportDraft, ImportDraftRow } from '../lib/types';
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from '@/components/ui/card';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import { Checkbox } from '@/components/ui/checkbox';
import { Progress } from '@/components/ui/progress';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';
import { cn } from '@/lib/utils';
import { ShortDescription } from '../components/ShortDescription';
import { ImportTransfers } from '../components/ImportTransfers';

// The import being reviewed is kept in the profile (backend/app/imports/drafts.py):
// saved as soon as the file is read, so leaving the page or a reload loses
// nothing, and added a page at a time. Its rows show while the AI is still
// picking categories; the ones it hasn't reached say so.
const PAGE = 50;

type RowChange = { row_key: string; selected?: boolean; category?: string };

export function Import() {
  const { has } = useCapabilities();
  const queryClient = useQueryClient();
  const fileInputRef = useRef<HTMLInputElement>(null);
  const { confirm, dialog } = useConfirmDialog();
  // Kept, not useState: hiding or showing amounts rebuilds the page mid-import.
  const [progress, setProgress] = useKept<{ processed: number; total: number } | null>('import.progress', null);
  const [reading, setReading] = useKept('import.reading', false);
  const [page, setPage] = useKept('import.page', 0);
  const [result, setResult] = useKept<{ created_count: number; transaction_ids: string[] } | null>('import.result', null);
  const [problem, setProblem] = useKept('import.problem', '');

  const categories = useQuery({ queryKey: ['categories'], queryFn: api.listCategories });
  const accounts = useQuery({ queryKey: ['accounts'], queryFn: api.listAccounts });
  const draft = useQuery({ queryKey: ['importDraft'], queryFn: api.importDraft });
  const refresh = () => queryClient.invalidateQueries({ queryKey: ['importDraft'] });

  const d = draft.data ?? null;
  const rows = d?.rows ?? [];
  const pages = Math.max(1, Math.ceil(rows.length / PAGE));
  const shown = Math.min(page, pages - 1);
  const pageRows = rows.slice(shown * PAGE, shown * PAGE + PAGE);
  const account = d?.account ?? accounts.data?.find((a) => a.is_default)?.name ?? '';

  const preview = useMutation({
    mutationFn: (file: File) => {
      setProgress(null);
      setReading(true);
      setProblem('');
      setResult(null);
      setPage(0);
      // Each answer from the server: the saved rows, with whatever the AI has filled in so far.
      return api.importPreview(file, (processed, total) => setProgress({ processed, total }), refresh);
    },
    onError: (e: Error) => setProblem(e.message),
    onSettled: () => {
      setProgress(null);
      setReading(false);
      refresh();
    },
  });

  const commit = useMutation({
    mutationFn: ({ add, drop }: { add: ImportDraftRow[]; drop: ImportDraftRow[] }) => api.importDraftCommit(
      add.map((r) => ({ row_key: r.row.row_key, category: r.category })), drop.map((r) => r.row.row_key)),
    onSuccess: (data) => {
      setResult({ created_count: data.created_count, transaction_ids: data.transaction_ids });
      queryClient.invalidateQueries({ queryKey: ['transactions'] });
      queryClient.invalidateQueries({ queryKey: ['categories'] });
    },
    onError: (e: Error) => setProblem(e.message),
    onSettled: refresh,
  });

  const undo = useMutation({
    mutationFn: api.importDraftUndo,
    onSuccess: () => {
      setResult(null);
      setProblem('');
      queryClient.invalidateQueries({ queryKey: ['transactions'] });
    },
    onError: (e: Error) => setProblem(e.message),
    onSettled: refresh,
  });

  /** Shown at once, saved in the background. */
  function change(changes: RowChange[], newAccount?: string) {
    const byKey = new Map(changes.map((c) => [c.row_key, c]));
    queryClient.setQueryData<ImportDraft | null>(['importDraft'], (old) => old && {
      ...old,
      account: newAccount ?? old.account,
      rows: old.rows.map((r) => {
        const c = byKey.get(r.row.row_key);
        if (!c) return r;
        return { ...r, selected: c.selected ?? r.selected, ...(c.category ? { category: c.category, guessing: false } : {}) };
      }),
    });
    api.importDraftChange({ rows: changes, ...(newAccount ? { account: newAccount } : {}) })
      .catch((e: Error) => { setProblem(e.message); refresh(); });
  }

  async function readFile(file: File | undefined) {
    if (!file) return;
    if (rows.length > 0 && !await confirm(
      `${rows.length} row${rows.length === 1 ? '' : 's'} of ${d!.file_name || 'the last file'} haven't been added yet. Reading ${file.name} replaces them.`,
      { title: 'Replace the saved import?', confirmLabel: 'Replace' },
    )) return;
    preview.mutate(file);
  }
  async function onFileChange(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    e.target.value = '';  // the same file again reads again
    await readFile(file);
  }
  const [dragging, setDragging] = useState(false);

  async function discard() {
    if (rows.length > 0 && !await confirm('Nothing from it is added. What you already added stays.', {
      title: `Discard ${d?.file_name || 'this import'}?`, confirmLabel: 'Discard',
    })) return;
    await api.importDraftDiscard().catch((e: Error) => setProblem(e.message));
    setResult(null);
    refresh();
  }

  const ticked = pageRows.filter((r) => r.selected);
  const unticked = pageRows.filter((r) => !r.selected);
  const leftOutCount = rows.filter((r) => r.row.leave_out).length;
  const duplicateCount = rows.filter((r) => r.row.is_duplicate).length;
  const allTicked = pageRows.length > 0 && unticked.length === 0;

  return (
    <>
      <h1 className="text-2xl font-bold tracking-tight">Import transactions</h1>
      <p className="mb-5 mt-1 text-sm text-muted-foreground">
        Upload a bank statement: CSV, PDF or TXT. It's kept here while you review it, a page at a time: nothing is added
        until you press Add.
        {has('phone_inbox') && <> A queue file from your phone goes on the <Link to="/phone" className="underline underline-offset-2">Phone</Link> page instead.</>}
      </p>

      <Card className="mb-5">
        <CardHeader>
          <CardTitle className="text-sm font-semibold">1. Choose a file</CardTitle>
          <CardDescription>
            <details>
              <summary className="cursor-pointer text-xs underline-offset-2 hover:underline">Which files work?</summary>
              <p className="mt-1 text-xs">
                CSV or Excel (.xlsx): split Debit/Credit columns or one Amount column, most bank exports and PhonePe's CSV.
                PDF: Indian Bank, India Post and PhonePe by their own layouts, and most other banks by their columns, checked
                against the balance column (a statement that doesn't add up is refused). A scanned PDF has no text to read.
                TXT: Indian Bank's text download.
              </p>
            </details>
          </CardDescription>
        </CardHeader>
        <CardContent className="flex flex-wrap items-center gap-3">
          {/* A box to drop the statement on, or click to pick it: the browser's own
              "Choose File / No file chosen" looked out of place. */}
          <label
            className={cn('flex w-full cursor-pointer flex-col items-center justify-center gap-1.5 rounded-lg border-2 border-dashed px-6 py-8 text-center transition-colors',
              'hover:border-primary/50 hover:bg-accent/40 has-[:focus-visible]:border-ring has-[:focus-visible]:ring-[3px] has-[:focus-visible]:ring-ring/50',
              dragging && 'border-primary bg-primary/5', reading && 'pointer-events-none opacity-60')}
            onDragOver={(e) => { e.preventDefault(); setDragging(true); }}
            onDragLeave={() => setDragging(false)}
            onDrop={(e) => { e.preventDefault(); setDragging(false); if (!reading) void readFile(e.dataTransfer.files[0]); }}
          >
            <Upload aria-hidden className="size-6 text-muted-foreground" />
            <span className="text-sm font-medium">Drop a statement here, or click to choose one</span>
            <span className="text-xs text-muted-foreground">CSV, Excel, PDF or TXT</span>
            <input
              ref={fileInputRef}
              type="file"
              aria-label="Statement file"
              accept=".csv,text/csv,.pdf,application/pdf,.xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet,.txt,text/plain"
              onChange={onFileChange}
              disabled={reading}
              className="sr-only"
            />
          </label>
          {reading && (
            <div className="flex min-w-55 flex-1 items-center gap-2.5">
              {progress && progress.total > 0 ? (
                <>
                  <Progress value={(progress.processed / progress.total) * 100} className="h-1.5 max-w-50" />
                  <span className="whitespace-nowrap text-xs text-muted-foreground">
                    Picking categories {progress.processed}/{progress.total}… the rows below can be reviewed already
                  </span>
                  <Button variant="outline" size="sm" onClick={() => api.importDraftStop().catch((e: Error) => setProblem(e.message))}>
                    <Square className="size-3.5" /> Stop
                  </Button>
                </>
              ) : (
                <span className="text-sm text-muted-foreground">Reading the file…</span>
              )}
            </div>
          )}
          {problem && <span className="text-sm text-destructive">{problem}</span>}
          {result && (
            <Badge variant="outline" className="text-emerald-700 dark:text-emerald-400">
              Added {result.created_count} transaction{result.created_count === 1 ? '' : 's'}
            </Badge>
          )}
          {d && d.can_undo > 0 && (
            <Button variant="outline" size="sm" disabled={undo.isPending || commit.isPending} onClick={() => undo.mutate()}
              title="Moves the transactions the last page added to the Trash and puts its rows back here">
              <Undo2 className="size-3.5" /> {undo.isPending ? 'Undoing…' : `Undo last page (${d.can_undo})`}
            </Button>
          )}
        </CardContent>
      </Card>

      {result && has('transfers') && <ImportTransfers transactionIds={result.transaction_ids} />}

      {d && rows.length === 0 && (
        <Card>
          <CardContent className="flex flex-wrap items-center justify-between gap-3 py-4 text-sm">
            <span>Every row of {d.file_name || 'the import'} is done.</span>
            <Button variant="ghost" size="sm" onClick={discard}>Close</Button>
          </CardContent>
        </Card>
      )}

      {d && rows.length > 0 && (
        <Card>
          <CardHeader className="flex-row flex-wrap items-center justify-between gap-3 space-y-0">
            <div>
              <CardTitle className="text-sm font-semibold">2. Review {d.file_name || 'the import'}</CardTitle>
              <CardDescription>
                {rows.length} of {d.total_rows} row{d.total_rows === 1 ? '' : 's'} left to review
                {d.skipped_rows > 0 ? `, ${d.skipped_rows} skipped (no valid date/amount)` : ''}
                {duplicateCount > 0 ? ` — ${duplicateCount} look like duplicates of existing transactions and are unchecked` : ''}
                {leftOutCount > 0 ? ` — ${leftOutCount} only move your own money (UPI Lite) and are unchecked too` : ''}.
                {d.guessing > 0 && !reading ? ` ${d.guessing} never got a category from the AI: pick one, or they keep the one shown.` : ''}
              </CardDescription>
            </div>
            <div className="flex items-center gap-2">
              <span className="text-xs text-muted-foreground"
                title={d.remembered && account === d.remembered ? 'Where your last statement of this kind went' : undefined}>
                Add to account{d.remembered && account === d.remembered ? ' (as last time)' : ''}
              </span>
              <Select value={account} onValueChange={(v) => change([], v)}>
                <SelectTrigger size="sm" className="w-[140px]"><SelectValue /></SelectTrigger>
                <SelectContent>
                  {accounts.data?.map((a) => <SelectItem key={a.id} value={a.name}>{a.name}</SelectItem>)}
                </SelectContent>
              </Select>
              <Button variant="ghost" size="sm" className="text-destructive" onClick={discard}><Trash2 className="size-3.5" /> Discard</Button>
            </div>
          </CardHeader>
          <CardContent className="px-0">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead className="w-8 pl-6">
                    <Checkbox
                      aria-label="Tick every row on this page" checked={allTicked}
                      onCheckedChange={(v) => change(pageRows.map((r) => ({ row_key: r.row.row_key, selected: v === true })))}
                    />
                  </TableHead>
                  <TableHead>Date</TableHead>
                  <TableHead>Description</TableHead>
                  <TableHead className="text-right">Amount</TableHead>
                  <TableHead>Type</TableHead>
                  <TableHead>Category</TableHead>
                  <TableHead className="pr-6"><span className="sr-only">Actions</span></TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {pageRows.map((rs) => (
                  <TableRow key={rs.row.row_key} className={!rs.selected ? 'opacity-50' : undefined}>
                    <TableCell className="pl-6">
                      <Checkbox checked={rs.selected} onCheckedChange={(v) => change([{ row_key: rs.row.row_key, selected: v === true }])} />
                    </TableCell>
                    <TableCell className="whitespace-nowrap">{rs.row.date}</TableCell>
                    <TableCell className="max-w-[360px] truncate" title={rs.row.description}><ShortDescription full={rs.row.description} short={rs.row.short_description} /></TableCell>
                    <TableCell className="text-right tabular-nums">{fmtMoney(rs.row.amount)}</TableCell>
                    <TableCell>
                      <Badge variant={rs.row.transaction_type === 'Income' ? 'secondary' : 'outline'}>{rs.row.transaction_type}</Badge>
                    </TableCell>
                    <TableCell>
                      <div className="flex items-center gap-1.5">
                        <Select value={rs.category} onValueChange={(v) => change([{ row_key: rs.row.row_key, category: v }])}>
                          <SelectTrigger size="sm" className="w-[150px]"><SelectValue /></SelectTrigger>
                          <SelectContent>
                            {categories.data?.map((c) => <SelectItem key={c.id} value={c.name}>{c.name}</SelectItem>)}
                          </SelectContent>
                        </Select>
                        {rs.guessing && reading && <span className="text-xs text-muted-foreground" title="The AI hasn't reached this one yet">AI…</span>}
                      </div>
                    </TableCell>
                    <TableCell className="pr-6">
                      {rs.row.is_duplicate && (
                        <Badge variant="destructive" title={`Matches existing transaction ${rs.row.duplicate_of}`}>
                          Possible duplicate
                        </Badge>
                      )}
                      {rs.row.leave_out && (
                        <Badge variant="outline" title="Your own money moving, not spending: the payments made from it count">{rs.row.leave_out}</Badge>
                      )}
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </CardContent>
          <div className="flex flex-wrap items-center gap-3 border-t px-6 pt-6">
            <Button disabled={pageRows.length === 0 || commit.isPending} onClick={() => commit.mutate({ add: ticked, drop: unticked })}>
              <Upload className="size-4" />
              {commit.isPending ? 'Adding…' : `Add ${ticked.length} ticked on this page`}
            </Button>
            <span className="text-xs text-muted-foreground">
              {unticked.length > 0 ? `The ${unticked.length} unticked on this page are dropped. ` : ''}The other pages stay here for later.
            </span>
            {pages > 1 && (
              <div className="ml-auto flex items-center gap-1">
                <Button variant="outline" size="icon" aria-label="Previous page" disabled={shown === 0} onClick={() => setPage(shown - 1)}><ChevronLeft className="size-4" /></Button>
                <span className="px-2 text-sm tabular-nums">Page {shown + 1} of {pages}</span>
                <Button variant="outline" size="icon" aria-label="Next page" disabled={shown >= pages - 1} onClick={() => setPage(shown + 1)}><ChevronRight className="size-4" /></Button>
              </div>
            )}
          </div>
        </Card>
      )}
      {dialog}
    </>
  );
}
