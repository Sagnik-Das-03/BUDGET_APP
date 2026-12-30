import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Trash2 } from 'lucide-react';
import { api } from '../lib/api';
import { fmtMoney } from '../lib/format';
import type { EnvelopeSetSource } from '../lib/types';
import { useConfirmDialog } from '../lib/useConfirmDialog';
import { Button } from '@/components/ui/button';
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle, DialogTrigger } from '@/components/ui/dialog';
import { Input } from '@/components/ui/input';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';

/** A source in the picker: "spending", "current", "profile:Asha-SBI" or "saved:Tight month". */
function parse(value: string): [EnvelopeSetSource, string] {
  const at = value.indexOf(':');
  return at < 0 ? [value as EnvelopeSetSource, ''] : [value.slice(0, at) as EnvelopeSetSource, value.slice(at + 1)];
}

const pct = (p: number | null) => (p === null ? '–' : `${p}%`);

/** Every envelope's goal at once (backend/app/dashboard/envelope_sets.py): from
 *  what this profile actually spends, another profile of the account, or a set
 *  saved earlier. Shown before it is applied; applying replaces the monthly goals. */
export function EnvelopeSets() {
  const [open, setOpen] = useState(false);
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild><Button size="sm" variant="outline">Envelope sets</Button></DialogTrigger>
      {open && <EnvelopeSetsBody onDone={() => setOpen(false)} />}
    </Dialog>
  );
}

function EnvelopeSetsBody({ onDone }: { onDone: () => void }) {
  const qc = useQueryClient();
  const sources = useQuery({ queryKey: ['envelopeSets'], queryFn: api.envelopeSets });
  const [source, setSource] = useState('spending');
  const [name, setName] = useState('');
  const { confirm, dialog } = useConfirmDialog();
  const [kind, which] = parse(source);
  const shown = useQuery({ queryKey: ['envelopeSetFrom', source], queryFn: () => api.envelopeSetFrom(kind, which), retry: false });
  const refresh = () => { for (const k of ['budgets', 'envelopes', 'envelopeSets']) void qc.invalidateQueries({ queryKey: [k] }); };
  const apply = useMutation({ mutationFn: api.applyEnvelopeSet, onSuccess: () => { refresh(); onDone(); } });
  const save = useMutation({
    mutationFn: () => api.saveEnvelopeSet(name.trim(), shown.data!.goals),
    onSuccess: (r) => { qc.setQueryData(['envelopeSets'], { ...sources.data!, saved: r.saved }); setSource(`saved:${name.trim()}`); setName(''); },
  });
  const remove = useMutation({
    mutationFn: api.deleteEnvelopeSet,
    onSuccess: (r) => { qc.setQueryData(['envelopeSets'], { ...sources.data!, saved: r.saved }); setSource('spending'); },
  });
  const error = [shown, apply, save, remove].find((q) => q.isError)?.error as Error | undefined;

  return (
    <DialogContent className="sm:max-w-2xl">
      <DialogHeader>
        <DialogTitle>Envelope sets</DialogTitle>
        <DialogDescription>Fill in every envelope's goal at once. You see the goals before anything changes.</DialogDescription>
      </DialogHeader>
      <div className="flex flex-wrap items-center gap-2">
        <Select value={source} onValueChange={setSource}>
          <SelectTrigger className="w-72" aria-label="Where the set comes from"><SelectValue /></SelectTrigger>
          <SelectContent>
            <SelectItem value="spending">From what I actually spend</SelectItem>
            <SelectItem value="current">My goals now</SelectItem>
            {sources.data?.profiles.map((p) => <SelectItem key={p} value={`profile:${p}`}>Copy from {p}</SelectItem>)}
            {sources.data?.saved.map((s) => <SelectItem key={s.name} value={`saved:${s.name}`}>Saved: {s.name}</SelectItem>)}
          </SelectContent>
        </Select>
        {kind === 'saved' && (
          <Button size="sm" variant="ghost" aria-label={`Delete the saved set ${which}`} disabled={remove.isPending}
            onClick={async () => { if (await confirm(`Delete the saved set ${which}? Goals already set stay as they are.`)) remove.mutate(which); }}>
            <Trash2 className="size-4" />
          </Button>
        )}
      </div>
      {kind === 'spending' && (
        <p className="text-sm text-muted-foreground">Each category's usual month of the last 6, as a share of your monthly budget. Categories with money in fewer than 4 of those months are left out.</p>
      )}
      {error && <p className="text-sm text-destructive">{error.message}</p>}
      {shown.isPending && <p className="text-sm text-muted-foreground">Working it out…</p>}
      {shown.data && (
        <>
          <div className="max-h-80 overflow-y-auto">
            <Table>
              <TableHeader><TableRow>
                <TableHead>Category</TableHead><TableHead className="text-right">Now</TableHead>
                <TableHead className="text-right">With this set</TableHead><TableHead className="text-right">A month</TableHead>
              </TableRow></TableHeader>
              <TableBody>
                {shown.data.rows.map((r) => (
                  <TableRow key={r.category}>
                    <TableCell>{r.category}</TableCell>
                    <TableCell className="text-right tabular-nums text-muted-foreground">{pct(r.now)}</TableCell>
                    <TableCell className="text-right tabular-nums">{r.after === null ? <span className="text-muted-foreground">cleared</span> : pct(r.after)}</TableCell>
                    <TableCell className="text-right tabular-nums">{r.amount === null ? '' : fmtMoney(r.amount)}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
          <p className="text-sm text-muted-foreground">
            Planned with this set: {shown.data.total_percent}% of the monthly budget.
            {shown.data.missing.length > 0 && ` Not in this profile, left out: ${shown.data.missing.join(', ')}.`}
          </p>
          <div className="flex flex-wrap items-center gap-2">
            <Input className="w-56" placeholder="Name to save it under" maxLength={40} value={name} onChange={(e) => setName(e.target.value)}
              aria-label="Name to save the set under" />
            <Button variant="outline" disabled={!name.trim() || save.isPending} onClick={() => save.mutate()}>Save as a set</Button>
            <div className="flex-1" />
            <Button disabled={kind === 'current' || apply.isPending}
              onClick={async () => {
                if (await confirm('Use these goals? They replace your monthly goals; goals set for one month only stay.', { destructive: false, confirmLabel: 'Use these goals' })) {
                  apply.mutate(shown.data!.goals);
                }
              }}>Use these goals</Button>
          </div>
        </>
      )}
      {dialog}
    </DialogContent>
  );
}
