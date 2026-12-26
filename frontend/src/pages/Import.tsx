import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useRef } from 'react';
import { Upload } from 'lucide-react';
import { Link } from 'react-router-dom';
import { api } from '../lib/api';
import { useKept } from '../lib/kept';
import { fmtMoney } from '../lib/format';
import { useCapabilities } from '../lib/useCapabilities';
import type { ImportPreviewResult, ImportRowPreview } from '../lib/types';
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from '@/components/ui/card';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import { Checkbox } from '@/components/ui/checkbox';
import { Progress } from '@/components/ui/progress';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';
import { ShortDescription } from '../components/ShortDescription';
import { ImportTransfers } from '../components/ImportTransfers';

interface RowState {
  row: ImportRowPreview;
  selected: boolean;
  category: string;
}

export function Import() {
  const { has } = useCapabilities();
  const queryClient = useQueryClient();
  const fileInputRef = useRef<HTMLInputElement>(null);
  // Kept, not useState: hiding or showing amounts rebuilds the page, and the
  // preview (ticks and categories chosen) has to be there after it.
  const [fileName, setFileName] = useKept<string | null>('import.fileName', null);
  const [chosenAccount, setAccount] = useKept<string | null>('import.account', null);
  const [kind, setKind] = useKept('import.kind', '');
  const [remembered, setRemembered] = useKept<string | null>('import.remembered', null);
  const [rowStates, setRowStates] = useKept<RowState[] | null>('import.rows', null);
  const [meta, setMeta] = useKept<Pick<ImportPreviewResult, 'skipped_rows'> | null>('import.meta', null);
  const [result, setResult] = useKept<{ created_count: number; transaction_ids: string[] } | null>('import.result', null);
  // null while still parsing/tiering (regex + exact-match, effectively
  // instant); once set, `total` is how many rows needed an LLM guess - 0
  // means nothing did, so the whole import finishes right away.
  const [progress, setProgress] = useKept<{ processed: number; total: number } | null>('import.progress', null);

  const categories = useQuery({ queryKey: ['categories'], queryFn: api.listCategories });
  const accounts = useQuery({ queryKey: ['accounts'], queryFn: api.listAccounts });
  // Starts on the profile's default account (found by flag, whatever it's named) until one is picked.
  const account = chosenAccount ?? accounts.data?.find((a) => a.is_default)?.name ?? '';

  const preview = useMutation({
    mutationFn: (file: File) => {
      setProgress(null);
      return api.importPreview(file, (processed, total) => setProgress({ processed, total }));
    },
    onSuccess: (data) => {
      setResult(null);
      setMeta({ skipped_rows: data.skipped_rows });
      // The last statement of this kind went into this account: start there.
      setKind(data.kind);
      setRemembered(data.account);
      setAccount(data.account);
      setRowStates(data.rows.map((row) => ({
        row,
        selected: !row.is_duplicate && !row.leave_out,
        category: row.category_guess,
      })));
    },
    onSettled: () => setProgress(null),
  });

  const commit = useMutation({
    mutationFn: (rows: RowState[]) => api.importCommit(rows.map((rs) => ({
      date: rs.row.date, description: rs.row.description, amount: rs.row.amount,
      transaction_type: rs.row.transaction_type, category: rs.category, account,
    })), kind),
    onSuccess: (data) => {
      setResult({ created_count: data.created_count, transaction_ids: data.transaction_ids });
      setRowStates(null);
      setFileName(null);
      if (fileInputRef.current) fileInputRef.current.value = '';
      queryClient.invalidateQueries({ queryKey: ['transactions'] });
      queryClient.invalidateQueries({ queryKey: ['categories'] });
    },
  });

  function onFileChange(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    setFileName(file.name);
    preview.mutate(file);
  }

  function toggleRow(rowKey: string, selected: boolean) {
    setRowStates((prev) => prev && prev.map((rs) => (rs.row.row_key === rowKey ? { ...rs, selected } : rs)));
  }

  function setRowCategory(rowKey: string, category: string) {
    setRowStates((prev) => prev && prev.map((rs) => (rs.row.row_key === rowKey ? { ...rs, category } : rs)));
  }

  const selectedRows = rowStates?.filter((rs) => rs.selected) ?? [];
  const leftOutCount = rowStates?.filter((rs) => rs.row.leave_out).length ?? 0;
  const duplicateCount = rowStates?.filter((rs) => rs.row.is_duplicate).length ?? 0;

  return (
    <>
      <h1 className="text-2xl font-bold tracking-tight">Import Transactions</h1>
      <p className="mb-5 mt-1 text-sm text-muted-foreground">
        Upload a bank statement: CSV, PDF or TXT. Nothing is saved until you review the preview below and confirm.
        {has('phone_inbox') && <> A queue file from your phone goes on the <Link to="/phone" className="underline underline-offset-2">Phone</Link> page instead.</>}
      </p>

      <Card className="mb-5">
        <CardHeader>
          <CardTitle className="text-sm font-semibold">1. Choose a file</CardTitle>
          <CardDescription>CSV: works with split Debit/Credit columns or a single signed Amount column - most Indian bank exports included, and PhonePe's CSV. PDF: Indian Bank and India Post account statements, and PhonePe's transaction statement. TXT: Indian Bank's text download.</CardDescription>
        </CardHeader>
        <CardContent className="flex flex-wrap items-center gap-3">
          <input
            ref={fileInputRef}
            type="file"
            accept=".csv,text/csv,.pdf,application/pdf,.txt,text/plain"
            onChange={onFileChange}
            className="text-sm file:mr-3 file:rounded-md file:border file:border-input file:bg-transparent file:px-3 file:py-1.5 file:text-sm file:font-medium file:hover:bg-accent"
          />
          {preview.isPending && (
            <div className="flex min-w-55 flex-1 items-center gap-2.5">
              {progress && progress.total > 0 ? (
                <>
                  <Progress value={(progress.processed / progress.total) * 100} className="h-1.5 max-w-50" />
                  <span className="whitespace-nowrap text-xs text-muted-foreground">
                    Categorizing {progress.processed}/{progress.total}…
                  </span>
                </>
              ) : (
                <span className="text-sm text-muted-foreground">Parsing…</span>
              )}
            </div>
          )}
          {preview.isError && <span className="text-sm text-destructive">{(preview.error as Error).message}</span>}
          {result && (
            <Badge variant="outline" className="text-emerald-600 dark:text-emerald-400">
              Imported {result.created_count} transaction{result.created_count === 1 ? '' : 's'} from {fileName ?? 'file'}
            </Badge>
          )}
        </CardContent>
      </Card>

      {result && has('transfers') && <ImportTransfers transactionIds={result.transaction_ids} />}

      {rowStates && rowStates.length > 0 && (
        <Card>
          <CardHeader className="flex-row items-center justify-between gap-3 space-y-0">
            <div>
              <CardTitle className="text-sm font-semibold">2. Review before importing</CardTitle>
              <CardDescription>
                {rowStates.length} row{rowStates.length === 1 ? '' : 's'} parsed
                {meta && meta.skipped_rows > 0 ? `, ${meta.skipped_rows} skipped (no valid date/amount)` : ''}
                {duplicateCount > 0 ? ` — ${duplicateCount} look like duplicates of existing transactions and are unchecked by default` : ''}
                {leftOutCount > 0 ? ` — ${leftOutCount} only move your own money (UPI Lite) and are unchecked too` : ''}.
              </CardDescription>
            </div>
            <div className="flex items-center gap-2">
              <span className="text-xs text-muted-foreground"
                title={remembered && account === remembered ? 'Where your last statement of this kind went' : undefined}>
                Import into account{remembered && account === remembered ? ' (as last time)' : ''}
              </span>
              <Select value={account} onValueChange={setAccount}>
                <SelectTrigger size="sm" className="w-[140px]"><SelectValue /></SelectTrigger>
                <SelectContent>
                  {accounts.data?.map((a) => <SelectItem key={a.id} value={a.name}>{a.name}</SelectItem>)}
                </SelectContent>
              </Select>
            </div>
          </CardHeader>
          <CardContent className="px-0">
            <div className="max-h-[520px] overflow-y-auto">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead className="w-8 pl-6"></TableHead>
                    <TableHead>Date</TableHead>
                    <TableHead>Description</TableHead>
                    <TableHead className="text-right">Amount</TableHead>
                    <TableHead>Type</TableHead>
                    <TableHead>Category</TableHead>
                    <TableHead className="pr-6"></TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {rowStates.map((rs) => (
                    <TableRow key={rs.row.row_key} className={!rs.selected ? 'opacity-50' : undefined}>
                      <TableCell className="pl-6">
                        <Checkbox checked={rs.selected} onCheckedChange={(v) => toggleRow(rs.row.row_key, v === true)} />
                      </TableCell>
                      <TableCell className="whitespace-nowrap">{rs.row.date}</TableCell>
                      <TableCell className="max-w-[360px] truncate" title={rs.row.description}><ShortDescription full={rs.row.description} short={rs.row.short_description} /></TableCell>
                      <TableCell className="text-right tabular-nums">{fmtMoney(rs.row.amount)}</TableCell>
                      <TableCell>
                        <Badge variant={rs.row.transaction_type === 'Income' ? 'secondary' : 'outline'}>{rs.row.transaction_type}</Badge>
                      </TableCell>
                      <TableCell>
                        <Select value={rs.category} onValueChange={(v) => setRowCategory(rs.row.row_key, v)}>
                          <SelectTrigger size="sm" className="w-[150px]"><SelectValue /></SelectTrigger>
                          <SelectContent>
                            {categories.data?.map((c) => <SelectItem key={c.id} value={c.name}>{c.name}</SelectItem>)}
                          </SelectContent>
                        </Select>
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
            </div>
          </CardContent>
          <div className="flex items-center gap-3 border-t px-6 pt-6">
            <Button
              disabled={selectedRows.length === 0 || commit.isPending}
              onClick={() => commit.mutate(selectedRows)}
            >
              <Upload className="size-4" />
              {commit.isPending ? 'Importing…' : `Import ${selectedRows.length} selected transaction${selectedRows.length === 1 ? '' : 's'}`}
            </Button>
            {commit.isError && <span className="text-sm text-destructive">{(commit.error as Error).message}</span>}
          </div>
        </Card>
      )}
    </>
  );
}
