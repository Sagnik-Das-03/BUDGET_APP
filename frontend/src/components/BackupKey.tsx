import { useMutation } from '@tanstack/react-query';
import { useState } from 'react';
import { Copy, Download, KeyRound, Lock, Printer, TriangleAlert } from 'lucide-react';
import { api } from '../lib/api';
import type { BackupStatus } from '../lib/types';
import { useConfirmDialog } from '../lib/useConfirmDialog';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';

const short = (k: string) => `${k.slice(0, 10)}…${k.slice(-6)}`;

/** What goes in the key file: comment lines, then the key, as the `age` tool reads it too. */
function keyFile(privateKey: string, publicKey: string) {
  const made = new Date().toISOString().slice(0, 10);
  return [
    `# Budget Tracker backup key, made ${made}.`,
    '# It opens your locked backups. Keep it private, and somewhere other than the backup drive.',
    `# Public key: ${publicKey}`,
    privateKey,
    '',
  ].join('\n');
}

function save(blob: Blob, name: string) {
  const link = document.createElement('a');
  link.href = URL.createObjectURL(blob);
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}

function print(privateKey: string, publicKey: string) {
  const w = window.open('', '_blank', 'width=700,height=500');
  if (!w) return;
  const doc = w.document;
  doc.title = 'Budget Tracker backup key';
  for (const [tag, text] of [
    ['h2', 'Budget Tracker backup key'],
    ['p', `Made ${new Date().toLocaleDateString()}. It opens your locked backups: without it they can't be opened. Keep this page somewhere safe.`],
    ['pre', privateKey],
    ['p', `Public key (not secret): ${publicKey}`],
  ] as const) {
    const el = doc.createElement(tag);
    el.textContent = text;
    if (tag === 'pre') el.setAttribute('style', 'font-size:15px;word-break:break-all;white-space:pre-wrap;border:1px solid #999;padding:12px');
    doc.body.appendChild(el);
  }
  w.focus();
  w.print();
}

/** Locking the backups with a key pair (backend/app/security/backup_lock.py): the
 *  app keeps the public key; the private one is shown once and must be pasted back. */
export function BackupKey({ s, onStatus }: { s: BackupStatus; onStatus: (data: unknown) => void }) {
  const { confirm, dialog } = useConfirmDialog();
  const [shown, setShown] = useState('');  // the private key, this once, never cached
  const [pasted, setPasted] = useState('');
  const [checking, setChecking] = useState(false);
  const [note, setNote] = useState('');
  const make = useMutation({
    mutationFn: (replace: boolean) => api.backupNewKey(replace),
    onSuccess: ({ private_key, ...rest }) => { setShown(private_key); setNote(''); onStatus(rest); },
  });
  const check = useMutation({
    mutationFn: (key: string) => api.backupCheckKey(key),
    onSuccess: (data) => {
      setShown(''); setPasted(''); setChecking(false); onStatus(data);
      setNote(data.opened ? `The key opened the backup of ${data.opened}.` : 'That\'s the right key.');
    },
  });
  const removeOld = useMutation({ mutationFn: api.backupRemoveUnlocked, onSuccess: onStatus });
  const download = useMutation({ mutationFn: api.backupExport, onSuccess: ({ blob, name }) => save(blob, name) });
  const error = (make.error ?? check.error ?? removeOld.error ?? download.error)?.message;

  const pasteBox = (label: string) => (
    <div className="flex flex-wrap items-center gap-2">
      <Input
        type="password" autoComplete="off" spellCheck={false} aria-label={label} placeholder="AGE-SECRET-KEY-1…"
        value={pasted} onChange={(e) => { setPasted(e.target.value); check.reset(); }}
        onKeyDown={(e) => { if (e.key === 'Enter' && pasted.trim()) check.mutate(pasted.trim()); }}
        className="w-80 font-mono"
      />
      <Button size="sm" disabled={!pasted.trim() || check.isPending} onClick={() => check.mutate(pasted.trim())}>
        {check.isPending ? 'Checking…' : 'Check'}
      </Button>
    </div>
  );

  async function replace() {
    if (await confirm('Make a new key? Backups made with the old key still need the old key, so keep it too. New backups wait until the new key is checked.')) {
      make.mutate(true);
    }
  }

  return (
    <div className="flex flex-col gap-2 rounded-md border p-3">
      {dialog}
      <div className="flex items-center gap-2 font-medium"><KeyRound className="size-4" /> Backup key</div>

      {shown ? (
        <>
          <p>Your backup key. <b>It is shown this once</b> and the app doesn't keep it.</p>
          <code className="block rounded bg-muted px-3 py-2 font-mono text-xs break-all select-all">{shown}</code>
          <div className="flex flex-wrap gap-2">
            <Button size="sm" variant="outline" onClick={() => save(new Blob([keyFile(shown, s.public_key ?? '')], { type: 'text/plain' }), 'budget-tracker-backup-key.txt')}>
              <Download className="size-4" /> Download key file
            </Button>
            <Button size="sm" variant="outline" onClick={() => print(shown, s.public_key ?? '')}><Printer className="size-4" /> Print</Button>
            <Button size="sm" variant="outline" onClick={() => navigator.clipboard.writeText(shown)}><Copy className="size-4" /> Copy</Button>
          </div>
          <p className="flex gap-1.5 text-amber-700 dark:text-amber-400">
            <TriangleAlert className="mt-0.5 size-4 shrink-0" />
            Without this key, no backup made from now on can be opened, not even by this app. Keep it in a password manager or on paper, not on the backup drive.
          </p>
          <p>Backups wait until you paste it back here, to show it's saved:</p>
          {pasteBox('Paste the backup key to check it')}
        </>
      ) : !s.public_key ? (
        <>
          <p className="text-amber-700 dark:text-amber-400">Backups aren't locked: anyone with the drive can read every profile.</p>
          <p className="text-muted-foreground">
            Lock them with a key pair: the app keeps the public half, which can only lock. You keep the private half, which opens them.
          </p>
          <div><Button size="sm" disabled={make.isPending} onClick={() => make.mutate(false)}><Lock className="size-4" /> Lock backups with a key</Button></div>
        </>
      ) : !s.key_checked ? (
        <>
          <p className="text-amber-700 dark:text-amber-400">Backups are paused until the key you saved is pasted back here.</p>
          {pasteBox('Paste the backup key to check it')}
          <div><Button size="sm" variant="ghost" disabled={make.isPending} onClick={replace}>Lost it? Make a new key</Button></div>
        </>
      ) : (
        <>
          <p className="flex flex-wrap items-center gap-1.5">
            <Lock className="size-4 text-emerald-600 dark:text-emerald-400" />
            Locked with your key <span className="font-mono text-xs text-muted-foreground">{short(s.public_key)}</span>
          </p>
          <div className="flex flex-wrap gap-2">
            <Button size="sm" variant="outline" onClick={() => { setChecking(!checking); setNote(''); }}>Check my key</Button>
            <Button size="sm" variant="outline" disabled={download.isPending} onClick={() => download.mutate()}>
              <Download className="size-4" /> {download.isPending ? 'Locking…' : 'Download a locked copy'}
            </Button>
            <Button size="sm" variant="ghost" disabled={make.isPending} onClick={replace}>Replace the key</Button>
          </div>
          {checking && pasteBox('Paste the backup key to check it')}
          {s.unlocked_days > 0 && (
            <p className="flex flex-wrap items-center gap-2 text-amber-700 dark:text-amber-400">
              {s.unlocked_days} older day{s.unlocked_days === 1 ? ' is' : 's are'} on the drive unlocked, from before the key.
              <Button
                size="sm" variant="outline" disabled={removeOld.isPending || !s.kept.length}
                onClick={async () => { if (await confirm(`Delete the ${s.unlocked_days} unlocked day${s.unlocked_days === 1 ? '' : 's'} from the drive? The locked ones stay.`)) removeOld.mutate(); }}
              >
                Remove them
              </Button>
            </p>
          )}
        </>
      )}
      {note && <p role="status" className="text-emerald-700 dark:text-emerald-400">{note}</p>}
      {error && <p className="text-destructive">{error}</p>}
    </div>
  );
}
