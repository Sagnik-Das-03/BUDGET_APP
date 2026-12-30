import { useState } from 'react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { api } from '@/lib/api';
import { useUndo } from '@/lib/undoContext';
import type { Transaction } from '@/lib/types';
import { Button } from '@/components/ui/button';
import { Checkbox } from '@/components/ui/checkbox';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog';

const SHOWN = 5;

/** One new name for the ticked rows. Remembered, later rows with any of
 *  their old names get it too: typed in, imported, accepted from the phone. */
export function RenameDialog({ rows, open, onClose, onDone }: {
  rows: Transaction[]; open: boolean; onClose: () => void; onDone: () => void;
}) {
  const qc = useQueryClient();
  const offerUndo = useUndo();
  const [name, setName] = useState('');
  const [remember, setRemember] = useState(true);
  const olds = [...new Set(rows.map((r) => r.description))];

  const rename = useMutation({
    mutationFn: () => api.bulkRenameTransactions(rows.map((r) => r.transaction_id), name.trim(), remember),
    onSuccess: (result) => {
      const before = rows.map((r) => [r.transaction_id, r.description] as const);
      qc.invalidateQueries();
      offerUndo(`Renamed ${result.renamed} to "${name.trim()}"`, async () => {
        // Each old name back on its rows, and the rules made just now forgotten.
        const byName = new Map<string, string[]>();
        for (const [id, old] of before) byName.set(old, [...(byName.get(old) ?? []), id]);
        for (const [old, ids] of byName) await api.bulkRenameTransactions(ids, old, false);
        for (const id of result.rules) await api.forgetRenameRule(id);
        await qc.invalidateQueries();
      });
      setName('');
      onDone();
    },
  });

  return (
    <Dialog open={open} onOpenChange={(o) => { if (!o) { rename.reset(); onClose(); } }}>
      <DialogContent className="sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>Rename {rows.length} transaction{rows.length === 1 ? '' : 's'}</DialogTitle>
          <DialogDescription>They all get the new description. Their dates, amounts and categories stay.</DialogDescription>
        </DialogHeader>
        <form className="flex flex-col gap-3" onSubmit={(e) => { e.preventDefault(); if (name.trim() && !rename.isPending) rename.mutate(); }}>
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="rename-to">New description</Label>
            <Input id="rename-to" autoFocus maxLength={255} value={name} onChange={(e) => setName(e.target.value)} />
          </div>
          <div className="text-sm">
            <div className="text-muted-foreground">Now named</div>
            <ul className="mt-1 flex flex-col gap-0.5">
              {olds.slice(0, SHOWN).map((o) => <li key={o} className="truncate">{o}</li>)}
              {olds.length > SHOWN && <li className="text-muted-foreground">and {olds.length - SHOWN} more</li>}
            </ul>
          </div>
          <div className="flex items-start gap-2">
            <Checkbox id="rename-remember" checked={remember} onCheckedChange={(v) => setRemember(v === true)} className="mt-0.5" />
            <Label htmlFor="rename-remember" className="flex-col items-start gap-0.5 font-normal">
              <span>Rename later ones too</span>
              <span className="text-xs text-muted-foreground">
                Rows added later with these names (other numbers or dates in them are fine) get the new one: typed in,
                imported or from the phone. Remove it in Settings, Categories.
              </span>
            </Label>
          </div>
          {rename.isError && <p className="text-sm text-destructive">{(rename.error as Error).message}</p>}
          <DialogFooter>
            <Button type="button" variant="outline" onClick={onClose}>Cancel</Button>
            <Button type="submit" disabled={!name.trim() || rename.isPending}>{rename.isPending ? 'Renaming…' : 'Rename'}</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
