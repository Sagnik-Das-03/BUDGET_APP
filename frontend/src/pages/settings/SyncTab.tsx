import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { api } from '@/lib/api';
import { sheetUrl } from '@/lib/format';
import { extractSpreadsheetId } from '@/lib/sheetId';
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from '@/components/ui/card';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { ToggleGroup, ToggleGroupItem } from '@/components/ui/toggle-group';
import { KeyRow } from '@/components/KeyRow';

/** Google Sheets sync of this profile: its keys, its Sheet, how often and in what order. */
export function SyncTab({ profile }: { profile?: string }) {
  const queryClient = useQueryClient();
  const config = useQuery({ queryKey: ['syncConfig'], queryFn: api.syncConfig });
  const refetch = () => queryClient.invalidateQueries({ queryKey: ['syncConfig'] });

  // Each input shows what the server says, again whenever that changes; set
  // while rendering, not after. The null start also fills it on the first render.
  const savedSheet = config.data?.google_spreadsheet_id ?? '';
  const [spreadsheetIdInput, setSpreadsheetIdInput] = useState('');
  const [shownSheet, setShownSheet] = useState<string | null>(null);
  if (shownSheet !== savedSheet) {
    setShownSheet(savedSheet);
    setSpreadsheetIdInput(savedSheet);
  }
  const saveSpreadsheetId = useMutation({ mutationFn: (id: string) => api.setSpreadsheetId(id), onSuccess: refetch });

  const [intervalInput, setIntervalInput] = useState('');
  const [shownConfig, setShownConfig] = useState<typeof config.data | null>(null);
  if (shownConfig !== config.data) {
    setShownConfig(config.data);
    if (config.data) setIntervalInput(String(config.data.sync_interval_seconds));
  }
  const saveInterval = useMutation({ mutationFn: (seconds: number) => api.setSyncInterval(seconds), onSuccess: refetch });

  const setSortDirection = useMutation({
    mutationFn: (descending: boolean) => api.setSheetSortDirection(descending),
    onSuccess: refetch,
  });

  const compactSheet = useMutation({ mutationFn: () => api.compactSheetNow() });
  const compactMessage = (() => {
    const r = compactSheet.data;
    if (!r) return null;
    if ('error' in r) return r.error;
    if (!r.removed_blank && !r.reordered) return 'Already tidy — nothing to clean up or reorder.';
    const parts = [];
    if (r.removed_blank) parts.push(`removed ${r.removed_blank} blank row${r.removed_blank === 1 ? '' : 's'}`);
    if (r.reordered) parts.push(`re-sorted by date (${config.data?.sheet_sort_descending === false ? 'oldest' : 'newest'} first)`);
    return parts.join(', ') + '.';
  })();

  const setTabOrderDirection = useMutation({
    mutationFn: (descending: boolean) => api.setTabOrderDirection(descending),
    onSuccess: refetch,
  });

  const reorderTabs = useMutation({ mutationFn: () => api.reorderTabsNow() });
  const reorderTabsMessage = (() => {
    const r = reorderTabs.data;
    if (!r) return null;
    if ('error' in r) return r.error;
    return r.reordered
      ? `Re-ordered dated tabs (${config.data?.period_tab_sort_descending === false ? 'oldest' : 'newest'} first).`
      : 'Tabs are already in order.';
  })();

  return (
    <Card>
      <CardHeader>
        <CardTitle>Google Sheets sync{profile ? ` — ${profile}` : ''}</CardTitle>
        <CardDescription className="space-y-0.5">
          <div>
            Credentials: {config.data?.credentials_configured
              ? (config.data.account_keys?.writer ? `✓ ${config.data.account}'s writer key` : '✓ this profile\'s own writer key')
              : '✗ no writer key: this profile doesn\'t sync — see backend/docs/service_account_setup.md'}
          </div>
          <div>Sync interval: every {config.data?.sync_interval_seconds}s</div>
          <div>
            Every profile needs its own spreadsheet ID. Keys can be set once for the whole account
            on the Account page, or per profile below. There is no default key.
          </div>
        </CardDescription>
      </CardHeader>
      <KeyRow
        label="Writer key" email={config.data?.credentials_client_email ?? null}
        upload={api.uploadCredentials} clear={api.clearCredentials}
        heldBy={config.data?.account_keys?.writer ? config.data.account : null}
        help="This profile's own service account key, with Editor access to its Sheet: the desktop syncs with it."
      />
      <KeyRow
        label="Reader key" email={config.data?.reader_client_email ?? null}
        upload={api.uploadReaderCredentials} clear={api.clearReaderCredentials}
        heldBy={config.data?.account_keys?.reader ? config.data.account : null}
        help="A second service account with Viewer access to this profile's Sheet. The linked phone gets it and reads the Sheet with it."
      />
      <CardContent className="flex flex-wrap items-center gap-2.5 border-b pb-4">
        <Label htmlFor="spreadsheet-id-input" className="text-sm">Spreadsheet ID</Label>
        <Input
          id="spreadsheet-id-input" className="w-80" placeholder="e.g. 1dCcwuvIpMBvSjtQ2ghs... or paste the full sheet URL"
          value={spreadsheetIdInput} onChange={(e) => setSpreadsheetIdInput(extractSpreadsheetId(e.target.value))}
        />
        <Button
          size="sm" disabled={saveSpreadsheetId.isPending}
          onClick={() => saveSpreadsheetId.mutate(extractSpreadsheetId(spreadsheetIdInput).trim())}
        >
          Save
        </Button>
        {saveSpreadsheetId.isSuccess && <span className="text-sm text-green-600">Saved.</span>}
        {saveSpreadsheetId.isError && <span className="w-full text-sm text-destructive">{(saveSpreadsheetId.error as Error).message}</span>}
        {config.data?.google_spreadsheet_id && (
          <a
            href={sheetUrl(config.data.google_spreadsheet_id)}
            target="_blank" rel="noreferrer" className="text-sm text-primary underline underline-offset-2"
          >
            Open in Sheets
          </a>
        )}
        <span className="w-full text-xs text-muted-foreground">
          Paste the sheet's full URL or just the ID (the long value between /d/ and /edit) - either works, a
          pasted URL is trimmed down automatically. Leave blank to turn sync off for this profile. See
          backend/docs/service_account_setup.md for sharing a sheet with the service account first.
        </span>
      </CardContent>
      <CardContent className="flex flex-wrap items-center gap-2.5">
        <Label htmlFor="interval-input" className="text-sm">Change to</Label>
        <Input id="interval-input" type="number" min={config.data?.sync_interval_min ?? 15} step="5"
          className="w-24" value={intervalInput} onChange={(e) => setIntervalInput(e.target.value)} />
        <span className="text-sm text-muted-foreground">seconds</span>
        <Button size="sm" onClick={() => {
          const v = parseInt(intervalInput, 10);
          const min = config.data?.sync_interval_min ?? 15;
          if (!v || v < min) { alert(`Enter at least ${min} seconds`); return; }
          saveInterval.mutate(v);
        }}>Save</Button>
        <span className="text-xs text-muted-foreground">
          Takes effect immediately, no restart — overrides SYNC_INTERVAL_SECONDS in .env
          (default: {config.data?.sync_interval_default}s) until changed again here.
        </span>
      </CardContent>
      <CardContent className="flex flex-wrap items-center gap-2.5 border-t pt-4">
        <Label className="text-sm">Sort by date</Label>
        <ToggleGroup
          type="single"
          variant="outline"
          size="sm"
          value={config.data?.sheet_sort_descending === false ? 'asc' : 'desc'}
          onValueChange={(v) => v && setSortDirection.mutate(v === 'desc')}
        >
          <ToggleGroupItem value="desc" className="px-2.5 text-xs">Newest first</ToggleGroupItem>
          <ToggleGroupItem value="asc" className="px-2.5 text-xs">Oldest first</ToggleGroupItem>
        </ToggleGroup>
        <Button size="sm" variant="outline" disabled={compactSheet.isPending} onClick={() => compactSheet.mutate()}>
          {compactSheet.isPending ? 'Cleaning up…' : 'Clean up and sort the Sheet now'}
        </Button>
        <span className="w-full text-xs text-muted-foreground">
          Removes blank rows (left behind by a permanent delete) and re-sorts the Transactions tab by date in the
          direction above. This already happens automatically on every sync — use the button to see it right away.
        </span>
        {compactMessage && <span className="w-full text-xs text-muted-foreground">{compactMessage}</span>}
      </CardContent>
      <CardContent className="flex flex-wrap items-center gap-2.5 border-t pt-4">
        <Label className="text-sm">Order dated tabs</Label>
        <ToggleGroup
          type="single"
          variant="outline"
          size="sm"
          value={config.data?.period_tab_sort_descending === false ? 'asc' : 'desc'}
          onValueChange={(v) => v && setTabOrderDirection.mutate(v === 'desc')}
        >
          <ToggleGroupItem value="desc" className="px-2.5 text-xs">Newest first</ToggleGroupItem>
          <ToggleGroupItem value="asc" className="px-2.5 text-xs">Oldest first</ToggleGroupItem>
        </ToggleGroup>
        <Button size="sm" variant="outline" disabled={reorderTabs.isPending} onClick={() => reorderTabs.mutate()}>
          {reorderTabs.isPending ? 'Reordering…' : 'Reorder tabs now'}
        </Button>
        <span className="w-full text-xs text-muted-foreground">
          Keeps the tab bar as Transactions, Dashboard, Yearly Summary, Monthly Breakdown, Weekly Summary, then
          the tabs of this month and of each year in the order above - a new month is otherwise just appended
          wherever the tab bar happens to end. Runs on every sync too.
        </span>
        {reorderTabsMessage && <span className="w-full text-xs text-muted-foreground">{reorderTabsMessage}</span>}
      </CardContent>
    </Card>
  );
}
