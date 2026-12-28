import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from '../lib/api';
import { todayValue as today } from '../lib/dates';
import { fmtMoneyExact } from '../lib/format';
import { useConfirmDialog } from '../lib/useConfirmDialog';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';

const longDay = (iso: string) => new Date(`${iso}T00:00:00`).toLocaleDateString(undefined, { day: 'numeric', month: 'long', year: 'numeric' });
const NONE = '';

interface Typed { owed: string; date: string; category: string }

/** Loans and cards, for net worth on the All profiles page (backend/app/money/networth.py). */
export function DebtsSettings() {
  const qc = useQueryClient();
  const { confirm, dialog } = useConfirmDialog();
  const debts = useQuery({ queryKey: ['debts'], queryFn: api.debts });
  const categories = useQuery({ queryKey: ['categories'], queryFn: api.listCategories });
  const [typed, setTyped] = useState<Record<string, Typed>>({});
  const [newName, setNewName] = useState('');
  const changed = () => { qc.invalidateQueries({ queryKey: ['debts'] }); qc.invalidateQueries({ queryKey: ['accountView'] }); };
  const save = useMutation({
    mutationFn: ({ name, t }: { name: string; t: Typed }) =>
      api.saveDebt({ name, date: t.date, owed: parseFloat(t.owed), category: t.category || null }),
    onSuccess: (_r, { name }) => {
      setTyped((old) => { const next = { ...old }; delete next[name]; delete next['']; return next; });
      if (!debts.data?.some((d) => d.name === name)) setNewName('');
      changed();
    },
  });
  const remove = useMutation({ mutationFn: api.removeDebt, onSuccess: changed });
  const paidBy = (categories.data ?? []).filter((c) => !c.is_transfer).map((c) => c.name);

  const row = (key: string, name: string, current: Typed) => {
    const t = typed[key] ?? current;
    const set = (patch: Partial<Typed>) => setTyped({ ...typed, [key]: { ...t, ...patch } });
    const owed = parseFloat(t.owed);
    return (
      <>
        <TableCell className="text-right align-top">
          <Input type="number" min="0" step="0.01" placeholder="Owed" aria-label={`Owed on ${name || 'the new loan or card'}`} value={t.owed}
            onChange={(e) => set({ owed: e.target.value })} className="ml-auto w-32 text-right" />
        </TableCell>
        <TableCell className="align-top">
          <Input type="date" max={today()} aria-label={`Day of the amount owed on ${name || 'the new loan or card'}`} value={t.date}
            onChange={(e) => set({ date: e.target.value })} className="w-40" />
        </TableCell>
        <TableCell className="align-top">
          <select aria-label={`Payments towards ${name || 'the new loan or card'}`} value={t.category} onChange={(e) => set({ category: e.target.value })}
            className="h-9 w-40 rounded-md border bg-background px-2 text-sm">
            <option value={NONE}>No payments</option>
            {paidBy.map((c) => <option key={c} value={c}>{c}</option>)}
          </select>
        </TableCell>
        <TableCell className="pr-6 align-top">
          <Button size="sm" variant="outline" disabled={!name.trim() || Number.isNaN(owed) || owed < 0 || !t.date || save.isPending}
            onClick={() => save.mutate({ name: name.trim(), t })}>Save</Button>
        </TableCell>
      </>
    );
  };

  return (
    <Card>
      {dialog}
      <CardHeader>
        <CardTitle>Money owed</CardTitle>
        <CardDescription>
          Loans and credit cards, for net worth on the All profiles page. Type in what the lender shows on a day. Pick the
          category its payments go to (an EMI, the card's bill), and those rows lower it until you type it in again.
          Before the first amount, its payments are added back: for a loan that began recently, type in what was owed on its first day too.
        </CardDescription>
      </CardHeader>
      <CardContent className="px-0">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead className="pl-6">Loan or card</TableHead>
              <TableHead className="text-right">Owed now</TableHead>
              <TableHead className="text-right">The lender says</TableHead>
              <TableHead>On</TableHead>
              <TableHead>Paid by</TableHead>
              <TableHead className="pr-6"><span className="sr-only">Actions</span></TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {debts.data?.map((d) => (
              <TableRow key={d.name}>
                <TableCell className="pl-6 align-top">
                  {d.name}
                  {d.checked && <div className="text-xs text-muted-foreground">from {fmtMoneyExact(d.checked.owed)} on {longDay(d.checked.date)}</div>}
                  <button type="button" className="text-xs text-muted-foreground underline decoration-dotted hover:text-foreground"
                    onClick={async () => { if (await confirm(`Remove ${d.name}? It leaves net worth on every day, as if it never was.`)) remove.mutate(d.name); }}>
                    Remove
                  </button>
                </TableCell>
                <TableCell className="text-right align-top tabular-nums">{d.owed === null ? '–' : fmtMoneyExact(d.owed)}</TableCell>
                {row(d.name, d.name, { owed: '', date: today(), category: d.category ?? NONE })}
              </TableRow>
            ))}
            <TableRow>
              <TableCell className="pl-6 align-top">
                <Input placeholder="Add a loan or card" aria-label="Name of a new loan or card" maxLength={64} value={newName}
                  onChange={(e) => setNewName(e.target.value)} className="w-44" />
              </TableCell>
              <TableCell />
              {row('', newName, { owed: '', date: today(), category: NONE })}
            </TableRow>
          </TableBody>
        </Table>
        {(save.error ?? remove.error) && <p className="px-6 pt-2 text-sm text-destructive">{(save.error ?? remove.error)!.message}</p>}
      </CardContent>
    </Card>
  );
}
