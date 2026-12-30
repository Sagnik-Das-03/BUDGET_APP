import { useRef, useState } from 'react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { Check, FileUp, X } from 'lucide-react';
import { api } from '../lib/api';
import { fmtMoneyExact } from '../lib/format';
import type { PhoneInbox } from '../lib/types';
import { useDecide, usePhoneInbox } from '../lib/usePhoneInbox';
import { PhoneConnection } from '../components/PhoneLink';
import { Link } from 'react-router-dom';
import { PossibleDuplicate } from '../components/PossibleDuplicate';
import { PhoneChanges } from '../components/PhoneChanges';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';

export function Phone() {
  const inbox = usePhoneInbox();
  const data = inbox.data;
  return (
    <div className="flex flex-col gap-4">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Phone queue</h1>
        <p className="text-sm text-muted-foreground">
          Transactions you queued on your phone, added here once you accept them. Linking the phone and your account
          on it: <Link className="underline" to="/account-settings">Account settings</Link>.
        </p>
      </div>
      {inbox.isError && <Card><CardContent className="text-sm text-destructive">{(inbox.error as Error).message}</CardContent></Card>}
      {data && (data.phone ? <PhoneConnection data={data} /> : (
        <Card><CardContent className="text-sm text-muted-foreground">
          No phone is linked to this computer. Link one on <Link className="underline" to="/account-settings">Account settings</Link>.
        </CardContent></Card>
      ))}
      {data?.phone && <FromAFile />}
      {data && (data.phone || data.items.length > 0) && <Waiting data={data} />}
    </div>
  );
}

/** For a Wi-Fi that keeps devices apart: the queue, sent by WhatsApp, mail or Bluetooth. */
function FromAFile() {
  const queryClient = useQueryClient();
  const input = useRef<HTMLInputElement>(null);
  const read = useMutation({
    mutationFn: api.phoneImportFile,
    onSuccess: (d) => queryClient.setQueryData(['phoneInbox'], d.inbox),
    onSettled: () => { if (input.current) input.current.value = ''; },
  });
  const r = read.data;
  return (
    <Card>
      <CardContent className="flex flex-wrap items-center gap-3">
        <div className="min-w-0 flex-1 basis-60">
          <div className="font-semibold">Import a file from the phone</div>
          <p className="text-sm text-muted-foreground">
            When the Wi-Fi keeps them apart: tap "Send as a file" on the phone's Queue page, send it to yourself, and choose it here. It's locked: only this computer can open it.
          </p>
          {r && (
            <p className="text-sm">
              {r.new ? `${r.new} new, waiting for your answer below.` : 'Nothing new in that file.'}
              {r.already > 0 && ` ${r.already} had already arrived.`}
            </p>
          )}
          {read.isError && <p className="text-sm text-destructive">{(read.error as Error).message}</p>}
        </div>
        <input ref={input} type="file" accept=".btq" className="hidden" aria-label="Queue file from the phone"
          onChange={(e) => { const f = e.target.files?.[0]; if (f) read.mutate(f); }} />
        <Button variant="outline" disabled={read.isPending} onClick={() => input.current?.click()}><FileUp className="size-4" /> Choose file</Button>
      </CardContent>
    </Card>
  );
}

function Waiting({ data }: { data: PhoneInbox }) {
  const [categories, setCategories] = useState<Record<string, string>>({});
  const decide = useDecide();
  const answer = (ids: string[], add: boolean) => decide.mutate(ids.map((id) => ({ id, add, category: categories[id] })));
  const adds = data.items.filter((i) => !i.change);
  const changes = data.items.filter((i) => i.change);
  // Accept all is for new ones only: each change needs its own yes.
  const addable = adds.filter((i) => i.profile_exists).map((i) => i.id);
  const problems = decide.data?.problems ?? [];

  return (
    <Card className="gap-0 py-0">
      <div className="flex flex-wrap items-center gap-2 px-6 py-4">
        <div className="flex-1 text-sm font-semibold">
          {data.items.length ? `${data.items.length} waiting for your answer` : 'Nothing is waiting'}
        </div>
        {adds.length > 1 && (
          <>
            <Button size="sm" variant="outline" disabled={decide.isPending} onClick={() => answer(adds.map((i) => i.id), false)}>Decline all</Button>
            <Button size="sm" disabled={decide.isPending || !addable.length} onClick={() => answer(addable, true)}>Accept all</Button>
          </>
        )}
      </div>
      {decide.isError && <p className="px-6 pb-3 text-sm text-destructive">{(decide.error as Error).message}</p>}
      {problems.map((p, n) => <p key={n} className="px-6 pb-3 text-sm text-destructive">{p}</p>)}
      {adds.length > 0 && (
        <Table className="border-t">
          <TableHeader>
            <TableRow>
              <TableHead className="pl-6">Date</TableHead>
              <TableHead>Description</TableHead>
              <TableHead>Profile</TableHead>
              <TableHead>Category</TableHead>
              <TableHead className="text-right">Amount</TableHead>
              <TableHead className="pr-6"><span className="sr-only">Actions</span></TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {adds.map((i) => {
              const options = [...new Set([i.category, ...(data.categories[i.profile] ?? [])])];
              return (
                <TableRow key={i.id}>
                  <TableCell className="pl-6 whitespace-nowrap">{i.date}</TableCell>
                  <TableCell>
                    {i.description}
                    {i.notes && <div className="text-xs text-muted-foreground">{i.notes}</div>}
                    <PossibleDuplicate item={i} />
                  </TableCell>
                  <TableCell>
                    <Badge variant="secondary">{i.profile}</Badge>
                    {!i.profile_exists && <div className="text-xs text-destructive">Not here any more</div>}
                  </TableCell>
                  <TableCell>
                    {i.to_profile ? <span className="text-sm">Moved to <Badge variant="secondary">{i.to_profile}</Badge></span> : (
                    <Select value={categories[i.id] ?? i.category} onValueChange={(v) => setCategories({ ...categories, [i.id]: v })}>
                      <SelectTrigger size="sm" className="w-[150px]" aria-label={`Category of ${i.description}`}><SelectValue /></SelectTrigger>
                      <SelectContent>{options.map((c) => <SelectItem key={c} value={c}>{c}</SelectItem>)}</SelectContent>
                    </Select>
                    )}
                  </TableCell>
                  <TableCell className="text-right whitespace-nowrap tabular-nums">
                    {i.transaction_type === 'Income' ? '+' : ''}{fmtMoneyExact(i.amount, i.currency)}
                  </TableCell>
                  <TableCell className="pr-6 text-right whitespace-nowrap">
                    <Button size="sm" variant="ghost" disabled={decide.isPending} onClick={() => answer([i.id], false)} aria-label={`Decline ${i.description}`} title="Decline"><X className="size-4" /></Button>
                    <Button size="sm" variant="ghost" disabled={decide.isPending || !i.profile_exists} onClick={() => answer([i.id], true)} aria-label={`Accept ${i.description}`} title="Accept"><Check className="size-4" /></Button>
                  </TableCell>
                </TableRow>
              );
            })}
          </TableBody>
        </Table>
      )}
      <PhoneChanges items={changes} busy={decide.isPending} answer={answer} />
    </Card>
  );
}
