import { Fragment, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from '../lib/api';
import { todayValue as today } from '../lib/dates';
import { fmtMoneyExact } from '../lib/format';
import type { BalanceRecorded } from '../lib/types';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';

const longDay = (iso: string) => new Date(`${iso}T00:00:00`).toLocaleDateString(undefined, { day: 'numeric', month: 'long', year: 'numeric' });

/** Type in what the bank says an account holds; the app carries on from there.
 *  An account without one isn't tracked, so a profile that records only some
 *  of its money can simply leave this empty. */
export function BalancesSettings() {
  const qc = useQueryClient();
  const accounts = useQuery({ queryKey: ['accounts'], queryFn: api.listAccounts });
  const view = useQuery({ queryKey: ['balances'], queryFn: api.balances });
  const [typed, setTyped] = useState<Record<string, { amount: string; date: string }>>({});
  const [said, setSaid] = useState<Record<string, BalanceRecorded>>({});
  const tracked = new Map((view.data?.accounts ?? []).map((a) => [a.account, a] as const));

  const save = useMutation({
    mutationFn: ({ account, amount, date }: { account: string; amount: number; date: string }) =>
      api.recordBalance(account, date, amount),
    onSuccess: (out) => {
      setSaid((old) => ({ ...old, [out.account]: out }));
      setTyped((old) => { const next = { ...old }; delete next[out.account]; return next; });
      qc.invalidateQueries({ queryKey: ['balances'] });
      qc.invalidateQueries({ queryKey: ['accountView'] });
    },
  });
  const stop = useMutation({
    mutationFn: (account: string) => api.clearBalance(account),
    onSuccess: (_r, account) => {
      setSaid((old) => { const next = { ...old }; delete next[account]; return next; });
      qc.invalidateQueries({ queryKey: ['balances'] });
      qc.invalidateQueries({ queryKey: ['accountView'] });
    },
  });

  return (
    <Card>
      <CardHeader>
        <CardTitle>Balances</CardTitle>
        <CardDescription>
          Type in what the bank shows for an account, and the app works out the rest from your transactions. Type it
          in again now and then to correct anything not recorded. Leave an account empty to not track it, for example
          in a profile where you record only part of the money.
        </CardDescription>
      </CardHeader>
      <CardContent className="px-0">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead className="pl-6">Bank account</TableHead>
              <TableHead className="text-right">Now</TableHead>
              <TableHead className="text-right">The bank says</TableHead>
              <TableHead>On</TableHead>
              <TableHead className="pr-6"><span className="sr-only">Actions</span></TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {accounts.data?.map((a) => {
              const t = tracked.get(a.name);
              const input = typed[a.name] ?? { amount: '', date: today() };
              const amount = parseFloat(input.amount);
              const result = said[a.name];
              return (
                <Fragment key={a.id}>
                <TableRow className={result ? 'border-b-0' : undefined}>
                  <TableCell className="pl-6 align-top">
                    {a.name}
                    {t && <div className="text-xs text-muted-foreground">from {fmtMoneyExact(t.checked.balance)} on {longDay(t.checked.date)}</div>}
                  </TableCell>
                  <TableCell className="text-right align-top tabular-nums">
                    {t ? fmtMoneyExact(t.balance) : <span className="text-muted-foreground">Not tracked</span>}
                  </TableCell>
                  <TableCell className="text-right align-top">
                    <Input type="number" step="0.01" placeholder="Balance" aria-label={`Balance of ${a.name}`} value={input.amount}
                      onChange={(e) => setTyped({ ...typed, [a.name]: { ...input, amount: e.target.value } })} className="ml-auto w-32 text-right" />
                  </TableCell>
                  <TableCell className="align-top">
                    <Input type="date" max={today()} aria-label={`Day of the balance of ${a.name}`} value={input.date}
                      onChange={(e) => setTyped({ ...typed, [a.name]: { ...input, date: e.target.value } })} className="w-40" />
                  </TableCell>
                  <TableCell className="pr-6 align-top">
                    <div className="flex justify-end gap-1.5">
                      <Button size="sm" variant="outline" disabled={Number.isNaN(amount) || !input.date || save.isPending}
                        onClick={() => save.mutate({ account: a.name, amount, date: input.date })}>Save</Button>
                      {t && <Button size="sm" variant="ghost" disabled={stop.isPending} onClick={() => stop.mutate(a.name)}
                        title="Forget its balances: the account is no longer tracked">Stop</Button>}
                    </div>
                  </TableCell>
                </TableRow>
                {result && (
                  <TableRow>
                    <TableCell colSpan={5} className="whitespace-normal px-6 pt-0 text-right text-xs text-muted-foreground">{explain(result)}</TableCell>
                  </TableRow>
                )}
                </Fragment>
              );
            })}
          </TableBody>
        </Table>
        {save.isError && <p className="px-6 pt-2 text-sm text-destructive">{(save.error as Error).message}</p>}
      </CardContent>
    </Card>
  );
}

function explain(r: BalanceRecorded): string {
  if (r.off === null || r.expected === null) return 'Tracked from now on.';
  if (Math.abs(r.off) < 0.5) return 'Exactly what the app expected.';
  const since = r.since ? ` since ${longDay(r.since)}` : '';
  return `${fmtMoneyExact(Math.abs(r.off))} ${r.off > 0 ? 'more' : 'less'} than the app expected${since}: something wasn't recorded. Corrected.`;
}
