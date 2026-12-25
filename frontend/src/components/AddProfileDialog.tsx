import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { Check } from 'lucide-react';
import { api } from '../lib/api';
import { profileColors } from '../lib/profileColors';
import { extractSpreadsheetId } from '../lib/sheetId';
import { useIsDark } from '@/lib/useIsDark';
import { Button } from '@/components/ui/button';
import { Checkbox } from '@/components/ui/checkbox';
import { Dialog, DialogContent, DialogDescription, DialogTitle } from '@/components/ui/dialog';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';

/** Account settings > Add a profile: what a profile needs, in one step. The
 *  account's keys reach it by themselves (app/api/account_login.py). */
export function AddProfileDialog({ account, open, onOpenChange, keyEmails }: {
  account: string;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  keyEmails: { writer: string | null; reader: string | null };
}) {
  const queryClient = useQueryClient();
  const currency = useQuery({ queryKey: ['currency'], queryFn: api.getCurrency, enabled: open });
  const palette = profileColors(useIsDark());
  const [name, setName] = useState('');
  const [code, setCode] = useState(''); // '' = the account's usual one
  const [color, setColor] = useState(''); // '' = automatic
  const [sheet, setSheet] = useState('');
  const [demo, setDemo] = useState(false);
  const reset = () => { setName(''); setCode(''); setColor(''); setSheet(''); setDemo(false); add.reset(); };
  const add = useMutation({
    mutationFn: () => api.createTenant(account, name.trim(), {
      currency: code, color, spreadsheetId: extractSpreadsheetId(sheet.trim()), seedDemoData: demo,
    }),
    onSuccess: () => {
      for (const key of ['users', 'userStats', 'accountMe', 'accountSync']) queryClient.invalidateQueries({ queryKey: [key] });
      reset();
      onOpenChange(false);
    },
  });
  const nameOk = /^[A-Za-z0-9_-]{1,32}$/.test(name.trim());

  return (
    <Dialog open={open} onOpenChange={(o) => { if (!o) reset(); onOpenChange(o); }}>
      <DialogContent className="sm:max-w-md">
        <DialogTitle>Add a profile to {account}</DialogTitle>
        <DialogDescription>Only the name is needed; the rest can be changed later.</DialogDescription>
        <div className="flex flex-col gap-4">
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="new-profile-name">Name</Label>
            <Input id="new-profile-name" autoFocus placeholder={`e.g. ${account}-savings`} value={name}
              onChange={(e) => setName(e.target.value)}
              onKeyDown={(e) => { if (e.key === 'Enter' && nameOk) add.mutate(); }} />
            {name && !nameOk && <p className="text-xs text-muted-foreground">Letters, digits, - and _ only, up to 32.</p>}
          </div>
          <div className="flex flex-wrap gap-6">
            <div className="flex flex-col gap-1.5">
              <Label htmlFor="new-profile-currency">Currency</Label>
              <select id="new-profile-currency" value={code} onChange={(e) => setCode(e.target.value)}
                className="h-9 rounded-md border bg-background px-2 text-sm">
                <option value="">As the account's other profiles</option>
                {(currency.data?.options ?? []).map((c) => (
                  <option key={c.code} value={c.code}>{c.name} ({c.symbol === c.code ? c.code : `${c.symbol}, ${c.code}`})</option>
                ))}
              </select>
            </div>
            <div className="flex flex-col gap-1.5">
              <Label>Colour</Label>
              <div className="flex h-9 items-center gap-1.5">
                {palette.map((c) => (
                  <button key={c} type="button" aria-label={`Colour ${c}`} aria-pressed={color === c}
                    onClick={() => setColor(color === c ? '' : c)}
                    className="flex size-5 items-center justify-center rounded-full ring-offset-2 ring-offset-background aria-pressed:ring-2 aria-pressed:ring-foreground"
                    style={{ background: c }}>
                    {color === c && <Check className="size-3 text-white" />}
                  </button>
                ))}
              </div>
              <p className="text-[11px] text-muted-foreground">{color ? 'Click again for automatic.' : 'Automatic.'}</p>
            </div>
          </div>
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="new-profile-sheet">Google Sheet <span className="font-normal text-muted-foreground">(optional)</span></Label>
            <Input id="new-profile-sheet" placeholder="Paste the Sheet's link or ID" value={sheet} onChange={(e) => setSheet(e.target.value)} />
            {(keyEmails.writer || keyEmails.reader) ? (
              <p className="text-xs text-muted-foreground">
                Share it with {keyEmails.writer && <><b>{keyEmails.writer}</b> (Editor)</>}
                {keyEmails.writer && keyEmails.reader && ' and '}
                {keyEmails.reader && <><b>{keyEmails.reader}</b> (Viewer)</>}: {account}'s keys.
              </p>
            ) : (
              <p className="text-xs text-muted-foreground">{account} has no Google keys yet: set them under Google keys to sync.</p>
            )}
          </div>
          <label className="flex items-center gap-2 text-sm">
            <Checkbox checked={demo} onCheckedChange={(v) => setDemo(v === true)} />
            Start with demo data
          </label>
          {add.isError && <p className="text-sm text-destructive">{(add.error as Error).message}</p>}
          <div className="flex justify-end gap-2">
            <Button variant="outline" onClick={() => onOpenChange(false)}>Cancel</Button>
            <Button disabled={!nameOk || add.isPending} onClick={() => add.mutate()}>Add profile</Button>
          </div>
        </div>
      </DialogContent>
    </Dialog>
  );
}
