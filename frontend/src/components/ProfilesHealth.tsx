import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { Link } from 'react-router-dom';
import { Check, Loader2, MoreHorizontal, Pencil, Plus, RotateCcw, SquareArrowOutUpRight, Table2, Trash2, X } from 'lucide-react';
import { api } from '../lib/api';
import { fmtWhen } from '../lib/format';
import { handOver, openInNewTabUrl } from '../lib/tabProfile';
import type { AccountTenant, KeyOwner, PhoneInbox, ProfileSync } from '../lib/types';
import { useConfirmDialog } from '../lib/useConfirmDialog';
import { describe } from '../lib/accountSync';
import { AddProfileDialog } from './AddProfileDialog';
import { ProfileColorPicker } from './ProfileColorPicker';
import { TagsEditor } from './TagsEditor';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover';
import { cn } from '@/lib/utils';

const GOOD = 'text-emerald-700 dark:text-emerald-400';
const WAIT = 'text-amber-700 dark:text-amber-400';
type Cell = { text: string; tone: string; fix?: { label: string; to: string; open: string } };

/** Sheet: linked, or what's missing. A fix opens the tab that sets it. */
function sheetCell(row: ProfileSync | undefined, profile: string): Cell {
  if (!row) return { text: '…', tone: 'text-muted-foreground' };
  if (row.spreadsheet_id) return { text: '✓ Linked', tone: GOOD };
  if (!row.keys.writer && row.google === 'signin') return { text: 'Not signed in', tone: WAIT, fix: { label: 'Sign in', to: '#google-keys', open: '' } };
  if (!row.keys.writer) return { text: 'No writer key', tone: WAIT, fix: { label: 'Keys', to: '#google-keys', open: '' } };
  return { text: '✗ No Sheet', tone: 'text-destructive', fix: { label: 'Add', to: '/settings?tab=sync', open: profile } };
}

function keysCell(row: ProfileSync | undefined): Cell {
  if (!row) return { text: '…', tone: 'text-muted-foreground' };
  const keys = row.keys;
  if (row.google === 'signin') {
    // The sign-in writes; the view-only key, if set, is only for the phone.
    if (!keys.writer) return { text: 'Sign in with Google', tone: WAIT };
    return { text: `✓ Signed in with Google${keys.reader ? ', phone key' : ''}`, tone: GOOD };
  }
  const word = (k: KeyOwner) => (k === 'account' ? "account's" : k === 'own' ? 'own' : 'none');
  if (keys.writer === keys.reader) return { text: keys.writer ? `✓ ${word(keys.writer)}` : 'None', tone: keys.writer ? GOOD : WAIT };
  return { text: `Writer ${word(keys.writer)}, reader ${word(keys.reader)}`, tone: keys.writer && keys.reader ? GOOD : WAIT };
}

function phoneCell(phone: PhoneInbox | undefined, profile: string, reader: KeyOwner | undefined, signin = false): Cell {
  if (!phone?.phone) return { text: '—', tone: 'text-muted-foreground' };
  if (!phone.on_phone) return { text: 'Account not on it', tone: 'text-muted-foreground' };
  if (phone.not_on_phone.includes(profile)) return { text: 'Not yet: connect the phone', tone: WAIT };
  if (!reader) return { text: signin ? 'Sign in on the phone' : 'No reader key', tone: WAIT };
  return { text: '✓ On the phone', tone: GOOD };
}

/** Account settings > Profiles: every profile of the account on one screen,
 *  with what each one is missing and a way to fix it. */
export function ProfilesHealth({ account, tenants, colorOf, tagsOf, phone, keyEmails }: {
  account: string;
  tenants: AccountTenant[];
  colorOf: (name: string) => string;
  tagsOf: (name: string) => string[];
  phone: PhoneInbox | undefined;
  keyEmails: { writer: string | null; reader: string | null };
}) {
  const queryClient = useQueryClient();
  const refresh = () => { for (const key of ['users', 'userStats', 'accountMe', 'accountSync']) queryClient.invalidateQueries({ queryKey: [key] }); };
  const sync = useQuery({ queryKey: ['accountSync'], queryFn: api.accountSync, refetchInterval: 15_000 });
  const trash = useQuery({ queryKey: ['profileTrash'], queryFn: api.trashedProfiles });
  const rowOf = (name: string) => sync.data?.find((r) => r.name === name);
  const [adding, setAdding] = useState(false);
  const { confirm, dialog } = useConfirmDialog();

  const [renaming, setRenaming] = useState<string | null>(null);
  const [renameValue, setRenameValue] = useState('');
  const rename = useMutation({
    mutationFn: ({ username, newUsername }: { username: string; newUsername: string }) => api.renameUser(username, newUsername),
    onSuccess: () => { refresh(); setRenaming(null); },
  });
  function submitRename(username: string) {
    const next = renameValue.trim();
    if (!next || next === username) return setRenaming(null);
    rename.mutate({ username, newUsername: next });
  }

  const toTrash = useMutation({
    mutationFn: api.trashProfile,
    onSuccess: (d) => { queryClient.setQueryData(['profileTrash'], d); refresh(); },
  });
  const restore = useMutation({
    mutationFn: api.restoreProfile,
    onSuccess: (d) => { queryClient.setQueryData(['profileTrash'], d); refresh(); },
  });
  async function askTrash(profile: string) {
    const yes = await confirm(
      `It disappears from the switcher, All profiles, syncing and the phone. Its data and Sheet are kept: restore it below at any time.`,
      { title: `Move ${profile} to the trash?`, confirmLabel: 'Move to trash' },
    );
    if (yes) toTrash.mutate(profile);
  }

  // Fixing another profile's Sheet means opening it: in this tab, on the tab that sets it.
  async function fix(cell: Cell) {
    if (!cell.fix) return;
    if (cell.fix.to.startsWith('#')) { document.querySelector(cell.fix.to)?.scrollIntoView({ behavior: 'smooth' }); return; }
    const active = tenants.find((t) => t.is_active)?.username;
    if (cell.fix.open && cell.fix.open !== active) await api.activateUser(cell.fix.open);
    window.location.href = cell.fix.to;
  }

  const CellView = ({ cell, label }: { cell: Cell; label: string }) => (
    <span className={cn('text-xs', cell.tone)}>
      <span className="sr-only">{label}: </span>{cell.text}
      {cell.fix && <button type="button" className="ml-1.5 underline" onClick={() => fix(cell)}>{cell.fix.label}</button>}
    </span>
  );

  return (
    <Card>
      <CardHeader className="flex flex-row flex-wrap items-start justify-between gap-2">
        <div>
          <CardTitle>Profiles <span className="text-sm font-normal text-muted-foreground">· {tenants.length} in {account}</span></CardTitle>
          <CardDescription>Each profile's Sheet, sync, keys and phone. Click a colour or the tags to change them.</CardDescription>
        </div>
        <Button size="sm" onClick={() => setAdding(true)}><Plus className="size-4" />Add a profile</Button>
      </CardHeader>
      <CardContent className="flex flex-col gap-2">
        <div className="relative min-w-0 overflow-x-auto" tabIndex={0} role="region" aria-label="Profiles">
          <table className="w-full min-w-[760px] border-separate border-spacing-y-1.5 text-sm">
            <thead>
              <tr className="text-left text-[11px] text-muted-foreground">
                <th className="px-3 font-normal">Profile</th><th className="font-normal">Sheet</th><th className="font-normal">Sync</th>
                <th className="font-normal">Keys</th><th className="font-normal">Phone</th><th><span className="sr-only">Actions</span></th>
              </tr>
            </thead>
            <tbody>
              {tenants.map((t) => {
                const row = rowOf(t.username);
                const state = row ? describe(row) : null;
                return (
                  <tr key={t.username} className="[&>td]:border-y [&>td]:py-2 [&>td:first-child]:rounded-l-md [&>td:first-child]:border-l [&>td:last-child]:rounded-r-md [&>td:last-child]:border-r">
                    <td className="px-3">
                      {renaming === t.username ? (
                        <div className="flex items-center gap-1">
                          <Input autoFocus value={renameValue} className="h-7 w-40" disabled={rename.isPending} aria-label={`New name for ${t.username}`}
                            onChange={(e) => setRenameValue(e.target.value)}
                            onKeyDown={(e) => { if (e.key === 'Enter') submitRename(t.username); if (e.key === 'Escape') setRenaming(null); }} />
                          <Button variant="ghost" size="icon" className="size-7" disabled={rename.isPending} onClick={() => submitRename(t.username)} aria-label="Save new name">
                            {rename.isPending ? <Loader2 className="size-3.5 animate-spin" /> : <Check className="size-3.5" />}
                          </Button>
                          <Button variant="ghost" size="icon" className="size-7" disabled={rename.isPending} onClick={() => setRenaming(null)} aria-label="Cancel rename">
                            <X className="size-3.5" />
                          </Button>
                        </div>
                      ) : (
                        <span className="flex flex-wrap items-center gap-2 font-medium">
                          <ProfileColorPicker profile={t.username} picked={t.color} shown={colorOf(t.username)} />
                          {t.username}
                          {t.is_active && <Badge variant="secondary">open</Badge>}
                          <TagsEditor profile={t.username} tags={tagsOf(t.username)} />
                        </span>
                      )}
                    </td>
                    <td><CellView cell={sheetCell(row, t.username)} label="Sheet" /></td>
                    <td>
                      {state && (
                        <span className={cn('text-xs', state.tone)} title={row?.error || undefined}>
                          {row?.state === 'not_configured' ? '—' : state.text}
                          {row?.synced_at && row.state !== 'not_configured' && !state.text.startsWith('Synced') && (
                            <span className="text-muted-foreground"> · last {fmtWhen(row.synced_at)}</span>
                          )}
                        </span>
                      )}
                    </td>
                    <td><CellView cell={keysCell(row)} label="Keys" /></td>
                    <td><CellView cell={phoneCell(phone, t.username, row?.keys.reader, row?.google === 'signin')} label="Phone" /></td>
                    <td className="pr-2 text-right">
                      <Popover>
                        <PopoverTrigger asChild>
                          <Button variant="ghost" size="icon" className="size-7 text-muted-foreground" aria-label={`More for ${t.username}`}>
                            <MoreHorizontal className="size-4" />
                          </Button>
                        </PopoverTrigger>
                        <PopoverContent align="end" className="flex w-52 flex-col p-1 text-sm">
                          <button type="button" className="flex items-center gap-2 rounded px-2 py-1.5 text-left hover:bg-accent"
                            onClick={() => { setRenaming(t.username); setRenameValue(t.username); rename.reset(); }}>
                            <Pencil className="size-3.5" />Rename
                          </button>
                          {!t.is_active && (
                            <a href={openInNewTabUrl(t.username)} target="_blank" rel="noopener"
                              onClick={(e) => handOver(e.currentTarget)} onAuxClick={(e) => handOver(e.currentTarget)}
                              className="flex items-center gap-2 rounded px-2 py-1.5 hover:bg-accent">
                              <SquareArrowOutUpRight className="size-3.5" />Open in a new tab
                            </a>
                          )}
                          {row?.spreadsheet_id && (
                            <a href={`https://docs.google.com/spreadsheets/d/${row.spreadsheet_id}`} target="_blank" rel="noopener noreferrer"
                              className="flex items-center gap-2 rounded px-2 py-1.5 hover:bg-accent">
                              <Table2 className="size-3.5" />Open its Sheet
                            </a>
                          )}
                          <button type="button" disabled={t.is_active}
                            title={t.is_active ? 'Switch to another profile first' : undefined}
                            className="flex items-center gap-2 rounded px-2 py-1.5 text-left text-destructive hover:bg-accent disabled:opacity-50"
                            onClick={() => askTrash(t.username)}>
                            <Trash2 className="size-3.5" />Move to trash
                          </button>
                        </PopoverContent>
                      </Popover>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        {(rename.error ?? toTrash.error ?? restore.error) && (
          <p className="text-xs text-destructive">{((rename.error ?? toTrash.error ?? restore.error) as Error).message}</p>
        )}
        {(trash.data?.length ?? 0) > 0 && (
          <div className="mt-2 rounded-md border border-dashed p-3">
            <div className="mb-1.5 text-xs font-medium text-muted-foreground">In the trash</div>
            {trash.data!.map((p) => (
              <div key={p.name} className="flex items-center gap-3 py-1 text-sm">
                <span>{p.name}</span>
                <span className="text-xs text-muted-foreground">since {fmtWhen(p.trashed_at)}</span>
                <Button size="sm" variant="outline" className="ml-auto h-7" disabled={restore.isPending} onClick={() => restore.mutate(p.name)}>
                  <RotateCcw className="size-3.5" />Restore
                </Button>
              </div>
            ))}
            <p className="mt-1 text-[11px] text-muted-foreground">Kept, with their data and Sheets, until restored.</p>
          </div>
        )}
        <p className="text-[11px] text-muted-foreground">
          A profile's own settings (budgets, categories, its Sheet) are in <Link className="underline" to="/settings">Settings</Link> while it's open.
        </p>
      </CardContent>
      <AddProfileDialog account={account} open={adding} onOpenChange={setAdding} keyEmails={keyEmails} />
      {dialog}
    </Card>
  );
}
