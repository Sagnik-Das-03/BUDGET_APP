import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useRef, useState } from 'react';
import { Trash2 } from 'lucide-react';
import { api } from '@/lib/api';
import { useConfirmDialog } from '@/lib/useConfirmDialog';
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from '@/components/ui/card';
import { Button } from '@/components/ui/button';

/** This profile's own backup file (download, import), and deleting what hasn't synced yet. */
export function DataTab({ profile }: { profile?: string }) {
  const queryClient = useQueryClient();
  const { confirm, dialog: confirmDialog } = useConfirmDialog();

  const [pendingDeleteResult, setPendingDeleteResult] = useState<{ total: number } | null>(null);
  const deletePending = useMutation({
    mutationFn: () => api.deletePendingTransactions(),
    onSuccess: (data) => {
      setPendingDeleteResult({ total: data.total });
      queryClient.invalidateQueries({ queryKey: ['transactions'] });
    },
  });

  const importFileRef = useRef<HTMLInputElement>(null);
  const [importError, setImportError] = useState<string | null>(null);
  const importData = useMutation({
    mutationFn: (data: Record<string, unknown>) => api.importTenantData(data),
    onSuccess: () => {
      setImportError(null);
      queryClient.invalidateQueries({ queryKey: ['transactions'] });
      queryClient.invalidateQueries({ queryKey: ['categories'] });
      queryClient.invalidateQueries({ queryKey: ['accounts'] });
    },
  });
  const importResult = importData.data;

  return <>
    <Card>
      <CardHeader>
        <CardTitle>Export / import{profile ? ` — ${profile}` : ''}</CardTitle>
        <CardDescription>
          A backup independent of Google Sheets sync - categories, accounts, budgets, savings goal and
          transactions, as a plain JSON file you keep yourself. Never includes your spreadsheet id or
          Sheets credentials. Importing skips any transaction already present (by its ID for this
          profile's own backup, by date, amount and description for another profile's), so
          re-importing the same file twice is safe.
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-wrap items-center gap-2.5">
        <Button variant="outline" size="sm" asChild>
          <a href={api.exportTenantDataUrl} download>Download export</a>
        </Button>
        <input
          ref={importFileRef}
          type="file"
          accept="application/json,.json"
          className="hidden"
          onChange={(e) => {
            const file = e.target.files?.[0];
            if (!file) return;
            importData.reset();
            setImportError(null);
            const reader = new FileReader();
            reader.onload = () => {
              try {
                const data = JSON.parse(reader.result as string);
                importData.mutate(data);
              } catch {
                setImportError('That file is not valid JSON.');
              }
            };
            reader.readAsText(file);
            e.target.value = '';
          }}
        />
        <Button variant="outline" size="sm" disabled={importData.isPending} onClick={() => importFileRef.current?.click()}>
          {importData.isPending ? 'Importing…' : 'Import from file'}
        </Button>
        {importResult && (
          <span className="text-xs text-muted-foreground">
            Imported {importResult.transactions_created} new transaction{importResult.transactions_created === 1 ? '' : 's'}
            {importResult.transactions_skipped_existing > 0 && ` (${importResult.transactions_skipped_existing} already present, skipped)`}.
          </span>
        )}
        {(importError || importData.isError) && (
          <span className="text-xs text-destructive">{importError || (importData.error as Error).message}</span>
        )}
      </CardContent>
    </Card>

    <Card className="border-destructive/40">
      <CardHeader>
        <CardTitle className="text-destructive">Data management</CardTitle>
        <CardDescription>
          Deletes every transaction still waiting to sync (or that previously failed to sync) - e.g. to discard
          a bad CSV import before it ever reaches Google Sheets. Already-synced transactions are never touched.
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-wrap items-center gap-2.5">
        <Button
          variant="destructive"
          size="sm"
          disabled={deletePending.isPending}
          onClick={async () => {
            if (await confirm(
              'Delete ALL pending / failed-sync transactions? This cannot be undone from the UI. ' +
              'Transactions already synced to Google Sheets are not affected.',
            )) {
              setPendingDeleteResult(null);
              deletePending.mutate();
            }
          }}
        >
          <Trash2 className="size-4" />
          {deletePending.isPending ? 'Deleting…' : 'Delete all pending transactions'}
        </Button>
        {pendingDeleteResult && (
          <span className="text-xs text-muted-foreground">
            Deleted {pendingDeleteResult.total} transaction{pendingDeleteResult.total === 1 ? '' : 's'}.
          </span>
        )}
        {deletePending.isError && (
          <span className="text-xs text-destructive">{(deletePending.error as Error).message}</span>
        )}
      </CardContent>
    </Card>
    {confirmDialog}
  </>;
}
