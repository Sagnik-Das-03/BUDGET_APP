import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect, useRef, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { Check, Loader2, Pencil, Plus, Tag, Trash2, X } from 'lucide-react';
import { api } from '../lib/api';
import { fmtMoney, numberStyle, setNumberStyle, sheetUrl, type NumberStyle } from '../lib/format';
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
import { CustomKpisCard } from '@/components/CustomKpisCard';
import { BalancesSettings } from '@/components/BalancesSettings';
import { ProfileColorPicker } from '@/components/ProfileColorPicker';
import { MostUsedPages } from '@/components/MostUsedPages';
import { SETTINGS_TABS, SettingsTabs } from '@/components/SettingsTabs';
import { colorsFor } from '../lib/profileColors';
import { useIsDark } from '@/lib/useIsDark';

// Lets pasting the whole Sheet URL work exactly like pasting the bare ID -
// the ID is always the path segment right after "/d/". Anything that
// doesn't match (already a bare ID, or some other string) passes through
// unchanged rather than being mangled.
function extractSpreadsheetId(input: string): string {
  const match = input.match(/\/spreadsheets\/d\/([a-zA-Z0-9_-]+)/);
  return match ? match[1] : input;
}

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
  const tabs = SETTINGS_TABS.filter((t) => !readOnly || t.onPhone);
  const [params, setParams] = useSearchParams();
  const tab = tabs.find((t) => t.id === params.get('tab'))?.id ?? tabs[0].id;
  const setTab = (id: string) => setParams((p) => { p.set('tab', id); return p; }, { replace: true });

  const activeUser = users.data?.find((u) => u.is_active);
  // Only meaningful once activeUser.account is set - that tenant's own
  // password is dropped/ignored at switch time (see app/api/users.py's
  // activate_user), so this reads whether the ACCOUNT itself has one yet.
  const accountMe = useQuery({
    queryKey: ['accountMe'], queryFn: () => api.accountMe(), retry: false, enabled: !!activeUser?.account,
  });
  const isDark = useIsDark();
  // In All profiles' order (by name), so an automatic colour here is the one shown there.
  const profileColor = colorsFor(
    [...(accountMe.data?.tenants ?? [])].sort((a, b) => a.username.localeCompare(b.username, undefined, { sensitivity: 'base' }))
      .map((t) => ({ name: t.username, color: t.color, color_slot: t.color_slot })), isDark);
  const [currentPassword, setCurrentPassword] = useState('');
  const [newAccountPassword, setNewAccountPassword] = useState('');
  const setPassword = useMutation({
    mutationFn: () => api.setUserPassword(activeUser!.username, newAccountPassword, currentPassword || undefined),
    onSuccess: () => {
      invalidate('users');
      setCurrentPassword('');
      setNewAccountPassword('');
    },
  });
  const [currentAccountPassword, setCurrentAccountPassword] = useState('');
  const [newAccountLoginPassword, setNewAccountLoginPassword] = useState('');
  const setAccountPassword = useMutation({
    mutationFn: () => api.accountSetPassword(activeUser!.account!, newAccountLoginPassword, currentAccountPassword || undefined),
    onSuccess: () => {
      invalidate('accountMe');
      setCurrentAccountPassword('');
      setNewAccountLoginPassword('');
    },
  });

  // Adding/renaming a PROFILE under your own account, and editing the
  // ACTIVE profile's own tags - all self-service, no admin password needed
  // (see app/api/account_login.py's create_tenant and app/api/users.py's
  // rename_user, both gated by the account_session cookie this browser
  // already carries once logged in).
  const [newProfileUsername, setNewProfileUsername] = useState('');
  const addProfile = useMutation({
    mutationFn: () => api.createTenant(activeUser!.account!, newProfileUsername.trim()),
    onSuccess: () => {
      invalidate('users');
      invalidate('userStats');
      invalidate('accountMe');
      setNewProfileUsername('');
    },
  });

  const [renamingProfile, setRenamingProfile] = useState<string | null>(null);
  const [renameProfileValue, setRenameProfileValue] = useState('');
  const renameProfile = useMutation({
    mutationFn: ({ username, newUsername }: { username: string; newUsername: string }) => api.renameUser(username, newUsername),
    onSuccess: () => {
      invalidate('users');
      invalidate('userStats');
      invalidate('accountMe');
      setRenamingProfile(null);
    },
  });
  function startRenameProfile(username: string) {
    setRenamingProfile(username);
    setRenameProfileValue(username);
    renameProfile.reset();
  }
  function submitRenameProfile(username: string) {
    const next = renameProfileValue.trim();
    if (!next || next === username) {
      setRenamingProfile(null);
      return;
    }
    renameProfile.mutate({ username, newUsername: next });
  }

  const [tagsValue, setTagsValue] = useState('');
  const [editingOwnTags, setEditingOwnTags] = useState(false);
  const setOwnTags = useMutation({
    mutationFn: (tags: string[]) => api.setUserTags(activeUser!.username, tags),
    onSuccess: () => {
      invalidate('users');
      setEditingOwnTags(false);
    },
  });
  function startEditOwnTags() {
    setTagsValue((activeUser?.tags ?? []).join(', '));
    setEditingOwnTags(true);
    setOwnTags.reset();
  }
  function submitOwnTags() {
    setOwnTags.mutate(tagsValue.split(',').map((t) => t.trim()).filter(Boolean));
  }

  const [spreadsheetIdInput, setSpreadsheetIdInput] = useState('');
  useEffect(() => {
    setSpreadsheetIdInput(config.data?.google_spreadsheet_id ?? '');
  }, [config.data?.google_spreadsheet_id]);
  const saveSpreadsheetId = useMutation({
    mutationFn: (id: string) => api.setSpreadsheetId(id),
    onSuccess: () => invalidate('syncConfig'),
  });


  const [goalInput, setGoalInput] = useState('');
  useEffect(() => {
    if (savingsGoal.data?.goal_amount) setGoalInput(String(savingsGoal.data.goal_amount));
  }, [savingsGoal.data]);

  const [intervalInput, setIntervalInput] = useState('');
  useEffect(() => {
    if (config.data) setIntervalInput(String(config.data.sync_interval_seconds));
  }, [config.data]);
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
  const saveBudget = useMutation({
    mutationFn: ({ category, amount }: { category: string; amount: number }) => api.setBudget(category, amount),
    onSuccess: () => invalidate('budgets'),
  });
  const clearBudget = useMutation({
    mutationFn: (category: string) => api.clearBudget(category),
    onSuccess: () => invalidate('budgets'),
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
  budgets.data?.filter((b) => !b.period_key).forEach((b) => { goalByCategory[b.category] = b.goal_amount; });
  const suggestedFor = new Map((suggestions.data ?? []).map((s) => [s.category, s] as const));
  // Categories the history has a figure for, with no goal and nothing typed in yet.
  const emptyWithSuggestion = [...suggestedFor.keys()].filter((c) => !goalByCategory[c] && !budgetInputs[c]);

  return (
    <div className="flex flex-col gap-8">
      <h1 className="text-2xl font-bold tracking-tight">Settings</h1>
      {readOnly && (
        <p className="-mt-6 text-sm text-muted-foreground">
          How this profile is set up, live from Google Sheets. Changing it happens in the main app.
        </p>
      )}
      <SettingsTabs tabs={tabs} active={tab} onChange={setTab} />

      {!readOnly && <>
      {tab === 'profile' && <>
      {activeUser?.account ? (
        <Card>
          <CardHeader>
            <CardTitle>Account — {activeUser.account}</CardTitle>
            <CardDescription>
              {accountMe.data?.has_password
                ? `Change the login password for account "${activeUser.account}" - shared by every tenant under it.`
                : `Account "${activeUser.account}" has no password yet - anyone with access to this computer can log into it and switch between all its tenants. Set one to require it.`}
            </CardDescription>
          </CardHeader>
          <CardContent className="flex flex-wrap items-end gap-2.5">
            {accountMe.data?.has_password && (
              <div className="flex flex-col gap-1.5">
                <Label htmlFor="current-account-password">Current password</Label>
                <Input
                  id="current-account-password" type="password" className="w-48"
                  value={currentAccountPassword} onChange={(e) => setCurrentAccountPassword(e.target.value)}
                />
              </div>
            )}
            <div className="flex flex-col gap-1.5">
              <Label htmlFor="new-account-login-password">New password</Label>
              <Input
                id="new-account-login-password" type="password" className="w-48"
                value={newAccountLoginPassword} onChange={(e) => setNewAccountLoginPassword(e.target.value)}
              />
            </div>
            <Button
              disabled={newAccountLoginPassword.length < 4 || setAccountPassword.isPending}
              onClick={() => setAccountPassword.mutate()}
            >
              {accountMe.data?.has_password ? 'Change password' : 'Set password'}
            </Button>
            {setAccountPassword.isSuccess && <span className="text-sm text-green-600">Saved.</span>}
            {setAccountPassword.isError && <span className="text-sm text-destructive">{(setAccountPassword.error as Error).message}</span>}
          </CardContent>
        </Card>
      ) : (
        <Card>
          <CardHeader>
            <CardTitle>Account{activeUser ? ` — ${activeUser.username}` : ''}</CardTitle>
            <CardDescription>
              {activeUser?.has_password
                ? 'Change the password for this profile. You need the current one to set a new one.'
                : 'This profile has no password yet - anyone with access to this computer can switch into it. Set one to require it on switch.'}
            </CardDescription>
          </CardHeader>
          <CardContent className="flex flex-wrap items-end gap-2.5">
            {activeUser?.has_password && (
              <div className="flex flex-col gap-1.5">
                <Label htmlFor="current-password">Current password</Label>
                <Input
                  id="current-password" type="password" className="w-48"
                  value={currentPassword} onChange={(e) => setCurrentPassword(e.target.value)}
                />
              </div>
            )}
            <div className="flex flex-col gap-1.5">
              <Label htmlFor="new-account-password">New password</Label>
              <Input
                id="new-account-password" type="password" className="w-48"
                value={newAccountPassword} onChange={(e) => setNewAccountPassword(e.target.value)}
              />
            </div>
            <Button
              disabled={!activeUser || newAccountPassword.length < 4 || setPassword.isPending}
              onClick={() => setPassword.mutate()}
            >
              {activeUser?.has_password ? 'Change password' : 'Set password'}
            </Button>
            {setPassword.isSuccess && <span className="text-sm text-green-600">Saved.</span>}
            {setPassword.isError && <span className="text-sm text-destructive">{(setPassword.error as Error).message}</span>}
          </CardContent>
        </Card>
      )}

      {activeUser?.account && (
        <Card>
          <CardHeader>
            <CardTitle>My profiles ({activeUser.account})</CardTitle>
            <CardDescription>
              Every profile under your account with its colour on All profiles and in the charts, and this
              one's own tags - organizational labels only, shown in the switcher.
            </CardDescription>
          </CardHeader>
          <CardContent className="flex flex-col gap-4">
            <div className="flex flex-col gap-1.5">
              {(accountMe.data?.tenants ?? []).map((t) => (
                <div key={t.username} className="flex items-center justify-between rounded-md border px-3 py-2">
                  {renamingProfile === t.username ? (
                    <div className="flex items-center gap-1">
                      <Input
                        autoFocus value={renameProfileValue} className="h-7 w-40" disabled={renameProfile.isPending}
                        onChange={(e) => setRenameProfileValue(e.target.value)}
                        onKeyDown={(e) => {
                          if (e.key === 'Enter') submitRenameProfile(t.username);
                          if (e.key === 'Escape') setRenamingProfile(null);
                        }}
                      />
                      <Button
                        variant="ghost" size="icon" className="size-7 text-muted-foreground hover:text-foreground"
                        disabled={renameProfile.isPending} onClick={() => submitRenameProfile(t.username)} aria-label="Save new name"
                      >
                        {renameProfile.isPending ? <Loader2 className="size-3.5 animate-spin" /> : <Check className="size-3.5" />}
                      </Button>
                      <Button
                        variant="ghost" size="icon" className="size-7 text-muted-foreground hover:text-destructive"
                        disabled={renameProfile.isPending} onClick={() => setRenamingProfile(null)} aria-label="Cancel rename"
                      >
                        <X className="size-3.5" />
                      </Button>
                    </div>
                  ) : (
                    <span className="flex items-center gap-2 text-sm font-medium">
                      <ProfileColorPicker profile={t.username} picked={t.color} shown={profileColor(t.username)} />
                      {t.username}
                      {t.is_active && <Badge variant="secondary">active</Badge>}
                    </span>
                  )}
                  {renamingProfile !== t.username && (
                    <Button
                      variant="ghost" size="icon" className="size-7 text-muted-foreground hover:text-foreground"
                      onClick={() => startRenameProfile(t.username)} aria-label={`Rename ${t.username}`}
                    >
                      <Pencil className="size-3.5" />
                    </Button>
                  )}
                </div>
              ))}
              {renameProfile.isError && <p className="text-xs text-destructive">{(renameProfile.error as Error).message}</p>}
            </div>

            <div className="flex items-end gap-2">
              <div className="flex flex-col gap-1.5">
                <Label htmlFor="new-profile-username">Add a profile</Label>
                <Input
                  id="new-profile-username" className="w-48" placeholder="Username"
                  value={newProfileUsername} onChange={(e) => setNewProfileUsername(e.target.value)}
                  onKeyDown={(e) => { if (e.key === 'Enter' && newProfileUsername.trim()) addProfile.mutate(); }}
                />
              </div>
              <Button disabled={!newProfileUsername.trim() || addProfile.isPending} onClick={() => addProfile.mutate()}>
                <Plus className="size-4" />Add
              </Button>
            </div>
            {addProfile.isError && <p className="text-xs text-destructive">{(addProfile.error as Error).message}</p>}

            <div className="border-t pt-4">
              <Label className="mb-1.5 block text-sm">Tags for {activeUser.username}</Label>
              {editingOwnTags ? (
                <div className="flex items-center gap-1">
                  <Input
                    autoFocus value={tagsValue} className="h-7 w-48" disabled={setOwnTags.isPending}
                    placeholder="family, work, ..."
                    onChange={(e) => setTagsValue(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter') submitOwnTags();
                      if (e.key === 'Escape') setEditingOwnTags(false);
                    }}
                  />
                  <Button
                    variant="ghost" size="icon" className="size-7 text-muted-foreground hover:text-foreground"
                    disabled={setOwnTags.isPending} onClick={submitOwnTags} aria-label="Save tags"
                  >
                    {setOwnTags.isPending ? <Loader2 className="size-3.5 animate-spin" /> : <Check className="size-3.5" />}
                  </Button>
                  <Button
                    variant="ghost" size="icon" className="size-7 text-muted-foreground hover:text-destructive"
                    disabled={setOwnTags.isPending} onClick={() => setEditingOwnTags(false)} aria-label="Cancel editing tags"
                  >
                    <X className="size-3.5" />
                  </Button>
                </div>
              ) : (
                <button type="button" className="flex flex-wrap items-center gap-1 text-left" onClick={startEditOwnTags}>
                  {(activeUser.tags.length > 0)
                    ? activeUser.tags.map((t) => (
                      <Badge key={t} variant="outline" className="text-[10px] font-normal text-muted-foreground">{t}</Badge>
                    ))
                    : (
                      <span className="inline-flex items-center gap-1 text-xs text-muted-foreground/60 hover:text-muted-foreground">
                        <Tag className="size-3" /> Add tags
                      </span>
                    )}
                </button>
              )}
              {setOwnTags.isError && <p className="mt-1 text-xs text-destructive">{(setOwnTags.error as Error).message}</p>}
            </div>
          </CardContent>
        </Card>
      )}
      </>}

      {tab === 'sync' && <>
      <Card>
        <CardHeader>
          <CardTitle>Google Sheets sync{activeUser ? ` — ${activeUser.username}` : ''}</CardTitle>
          <CardDescription className="space-y-0.5">
            <div>
              Credentials: {config.data?.credentials_configured
                ? '✓ this profile\'s own writer key'
                : '✗ no writer key: this profile doesn\'t sync — see docs/service_account_setup.md'}
            </div>
            <div>Sync interval: every {config.data?.sync_interval_seconds}s</div>
            <div>
              This is per-profile, not per-account - every profile needs its OWN spreadsheet ID and its
              own keys below, even ones under the same account as this one. There is no default key.
            </div>
          </CardDescription>
        </CardHeader>
        <KeyRow
          label="Writer key" email={config.data?.credentials_client_email ?? null}
          upload={api.uploadCredentials} clear={api.clearCredentials}
          help="This profile's own service account key, with Editor access to its Sheet: the desktop syncs with it."
        />
        <KeyRow
          label="Reader key" email={config.data?.reader_client_email ?? null}
          upload={api.uploadReaderCredentials} clear={api.clearReaderCredentials}
          account={config.data?.account ?? null}
          help="A second service account with Viewer access to this profile's Sheet. The linked phone gets it and reads the Sheet with it."
        />
        {config.data?.phone_list?.configured && (
          <>
            <KeyRow
              label="Phone list writer" email={config.data.phone_list.writer_client_email}
              upload={(json) => api.uploadPhoneListCredentials('writer', json)} clear={() => api.clearPhoneListCredentials('writer')}
              help="For the one Sheet that lists the profiles for the phone (VIEWER_MANIFEST_SPREADSHEET_ID), with Editor access. Used for nothing else."
            />
            <KeyRow
              label="Phone list reader" email={config.data.phone_list.reader_client_email}
              upload={(json) => api.uploadPhoneListCredentials('reader', json)} clear={() => api.clearPhoneListCredentials('reader')}
              help="Viewer access to that Sheet. The linked phone gets it to learn which profiles there are."
            />
          </>
        )}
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
            docs/service_account_setup.md for sharing a sheet with the service account first.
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
          <CardDescription>Set a recurring monthly goal per category. The Dashboard warns you when a category crosses 90% of its goal for the current month.</CardDescription>
          {suggestedFor.size > 0 && (
            <div className="flex flex-wrap items-center gap-2 pt-1 text-sm text-muted-foreground">
              <span>"From your history" is your typical month of the last {suggestions.data?.[0]?.months ?? 6}, rounded up.</span>
              {emptyWithSuggestion.length > 0 && (
                <Button size="sm" variant="outline" onClick={() => setBudgetInputs((old) => ({
                  ...old, ...Object.fromEntries(emptyWithSuggestion.map((c) => [c, String(suggestedFor.get(c)!.suggested)])),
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
                {suggestedFor.size > 0 && <TableHead className="text-right">From your history</TableHead>}
                <TableHead className="text-right">Monthly Goal</TableHead><TableHead className="pr-6"></TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {categories.data?.filter((c) => !c.is_income && !c.is_transfer).map((c) => {
                const goal = goalByCategory[c.name];
                const inputValue = budgetInputs[c.name] ?? (goal ? String(goal) : '');
                return (
                  <TableRow key={c.id}>
                    <TableCell className="pl-6">
                      <span className="mr-1.5 inline-block size-2.5 rounded-full align-middle ring-1 ring-border" style={{ background: c.color_hex }} /> {c.name}
                    </TableCell>
                    {suggestedFor.size > 0 && (
                      <TableCell className="text-right text-sm text-muted-foreground">
                        {suggestedFor.has(c.name) ? (
                          <button type="button" className="tabular-nums underline decoration-dotted underline-offset-2 hover:text-foreground"
                            title={`Typical month ${fmtMoney(suggestedFor.get(c.name)!.typical)}, with spending in ${suggestedFor.get(c.name)!.months_with_spending} of the last ${suggestedFor.get(c.name)!.months}. Click to use it, then Save.`}
                            onClick={() => setBudgetInputs({ ...budgetInputs, [c.name]: String(suggestedFor.get(c.name)!.suggested) })}>
                            {fmtMoney(suggestedFor.get(c.name)!.suggested)}
                          </button>
                        ) : '–'}
                      </TableCell>
                    )}
                    <TableCell className="text-right">
                      <Input type="number" step="0.01" min="0" className="ml-auto w-28 text-right"
                        placeholder="No goal" value={inputValue}
                        onChange={(e) => setBudgetInputs({ ...budgetInputs, [c.name]: e.target.value })} />
                    </TableCell>
                    <TableCell className="pr-6">
                      <div className="flex justify-end gap-1.5">
                        <Button size="sm" variant="outline" onClick={() => {
                          const v = parseFloat(inputValue);
                          if (!v || v <= 0) { alert('Enter a goal amount greater than 0'); return; }
                          saveBudget.mutate({ category: c.name, amount: v });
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
                    className={c.is_essential ? 'text-emerald-600 dark:text-emerald-400' : 'text-muted-foreground'}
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

      <CustomKpisCard />
      </>}

      {tab === 'appearance' && <>
      <Card>
        <CardHeader>
          <CardTitle>Number style</CardTitle>
          <CardDescription>How large amounts are written in this browser. Charts use the same: L and Cr, or M and B.</CardDescription>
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
          <CardTitle>Accounts</CardTitle>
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

      {tab === 'data' && <>
      {has('usage') && <MostUsedPages />}
      </>}

      {confirmDialog}
    </div>
  );
}

/** One Google key: upload a downloaded JSON key file, or remove it. Shows whose it is. */
function KeyRow({ label, email, upload, clear, help, account = null }: {
  label: string;
  email: string | null;
  upload: (json: string, wholeAccount: boolean) => Promise<unknown>;
  clear: () => Promise<unknown>;
  help: string;
  // Offers "use for all my profiles": that account's, never another's.
  account?: string | null;
}) {
  const queryClient = useQueryClient();
  const done = () => queryClient.invalidateQueries({ queryKey: ['syncConfig'] });
  const [wholeAccount, setWholeAccount] = useState(false);
  const save = useMutation({ mutationFn: (json: string) => upload(json, account !== null && wholeAccount), onSuccess: done });
  const also = (save.data as { also?: string[] } | undefined)?.also;
  const remove = useMutation({ mutationFn: clear, onSuccess: done });
  const fileRef = useRef<HTMLInputElement>(null);
  function onFile(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    e.target.value = ''; // allow re-selecting the same file later
    if (!file) return;
    const reader = new FileReader();
    reader.onload = () => save.mutate(String(reader.result));
    reader.readAsText(file);
  }
  return (
    <CardContent className="flex flex-wrap items-center gap-2.5 border-b pb-4">
      <Label className="text-sm">{label}</Label>
      <input ref={fileRef} type="file" accept="application/json,.json" className="hidden" onChange={onFile} />
      <Button variant="outline" size="sm" disabled={save.isPending} onClick={() => fileRef.current?.click()}>
        {save.isPending ? 'Uploading…' : email ? 'Replace…' : 'Choose file…'}
      </Button>
      {email && (
        <Button size="sm" variant="outline" disabled={remove.isPending} onClick={() => remove.mutate()}>Remove</Button>
      )}
      <span className="text-sm text-muted-foreground">
        {email ? <>Using: <span className="font-medium text-foreground">{email}</span></> : 'None'}
      </span>
      {account && (
        <label className="flex w-full items-center gap-2 text-sm">
          <input type="checkbox" checked={wholeAccount} onChange={(e) => setWholeAccount(e.target.checked)} />
          Use for all my profiles in {account} that don't have one yet
        </label>
      )}
      {also && (
        <span className="w-full text-sm text-green-600">
          {also.length ? `Also set for ${also.join(', ')}.` : `No other profile in ${account} needed one.`}
        </span>
      )}
      {save.isError && <span className="w-full text-sm text-destructive">{(save.error as Error).message}</span>}
      <span className="w-full text-xs text-muted-foreground">{help}</span>
    </CardContent>
  );
}
