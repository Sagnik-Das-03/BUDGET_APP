import { useRef, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Copy, Download, Upload } from 'lucide-react';
import { api } from '../lib/api';
import type { RulesTaken } from '../lib/types';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';

function said(r: RulesTaken, where: string): string {
  const parts = [`${r.added} word${r.added === 1 ? '' : 's'} added to ${where}`];
  if (r.kept) parts.push(`${r.kept} it already knew kept their meaning`);
  if (r.skipped.length) {
    const cats = [...new Set(r.skipped.map((s) => s.category))].join(', ');
    parts.push(`${r.skipped.length} skipped, as it has no category ${cats}`);
  }
  return parts.join('; ') + '.';
}

/** On the AI training page, below what a profile has learned: its words for
 *  another of the account's profiles, or in a file for someone else. */
export function ShareRules({ profile, inUse }: { profile?: string; inUse: number }) {
  const queryClient = useQueryClient();
  const targets = useQuery({ queryKey: ['rulesCopyTargets', profile], queryFn: () => api.rulesCopyTargets(profile) });
  const [to, setTo] = useState('');
  const [done, setDone] = useState('');
  const picker = useRef<HTMLInputElement>(null);
  const copy = useMutation({ mutationFn: () => api.copyRules(to, profile), onSuccess: (r) => setDone(said(r, to)) });
  const take = useMutation({
    mutationFn: async (file: File) => {
      let data: unknown;
      try {
        data = JSON.parse(await file.text());
      } catch {
        throw new Error("That isn't a rules file from Budget Tracker.");
      }
      return api.takeRulesFile(data as object, profile);
    },
    onSuccess: (r) => {
      setDone(said(r, 'this profile'));
      queryClient.invalidateQueries({ queryKey: ['training'] });
    },
  });
  const save = useMutation({
    mutationFn: () => api.rulesFile(profile),
    onSuccess: (data) => {
      const link = document.createElement('a');
      link.href = URL.createObjectURL(new Blob([JSON.stringify(data, null, 1)], { type: 'application/json' }));
      link.download = `${(data as { from?: string }).from || profile || 'profile'} rules.json`;
      link.click();
      URL.revokeObjectURL(link.href);
    },
  });
  const failed = copy.error ?? take.error ?? save.error;
  // Only the newest outcome shows: a success after a failure clears it.
  const start = () => { setDone(''); copy.reset(); take.reset(); save.reset(); };
  const others = targets.data ?? [];

  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-sm font-semibold">Share these words</CardTitle>
        <CardDescription>
          Only the words in use and their category names go, never a transaction or an amount. Where they arrive, a word
          already known there keeps its meaning, and that profile's own transactions can outvote a shared one.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-3 text-sm">
        <div className="flex flex-wrap items-center gap-2">
          <span>Copy to</span>
          <select
            aria-label="Profile to copy the words to" value={to} onChange={(e) => setTo(e.target.value)}
            disabled={!others.length} className="h-8 rounded-md border bg-background px-2 text-sm"
          >
            <option value="" disabled>{others.length ? 'another profile' : 'no other profile in this account'}</option>
            {others.map((name) => <option key={name} value={name}>{name}</option>)}
          </select>
          <Button size="sm" variant="outline" disabled={!to || !inUse || copy.isPending} onClick={() => { start(); copy.mutate(); }}>
            <Copy className="size-3.5" /> Copy
          </Button>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button size="sm" variant="outline" disabled={!inUse || save.isPending} onClick={() => { start(); save.mutate(); }}>
            <Download className="size-3.5" /> Save as a file
          </Button>
          <Button size="sm" variant="outline" disabled={take.isPending} onClick={() => picker.current?.click()}>
            <Upload className="size-3.5" /> Add words from a file
          </Button>
          <input
            ref={picker} type="file" accept=".json,application/json" hidden aria-label="Rules file"
            onChange={(e) => {
              const file = e.target.files?.[0];
              e.target.value = '';
              if (file) { start(); take.mutate(file); }
            }}
          />
        </div>
        {done && <p role="status" className="text-emerald-700 dark:text-emerald-400">{done}</p>}
        {failed && <p className="text-destructive">{(failed as Error).message}</p>}
      </CardContent>
    </Card>
  );
}
