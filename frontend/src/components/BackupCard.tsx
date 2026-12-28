import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { Link } from 'react-router-dom';
import { CheckCircle2, HardDrive, TriangleAlert } from 'lucide-react';
import { api } from '../lib/api';
import { fmtWhen } from '../lib/format';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { BackupKey } from './BackupKey';

/** On the Admin page: the daily copy of the whole app, every account and profile, on a drive (backend/app/backup.py). */
export function BackupCard() {
  const queryClient = useQueryClient();
  const status = useQuery({ queryKey: ['backup'], queryFn: api.backupStatus, refetchInterval: 60_000 });
  const [folder, setFolder] = useState('');
  const done = (data: unknown) => queryClient.setQueryData(['backup'], (old: object | undefined) => ({ ...old, ...(data as object) }));
  const choose = useMutation({
    mutationFn: (f: string | null) => api.backupFolder(f),
    onSuccess: (data) => { done(data); setFolder(''); },
  });
  const now = useMutation({ mutationFn: api.backupNow, onSuccess: done });
  const s = status.data;
  if (!s) return null;
  const busy = choose.isPending || now.isPending;
  const problem = (choose.error ?? now.error)?.message || s.last_error;

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2"><HardDrive className="size-4" /> Daily backup</CardTitle>
        <CardDescription>
          The whole app, every account and profile with their settings, the profile list and the Google keys, copied once a day to a drive you choose, like a USB stick.
          It runs when the app first opens each day and checks every hour; the newest {s.keep} days are kept.
          A copy holds all your money data: lock it with a key below, and keep the drive somewhere safe.
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-3 text-sm">
        {s.folder ? (
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
            {s.last_at && !s.last_error
              ? <CheckCircle2 className="size-4 text-emerald-700 dark:text-emerald-400" />
              : <TriangleAlert className="size-4 text-amber-700 dark:text-amber-400" />}
            <span>To <span className="font-mono">{s.folder}</span></span>
            <span className="text-muted-foreground">
              {s.last_at ? `Last backup ${fmtWhen(s.last_at)}` : 'No backup yet'}
              {s.kept.length > 0 && ` · ${s.kept.length} day${s.kept.length === 1 ? '' : 's'} on the drive`}
            </span>
            <Button size="sm" variant="outline" disabled={busy} onClick={() => now.mutate()}>
              {now.isPending ? 'Backing up…' : 'Back up now'}
            </Button>
          </div>
        ) : (
          <p className="text-amber-700 dark:text-amber-400">
            No backup drive is set: your data is only on this computer and in your Sheets.
          </p>
        )}
        {problem && <p className={s.folder && !s.drive_found && !choose.error && !now.error ? 'text-amber-700 dark:text-amber-400' : 'text-destructive'}>{problem}</p>}

        <div className="flex flex-wrap items-end gap-2">
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="backup-folder">{s.folder ? 'Change the folder' : 'Back up to'}</Label>
            <Input id="backup-folder" className="w-72" placeholder="e.g. E:\" value={folder} onChange={(e) => setFolder(e.target.value)} />
          </div>
          {s.drives?.filter((d) => d !== s.folder).map((d) => (
            <Button key={d} size="sm" variant="ghost" onClick={() => setFolder(d)} title="A USB drive plugged in now">Use {d}</Button>
          ))}
          <Button size="sm" disabled={busy || !folder.trim()} onClick={() => choose.mutate(folder.trim())}>
            {choose.isPending ? 'Backing up…' : 'Save and back up'}
          </Button>
          {s.folder && (
            <Button size="sm" variant="ghost" disabled={busy} onClick={() => choose.mutate(null)}>Stop backups</Button>
          )}
        </div>
        <BackupKey s={s} onStatus={done} />
        {s.log.length > 0 && (
          <details className="text-xs">
            <summary className="cursor-pointer text-muted-foreground">Backup log ({s.log.length})</summary>
            <ul className="mt-1.5 flex max-h-56 flex-col gap-1 overflow-y-auto">
              {s.log.map((e) => (
                <li key={e.at + e.result} className="flex gap-2">
                  <span className="shrink-0 tabular-nums text-muted-foreground">{fmtWhen(e.at)}</span>
                  <span className={e.result === 'ok' ? 'text-emerald-700 dark:text-emerald-400' : e.result === 'skipped' ? 'text-amber-700 dark:text-amber-400' : 'text-destructive'}>
                    {e.result === 'ok' ? 'Done' : e.result === 'skipped' ? 'Skipped' : 'Failed'}
                  </span>
                  <span className="break-all">{e.message}</span>
                </li>
              ))}
            </ul>
          </details>
        )}
        <p className="text-xs text-muted-foreground">
          To put a backup back: close the app, then in backend run <span className="font-mono">python -m app.backup restore "&lt;drive&gt;\BudgetTracker backups\&lt;day&gt;"</span>,
          with <span className="font-mono">.age</span> after the day for a locked one: it asks for the key. What's there now is kept aside first.
        </p>
      </CardContent>
    </Card>
  );
}

/** In the admin's sidebar, only when it needs them: no drive set, a failed backup, or none for 3 days. */
export function BackupNudge() {
  const { data: s } = useQuery({ queryKey: ['backup'], queryFn: api.backupStatus, refetchInterval: 600_000, retry: false });
  if (!s) return null;
  const text = !s.folder ? 'No backup drive set'
    : s.days_since === null ? (s.last_error ? 'Backup drive not found' : '')
    : s.days_since >= 3 ? `No backup for ${s.days_since} days`
    : '';
  if (!text) return null;
  return (
    <Link to="/admin?tab=backups" className="flex items-center gap-1.5 text-xs font-medium text-amber-700 hover:underline dark:text-amber-400">
      <HardDrive className="size-3.5" /> {text}
    </Link>
  );
}
