import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useRef, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { Lock, LockOpen, Trash2, X } from 'lucide-react';
import { api } from '../lib/api';
import { fmtMoney, fmtPct, numberStyle, setNumberStyle, sheetUrl, type NumberStyle } from '../lib/format';
import { useCapabilities } from '../lib/useCapabilities';
import { useConfirmDialog } from '../lib/useConfirmDialog';
import type { ChartPalette } from '../lib/types';
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from '@/components/ui/card';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Badge } from '@/components/ui/badge';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';
import { ToggleGroup, ToggleGroupItem } from '@/components/ui/toggle-group';
import { ColorSwatchInput } from '@/components/ColorSwatchInput';
import { CategoryGroupsCard } from '@/components/CategoryGroupsCard';
import { RenameRulesCard } from '@/components/RenameRulesCard';
import { CustomKpisCard } from '@/components/CustomKpisCard';
import { BalancesSettings } from '@/components/BalancesSettings';
import { DebtsSettings } from '@/components/DebtsSettings';
import { MostUsedPages } from '@/components/MostUsedPages';
import { SettingsTabs } from '@/components/SettingsTabs';
import { SETTINGS_TABS } from '@/lib/settingsTabs';
import { KeyRow } from '@/components/KeyRow';
import { ScopeNote } from '@/components/ScopeNote';
import { EnvelopeSets } from '@/components/EnvelopeSets';
import { extractSpreadsheetId } from '../lib/sheetId';
import { convertTyped, goalBoxText, goalPercent, type GoalUnit } from '../lib/goalInput';
import { budgetSplit, goalKind, type GoalKind } from '../lib/budgetSplit';
import { useProfileColors } from '../lib/useProfileColors';
import { setFinancialYear, useFinancialYear } from '../lib/yearKind';


const NUMBER_STYLES: { value: NumberStyle; label: string; example?: string }[] = [
  { value: 'currency', label: 'As the currency does' },
  { value: 'en-IN', label: 'Indian', example: '12,34,567' },
  { value: 'en-US', label: 'International', example: '1,234,567' },
];

export function Settings() {
  const { readOnly, has } = useCapabilities();
  const queryClient = useQueryClient();
  const { confirm, dialog: confirmDialog } = useConfirmDialog();
  const config = useQuery({ queryKey: ['syncConfig'], queryFn: api.syncConfig });
  const savingsGoal = useQuery({ queryKey: ['savingsGoal'], queryFn: api.getSavingsGoal });
  const budgets = useQuery({ queryKey: ['budgets'], queryFn: api.listBudgets });
  const suggestions = useQuery({ queryKey: ['budgetSuggestions'], queryFn: api.budgetSuggestions });
  const categories = useQuery({ queryKey: ['categories'], queryFn: api.listCategories });
  const accounts = useQuery({ queryKey: ['accounts'], queryFn: api.listAccounts });
  const palette = useQuery({ queryKey: ['chartPalette'], queryFn: api.getPalette });
  const currency = useQuery({ queryKey: ['currency'], queryFn: api.getCurrency });
  const users = useQuery({ queryKey: ['users'], queryFn: () => api.listUsers() });

  const invalidate = (key: string) => queryClient.invalidateQueries({ queryKey: [key] });

  // One group of cards at a time: the page had grown to a long scroll. The
  // tab is in the address (?tab=budgets), so a link can open the right one.
  const activeUser = users.data?.find((u) => u.is_active);
  const tabs = SETTINGS_TABS.filter((t) => !readOnly || t.onPhone);
  const [params, setParams] = useSearchParams();
  const tab = tabs.find((t) => t.id === params.get('tab'))?.id ?? tabs[0].id;
  const setTab = (id: string) => setParams((p) => { p.set('tab', id); return p; }, { replace: true });
  const { active: profileTint } = useProfileColors();
  const fy = useFinancialYear();
  const [spreadsheetIdInput, setSpreadsheetIdInput] = useState('');
  // Each input shows what the server says, again whenever that changes; set
  // while rendering, not after.
  const savedSheet = config.data?.google_spreadsheet_id ?? '';
  const [shownSheet, setShownSheet] = useState<string | null>(null);
  if (shownSheet !== savedSheet) {
    setShownSheet(savedSheet);
    setSpreadsheetIdInput(savedSheet);
  }
  const saveSpreadsheetId = useMutation({
    mutationFn: (id: string) => api.setSpreadsheetId(id),
    onSuccess: () => invalidate('syncConfig'),
  });


  const [goalInput, setGoalInput] = useState('');
  const [shownGoal, setShownGoal] = useState(savingsGoal.data);
  if (shownGoal !== savingsGoal.data) {
    setShownGoal(savingsGoal.data);
    if (savingsGoal.data?.goal_amount) setGoalInput(String(savingsGoal.data.goal_amount));
  }

  const [intervalInput, setIntervalInput] = useState('');
  const [shownConfig, setShownConfig] = useState(config.data);
  if (shownConfig !== config.data) {
    setShownConfig(config.data);
    if (config.data) setIntervalInput(String(config.data.sync_interval_seconds));
  }
  const saveInterval = useMutation({
    mutationFn: (seconds: number) => api.setSyncInterval(seconds),
    onSuccess: () => invalidate('syncConfig'),
  });

  const setSortDirection = useMutation({
    mutationFn: (descending: boolean) => api.setSheetSortDirection(descending),
    onSuccess: () => invalidate('syncConfig'),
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
    onSuccess: () => invalidate('syncConfig'),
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

  const saveSavingsGoal = useMutation({
    mutationFn: (amount: number) => api.setSavingsGoal(amount),
    onSuccess: () => invalidate('savingsGoal'),
  });
  const clearSavingsGoal = useMutation({
    mutationFn: () => api.clearSavingsGoal(),
    onSuccess: () => { setGoalInput(''); invalidate('savingsGoal'); },
  });

  const [budgetInputs, setBudgetInputs] = useState<Record<string, string>>({});
  // Goals are saved as percents of the monthly budget; they can be typed as money too.
  const [goalUnit, setGoalUnit] = useState<GoalUnit>('percent');
  const [fixedRows, setFixedRows] = useState<Record<string, boolean>>({});
  // The monthly budget: goals are typed as a percent of it once there is one.
  const budgetBase = budgets.data?.base?.median || null;
  const saveBudget = useMutation({
    mutationFn: ({ category, value, fixed = false }: { category: string; value: number; fixed?: boolean }) =>
      api.setBudget(category, fixed ? { goal_amount: value, fixed: true } : budgetBase ? { goal_percent: value } : { goal_amount: value }),
    onSuccess: () => { invalidate('budgets'); invalidate('envelopes'); },
  });
  const clearBudget = useMutation({
    mutationFn: (category: string) => api.clearBudget(category),
    onSuccess: () => { invalidate('budgets'); invalidate('envelopes'); },
  });

  const [newCatName, setNewCatName] = useState('');
  const [newCatColor, setNewCatColor] = useState('#898781');
  const addCategory = useMutation({
    mutationFn: () => api.addCategory(newCatName, newCatColor),
    onSuccess: () => { setNewCatName(''); invalidate('categories'); },
  });
  const deactivateCategory = useMutation({
    mutationFn: (id: number) => api.deactivateCategory(id),
    onSuccess: () => invalidate('categories'),
  });
  const updateCategoryColor = useMutation({
    mutationFn: ({ id, name, color }: { id: number; name: string; color: string }) => api.updateCategory(id, name, color),
    onSuccess: () => invalidate('categories'),
  });
  const setCategoryEssential = useMutation({
    mutationFn: ({ id, isEssential }: { id: number; isEssential: boolean }) => api.setCategoryEssential(id, isEssential),
    onSuccess: () => invalidate('categories'),
  });
  const categoryGroups = useQuery({ queryKey: ['categoryGroups'], queryFn: api.listCategoryGroups });
  // Changes which bucket past transactions land in, so the dashboard
  // figures have to refetch too, not just the category list.
  const setCategoryGroup = useMutation({
    mutationFn: ({ id, groupKey }: { id: number; groupKey: string }) => api.setCategoryGroup(id, groupKey),
    onSuccess: () => queryClient.invalidateQueries(),
  });

  const setCurrency = useMutation({
    mutationFn: api.setCurrency,
    onSuccess: (data) => queryClient.setQueryData(['currency'], data),
  });
  const setPalette = useMutation({
    mutationFn: (partial: Partial<ChartPalette>) => api.setPalette(partial),
    onSuccess: () => invalidate('chartPalette'),
  });
  const resetPalette = useMutation({
    mutationFn: () => api.resetPalette(),
    onSuccess: () => invalidate('chartPalette'),
  });

  const [newAcctName, setNewAcctName] = useState('');
  const addAccount = useMutation({
    mutationFn: () => api.addAccount(newAcctName),
    onSuccess: () => { setNewAcctName(''); invalidate('accounts'); },
  });
  const deactivateAccount = useMutation({
    mutationFn: (id: number) => api.deactivateAccount(id),
    onSuccess: () => invalidate('accounts'),
  });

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

  const goalByCategory: Record<string, number> = {};
  const percentByCategory: Record<string, number | null> = {};
  const savedFixed: Record<string, boolean> = {};
  budgets.data?.goals.filter((b) => !b.period_key).forEach((b) => {
    goalByCategory[b.category] = b.goal_amount;
    percentByCategory[b.category] = b.goal_percent;
    savedFixed[b.category] = !!b.fixed;
  });
  // A fixed goal is typed and kept as money, whatever the income (the lock on its row).
  const isFixed = (category: string) => fixedRows[category] ?? savedFixed[category] ?? false;
  /** What's typed in the goal box: a percent once there's a budget, else an amount. */
  const goalText = (category: string) => {
    if (budgetBase) return goalBoxText(isFixed(category) ? 'money' : goalUnit, percentByCategory[category], goalByCategory[category]);
    return goalByCategory[category] ? String(goalByCategory[category]) : '';
  };
  const switchUnit = (unit: GoalUnit) => {
    if (!budgetBase || unit === goalUnit) return;
    setBudgetInputs(Object.fromEntries(Object.entries(budgetInputs).map(([c, v]) => [c, isFixed(c) ? v : convertTyped(v, unit, budgetBase)])));
    setGoalUnit(unit);
  };
  /** A suggestion (an amount) as it goes in the box: to the nearest half percent once there's a budget. */
  const suggestionText = (amount: number) => budgetBase && goalUnit === 'percent' ? String(Math.round(amount / budgetBase * 200) / 2) : String(amount);
  const plannedTotal = Object.values(goalByCategory).reduce((sum, v) => sum + v, 0);
  const split = categories.data ? budgetSplit(categories.data, goalByCategory, budgetBase) : [];
  const suggestedFor = new Map((suggestions.data ?? []).map((s) => [s.category, s] as const));
  // Categories the history has a figure for, with no goal and nothing typed in yet.
  const emptyWithSuggestion = [...suggestedFor.keys()].filter((c) => !goalByCategory[c] && !budgetInputs[c]);

  return (
    <div className="flex flex-col gap-8">
      <h1 className="flex items-center gap-2 text-2xl font-bold tracking-tight">
        Settings
        {activeUser && !activeUser.is_admin && <>
          <span className="font-normal text-muted-foreground">—</span>
          {profileTint && <span className="size-3 rounded-full" style={{ background: profileTint }} />}
          <span>{activeUser.username}</span>
        </>}
      </h1>
      {readOnly && (
        <p className="-mt-6 text-sm text-muted-foreground">
          How this profile is set up, live from Google Sheets. Changing it happens in the main app.
        </p>
      )}
      <SettingsTabs tabs={tabs} active={tab} onChange={setTab} />
      {tab === 'device' ? <div className="-mt-5"><ScopeNote kind="device" /></div>
        : activeUser && !activeUser.is_admin && <div className="-mt-5"><ScopeNote kind="profile" name={activeUser.username} /></div>}

      {!readOnly && <>
      {tab === 'sync' && <>
      <Card>
        <CardHeader>
          <CardTitle>Google Sheets sync{activeUser ? ` — ${activeUser.username}` : ''}</CardTitle>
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
            <ToggleGroupItem value="desc" className="px-2.5 text-xs">Newest First</ToggleGroupItem>
            <ToggleGroupItem value="asc" className="px-2.5 text-xs">Oldest First</ToggleGroupItem>
          </ToggleGroup>
          <Button size="sm" variant="outline" disabled={compactSheet.isPending} onClick={() => compactSheet.mutate()}>
            {compactSheet.isPending ? 'Cleaning up…' : 'Clean Up & Sort Sheet Now'}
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
            <ToggleGroupItem value="desc" className="px-2.5 text-xs">Newest First</ToggleGroupItem>
            <ToggleGroupItem value="asc" className="px-2.5 text-xs">Oldest First</ToggleGroupItem>
          </ToggleGroup>
          <Button size="sm" variant="outline" disabled={reorderTabs.isPending} onClick={() => reorderTabs.mutate()}>
            {reorderTabs.isPending ? 'Reordering…' : 'Reorder Tabs Now'}
          </Button>
          <span className="w-full text-xs text-muted-foreground">
            Keeps the tab bar as Transactions, Dashboard, Yearly Summary, Monthly Breakdown, Weekly Summary, then
            the tabs of this month and of each year in the order above - a new month is otherwise just appended
            wherever the tab bar happens to end. Runs on every sync too.
          </span>
          {reorderTabsMessage && <span className="w-full text-xs text-muted-foreground">{reorderTabsMessage}</span>}
        </CardContent>
      </Card>
      </>}
      </>}

      {/* On the phone this is the same setup, mirrored from the Sheet, to look at:
          the fieldset turns every control off natively and hides buttons and add-forms. */}
      <fieldset disabled={readOnly} className="contents [&:disabled_button:not([role],[data-state-label])]:hidden [&:disabled_[data-add-form]]:hidden">
      {tab === 'budgets' && <>
      <Card>
        <CardHeader>
          <CardTitle>Net Savings Goal</CardTitle>
          <CardDescription>A monthly target on overall Net Savings (Income minus true Expenses) - separate from per-category budgets.</CardDescription>
        </CardHeader>
        <CardContent className="flex flex-wrap items-center gap-2.5">
          <Input type="number" step="0.01" min="0" placeholder="e.g. 30000" className="w-36"
            value={goalInput} onChange={(e) => setGoalInput(e.target.value)} />
          <Button size="sm" onClick={() => {
            const v = parseFloat(goalInput);
            if (!v || v <= 0) { alert('Enter a goal amount greater than 0'); return; }
            saveSavingsGoal.mutate(v);
          }}>Save</Button>
          {savingsGoal.data?.goal_amount ? (
            <Button size="sm" variant="outline" onClick={() => clearSavingsGoal.mutate()}>Clear</Button>
          ) : null}
          <span className="text-xs text-muted-foreground">
            {savingsGoal.data?.goal_amount ? `Current goal: ${fmtMoney(savingsGoal.data.goal_amount)} / month` : 'No goal set'}
          </span>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Budgets</CardTitle>
          <CardDescription>A monthly goal per category: its envelope. The Dashboard shows what's left in each and warns you when a category crosses 90% of its goal.</CardDescription>
          {budgets.data && (budgetBase ? (
            <p className="pt-1 text-sm">
              Monthly budget <span className="font-semibold tabular-nums">{fmtMoney(budgetBase)}</span>
              <span className="text-muted-foreground">
                {' '}- the median income of your last {budgets.data.base!.months.length} months
                (average {fmtMoney(budgets.data.base!.average)}). Goals are a percent of it, so they follow your income.
                {' '}Planned: <span className="tabular-nums">{fmtPct(plannedTotal / budgetBase)}</span>
                {' '}({fmtMoney(plannedTotal)}), not planned: <span className="tabular-nums">{fmtMoney(budgetBase - plannedTotal)}</span>.
              </span>
              {!readOnly && <span className="ml-2 inline-block align-middle"><EnvelopeSets /></span>}
            </p>
          ) : null)}
          {budgets.data && budgetBase && !readOnly && (
            <div className="flex items-center gap-2 pt-1 text-sm text-muted-foreground">
              <span id="goal-unit">Type goals as</span>
              <div className="flex gap-1 rounded-md bg-muted p-0.5" role="group" aria-labelledby="goal-unit">
                {(['percent', 'money'] as const).map((u) => (
                  <button key={u} type="button" aria-pressed={goalUnit === u} onClick={() => switchUnit(u)}
                    className={`rounded px-2.5 py-0.5 text-xs ${goalUnit === u ? 'bg-background font-medium text-foreground shadow-sm' : ''}`}>
                    {u === 'percent' ? '% of budget' : 'Amount'}
                  </button>
                ))}
              </div>
              <span>{goalUnit === 'money' ? 'Saved as its percent of the budget, so it follows your income.' : ''}
                {' '}The lock on a row fixes its amount instead (rent, a SIP).</span>
            </div>
          )}
          {plannedTotal > 0 && <GoalSplit parts={split} ofBudget={!!budgetBase} />}
          {budgets.data && !budgetBase && (
            <p className="pt-1 text-sm text-muted-foreground">
              There's no monthly budget yet: it needs income in 3 of the last 6 months. Set goals as amounts for now;
              they become percents of the budget once there is one.
            </p>
          )}
          {suggestedFor.size > 0 && (
            <div className="flex flex-wrap items-center gap-2 pt-1 text-sm text-muted-foreground">
              <span>"From your history" is your typical month of the last {suggestions.data?.[0]?.months ?? 6}, rounded up.</span>
              {emptyWithSuggestion.length > 0 && (
                <Button size="sm" variant="outline" onClick={() => setBudgetInputs((old) => ({
                  ...old, ...Object.fromEntries(emptyWithSuggestion.map((c) => [c, suggestionText(suggestedFor.get(c)!.suggested)])),
                }))}>Fill the {emptyWithSuggestion.length} without a goal</Button>
              )}
            </div>
          )}
        </CardHeader>
        <CardContent className="px-0">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead className="pl-6">Category</TableHead>
                <TableHead title="Essential or discretionary spending (also on Categories & KPIs), or money kept">Kind</TableHead>
                {suggestedFor.size > 0 && <TableHead className="text-right">From your history</TableHead>}
                <TableHead className="text-right">{!budgetBase ? 'Monthly Goal' : goalUnit === 'money' ? 'Monthly Goal (amount)' : 'Monthly Goal (% of budget)'}</TableHead><TableHead className="pr-6"><span className="sr-only">Actions</span></TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {categories.data?.filter((c) => !c.is_income && !c.is_transfer).map((c) => {
                const goal = goalByCategory[c.name];
                const inputValue = budgetInputs[c.name] ?? goalText(c.name);
                const typed = parseFloat(inputValue);
                const fixed = isFixed(c.name);
                const unit: GoalUnit = fixed ? 'money' : goalUnit;
                return (
                  <TableRow key={c.id}>
                    <TableCell className="pl-6">
                      <span className="mr-1.5 inline-block size-2.5 rounded-full align-middle ring-1 ring-border" style={{ background: c.color_hex }} /> {c.name}
                    </TableCell>
                    <TableCell className="text-sm">
                      {goalKind(c) === 'kept' ? (
                        <span className="text-muted-foreground">{categoryGroups.data?.find((g) => g.id === c.group_id)?.name ?? 'Kept'}</span>
                      ) : readOnly ? (
                        <span className={KIND_TEXT[goalKind(c)]}>{KIND_LABEL[goalKind(c)]}</span>
                      ) : (
                        <button type="button" className={`underline decoration-dotted underline-offset-2 ${KIND_TEXT[goalKind(c)]}`}
                          title="Click to flip: essential or discretionary spending"
                          aria-label={`${c.name}: ${KIND_LABEL[goalKind(c)]}, click to make it ${c.is_essential ? 'discretionary' : 'essential'}`}
                          disabled={setCategoryEssential.isPending}
                          onClick={() => setCategoryEssential.mutate({ id: c.id, isEssential: !c.is_essential })}>
                          {KIND_LABEL[goalKind(c)]}
                        </button>
                      )}
                    </TableCell>
                    {suggestedFor.size > 0 && (
                      <TableCell className="text-right text-sm text-muted-foreground">
                        {suggestedFor.has(c.name) ? (
                          <button type="button" className="tabular-nums underline decoration-dotted underline-offset-2 hover:text-foreground"
                            title={`Typical month ${fmtMoney(suggestedFor.get(c.name)!.typical)}, with spending in ${suggestedFor.get(c.name)!.months_with_spending} of the last ${suggestedFor.get(c.name)!.months}. Click to use it, then Save.`}
                            onClick={() => setBudgetInputs({ ...budgetInputs, [c.name]: suggestionText(suggestedFor.get(c.name)!.suggested) })}>
                            {fmtMoney(suggestedFor.get(c.name)!.suggested)}
                          </button>
                        ) : '–'}
                      </TableCell>
                    )}
                    <TableCell className="text-right">
                      <div className="flex items-center justify-end gap-2">
                        {budgetBase && typed > 0 && (
                          <span className="text-xs text-muted-foreground tabular-nums">
                            {unit === 'money' ? fmtPct(typed / budgetBase) : fmtMoney(budgetBase * typed / 100)}
                          </span>
                        )}
                        {!readOnly && (
                          <button type="button" aria-pressed={fixed}
                            aria-label={fixed ? `${c.name}: a fixed amount, click to make it follow your income` : `${c.name}: follows your income, click to fix the amount`}
                            title={fixed ? 'Fixed amount: stays the same whatever your income. Click to make it follow your income.'
                              : 'Follows your income. Click to fix the amount (rent, a SIP), then Save.'}
                            className={`rounded p-1 ${fixed ? 'text-foreground' : 'text-muted-foreground/60 hover:text-foreground'}`}
                            onClick={() => {
                              const to = !fixed;
                              const text = budgetInputs[c.name] ?? goalText(c.name);
                              const now = to ? 'money' : goalUnit;
                              setBudgetInputs({ ...budgetInputs, [c.name]: budgetBase && unit !== now ? convertTyped(text, now, budgetBase) : text });
                              setFixedRows({ ...fixedRows, [c.name]: to });
                            }}>
                            {fixed ? <Lock className="size-3.5" /> : <LockOpen className="size-3.5" />}
                          </button>
                        )}
                        {readOnly && fixed && <Lock className="size-3.5 text-muted-foreground" aria-label="A fixed amount" />}
                        <Input type="number" step={budgetBase && unit === 'percent' ? '0.5' : budgetBase ? '1' : '0.01'} min="0"
                          max={!budgetBase || fixed ? undefined : unit === 'money' ? String(budgetBase) : '100'}
                          className="w-24 text-right" placeholder="No goal" value={inputValue}
                          aria-label={budgetBase && unit === 'percent' ? `${c.name} goal, percent of the monthly budget` : `${c.name} goal amount`}
                          onChange={(e) => setBudgetInputs({ ...budgetInputs, [c.name]: e.target.value })} />
                        {budgetBase && <span className="w-3 text-sm text-muted-foreground" aria-hidden="true">{unit === 'percent' ? '%' : ''}</span>}
                      </div>
                    </TableCell>
                    <TableCell className="pr-6">
                      <div className="flex justify-end gap-1.5">
                        <Button size="sm" variant="outline" onClick={() => {
                          if (fixed) {
                            if (!(typed > 0)) { alert('Enter an amount above 0'); return; }
                            saveBudget.mutate({ category: c.name, value: typed, fixed: true });
                            return;
                          }
                          if (budgetBase) {
                            const got = goalPercent(typed, goalUnit, budgetBase);
                            if ('error' in got) { alert(got.error); return; }
                            saveBudget.mutate({ category: c.name, value: got.percent });
                            return;
                          }
                          if (!typed || typed <= 0) { alert('Enter a goal amount greater than 0'); return; }
                          saveBudget.mutate({ category: c.name, value: typed });
                        }}>Save</Button>
                        {goal ? <Button size="sm" variant="ghost" onClick={() => clearBudget.mutate(c.name)}>Clear</Button> : null}
                      </div>
                    </TableCell>
                  </TableRow>
                );
              })}
            </TableBody>
          </Table>
        </CardContent>
      </Card>
      </>}

      {tab === 'categories' && <>
      <Card>
        <CardHeader>
          <CardTitle>Categories</CardTitle>
          <CardDescription>
            "Essential" vs "Discretionary" is just your own label for the essential/discretionary split shown on the
            Dashboard - click it to flip a category. It has no effect on any total or KPI by itself. The group picker
            next to it does: it decides which dashboard bucket (Expenses, Savings, Investments, EMI, …) the
            category's money counts toward. To track a new kind of investment such as an FD, add it as a category
            here and pick Investments.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="flex flex-wrap gap-2">
            {categories.data?.map((c) => (
              <Badge key={c.id} variant="outline" className="gap-1.5 py-1 pl-1 pr-2 text-xs">
                <ColorSwatchInput
                  size="sm"
                  value={c.color_hex}
                  title={`${c.name} color`}
                  onChange={(color) => updateCategoryColor.mutate({ id: c.id, name: c.name, color })}
                />
                {c.name}
                {c.is_transfer && (
                  <span className="text-muted-foreground" title="Set by Mark as transfer on the Transactions page. In no total, so it has no group.">
                    built in, in no total
                  </span>
                )}
                {!c.is_income && !c.is_transfer && (
                  <button
                    type="button" data-state-label
                    className={c.is_essential ? 'text-emerald-700 dark:text-emerald-400' : 'text-muted-foreground'}
                    title="Click to toggle essential / discretionary"
                    onClick={() => setCategoryEssential.mutate({ id: c.id, isEssential: !c.is_essential })}
                  >
                    {c.is_essential ? 'Essential' : 'Discretionary'}
                  </button>
                )}
                {!c.is_income && !c.is_transfer && (
                  <select
                    aria-label={`${c.name} group`}
                    title="Which group (dashboard bucket) this category's money counts toward"
                    value={categoryGroups.data?.find((g) => g.id === c.group_id)?.key ?? ''}
                    onChange={(e) => setCategoryGroup.mutate({ id: c.id, groupKey: e.target.value })}
                    className="rounded border-0 bg-transparent py-0 pl-0.5 pr-1 text-xs text-muted-foreground hover:text-foreground focus:ring-1"
                  >
                    {categoryGroups.data?.map((g) => <option key={g.key} value={g.key}>{g.name}</option>)}
                  </select>
                )}
                {!c.is_transfer && <button
                  className="ml-0.5 text-muted-foreground hover:text-destructive"
                  onClick={async () => {
                    if (await confirm("Deactivate this category? Historical transactions keep it, but it won't be selectable for new ones.")) {
                      deactivateCategory.mutate(c.id);
                    }
                  }}
                >
                  <X className="size-3" />
                </button>}
              </Badge>
            ))}
          </div>
          <div data-add-form className="flex flex-wrap items-center gap-2.5">
            <Input type="text" placeholder="New category name" value={newCatName} onChange={(e) => setNewCatName(e.target.value)} className="w-48" />
            <ColorSwatchInput value={newCatColor} onChange={setNewCatColor} title="New category color" />
            <Button size="sm" disabled={!newCatName.trim()} onClick={() => addCategory.mutate()}>Add Category</Button>
          </div>
        </CardContent>
      </Card>

      <CategoryGroupsCard />

      <RenameRulesCard />

      <CustomKpisCard />
      </>}

      {tab === 'appearance' && <>
      {!readOnly && currency.data &&
      <Card>
        <CardHeader>
          <CardTitle>Currency</CardTitle>
          <CardDescription>
            The symbol for every amount{activeUser ? ` in ${activeUser.username}` : ''}. Amounts aren't
            converted: 500 stays 500. The report tabs in Google Sheets and the phone follow with their next sync.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <select
            aria-label="Currency" value={currency.data.code} disabled={setCurrency.isPending}
            onChange={(e) => setCurrency.mutate(e.target.value)}
            className="h-9 rounded-md border bg-background px-2 text-sm"
          >
            {currency.data.options.map((c) => (
              <option key={c.code} value={c.code}>{c.name} ({c.symbol === c.code ? c.code : `${c.symbol}, ${c.code}`})</option>
            ))}
          </select>
          {setCurrency.isError && <p className="mt-2 text-sm text-destructive">{(setCurrency.error as Error).message}</p>}
        </CardContent>
      </Card>
      }

      {!readOnly && 
      <Card>
        <CardHeader>
          <CardTitle>Chart Colors</CardTitle>
          <CardDescription>Colors used for Income/Expenses/Net Savings/Goal/Investments/Savings across the Dashboard and Compare charts.</CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="flex flex-wrap gap-4">
            {([
              ['income', 'Income'], ['expenses', 'Expenses'], ['net', 'Net Savings'],
              ['goal', 'Goal'], ['sip', 'Investments'], ['cash_savings', 'Savings'],
            ] as [keyof ChartPalette, string][]).map(([key, label]) => (
              <label key={key} className="flex items-center gap-2 text-sm">
                <ColorSwatchInput
                  value={palette.data?.[key] ?? '#898781'}
                  onChange={(color) => setPalette.mutate({ [key]: color } as Partial<ChartPalette>)}
                  title={`${label} color`}
                />
                {label}
              </label>
            ))}
          </div>
          <Button size="sm" variant="outline" onClick={() => resetPalette.mutate()}>Reset to defaults</Button>
        </CardContent>
      </Card>
      }
      </>}

      {tab === 'accounts' && <>
      <Card>
        <CardHeader>
          <CardTitle>Bank accounts</CardTitle>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="flex flex-wrap gap-2">
            {accounts.data?.map((a) => (
              <Badge key={a.id} variant="outline" className="gap-1.5 py-1 pl-2.5 pr-2 text-xs">
                {a.name}
                <button
                  className="ml-0.5 text-muted-foreground hover:text-destructive"
                  onClick={async () => { if (await confirm('Deactivate this account?')) deactivateAccount.mutate(a.id); }}
                >
                  <X className="size-3" />
                </button>
              </Badge>
            ))}
          </div>
          <div data-add-form className="flex flex-wrap items-center gap-2.5">
            <Input type="text" placeholder="New account name" value={newAcctName} onChange={(e) => setNewAcctName(e.target.value)} className="w-48" />
            <Button size="sm" disabled={!newAcctName.trim()} onClick={() => addAccount.mutate()}>Add Account</Button>
          </div>
        </CardContent>
      </Card>
      </>}
      </fieldset>

      {tab === 'accounts' && <>
      {!readOnly && <BalancesSettings />}
      {!readOnly && <DebtsSettings />}
      </>}

      {!readOnly && <>
      {tab === 'data' && <>
      <Card>
        <CardHeader>
          <CardTitle>Export / import{activeUser ? ` — ${activeUser.username}` : ''}</CardTitle>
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
      </>}
      </>}

      {tab === 'device' && <>
      <Card>
        <CardHeader>
          <CardTitle>Number style</CardTitle>
          <CardDescription>How large amounts are written. Charts use the same: L and Cr, or M and B.</CardDescription>
        </CardHeader>
        <CardContent className="flex flex-wrap gap-2">
          {NUMBER_STYLES.map(({ value, label, example }) => (
            <Button
              key={value} variant="outline" size="sm" aria-pressed={numberStyle() === value} onClick={() => setNumberStyle(value)}
              className="aria-pressed:bg-accent aria-pressed:font-semibold aria-pressed:text-accent-foreground dark:aria-pressed:bg-accent"
            >
              {label}{example && <span className="font-normal text-muted-foreground">{example}</span>}
            </Button>
          ))}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Years in charts</CardTitle>
          <CardDescription>Count years January to December, or as financial years (April to March). The same switch is on the charts.</CardDescription>
        </CardHeader>
        <CardContent className="flex flex-wrap gap-2">
          {([[false, 'Calendar year'], [true, 'Financial year']] as const).map(([value, label]) => (
            <Button
              key={label} variant="outline" size="sm" aria-pressed={fy === value} onClick={() => setFinancialYear(value)}
              className="aria-pressed:bg-accent aria-pressed:font-semibold aria-pressed:text-accent-foreground dark:aria-pressed:bg-accent"
            >{label}</Button>
          ))}
        </CardContent>
      </Card>
      {has('usage') && <MostUsedPages />}
      </>}

      {confirmDialog}
    </div>
  );
}

const KIND_LABEL: Record<GoalKind, string> = { essential: 'Essential', discretionary: 'Discretionary', kept: 'Saved & invested' };
const KIND_TEXT: Record<GoalKind, string> = {
  essential: 'text-emerald-700 dark:text-emerald-400', discretionary: 'text-amber-700 dark:text-amber-400', kept: 'text-sky-700 dark:text-sky-400',
};
const KIND_BAR: Record<GoalKind, string> = { essential: 'bg-emerald-600', discretionary: 'bg-amber-500', kept: 'bg-sky-600' };

/** The goals added up: essential and discretionary spending, and money kept,
 *  each as a part of the monthly budget (or of what is planned, without one). */
function GoalSplit({ parts, ofBudget }: { parts: { kind: GoalKind; amount: number; share: number }[]; ofBudget: boolean }) {
  const shown = parts.filter((p) => p.amount > 0);
  return (
    <div className="space-y-1.5 pt-2" aria-label="Goals by kind">
      <div className="flex h-2 w-full max-w-xl gap-0.5 overflow-hidden rounded-full bg-muted" aria-hidden="true">
        {shown.map((p) => <span key={p.kind} className={KIND_BAR[p.kind]} style={{ width: `${Math.min(p.share, 1) * 100}%` }} />)}
      </div>
      <ul className="flex flex-wrap gap-x-4 gap-y-1 text-sm">
        {parts.map((p) => (
          <li key={p.kind} className="flex items-center gap-1.5">
            <span className={`inline-block size-2 rounded-full ${KIND_BAR[p.kind]}`} aria-hidden="true" />
            <span>{KIND_LABEL[p.kind]}</span>
            <span className="font-medium tabular-nums">{fmtPct(p.share)}</span>
            <span className="text-muted-foreground tabular-nums">({fmtMoney(p.amount)})</span>
          </li>
        ))}
        <li className="text-muted-foreground">{ofBudget ? 'of the monthly budget' : 'of what is planned'}</li>
      </ul>
    </div>
  );
}
