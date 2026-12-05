import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useRef, useState } from 'react';
import { Pencil, Plus, Trash2 } from 'lucide-react';
import { api } from '../lib/api';
import { useConfirmDialog } from '../lib/useConfirmDialog';
import type { KpiDefinition, KpiFormat } from '../lib/types';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Input } from '@/components/ui/input';

type Draft = Omit<KpiDefinition, 'id'> & { id?: number };
const EMPTY: Draft = { name: '', formula: '', format: 'money', description: null };
const FORMAT_LABEL: Record<KpiFormat, string> = { money: '₹ amount', pct_of_income: '% of income' };

// The server validates every formula (app/kpi_formula.py) - its error message
// is shown as-is, so a typo is explained right where it was typed.
export function CustomKpisCard() {
  const queryClient = useQueryClient();
  const { confirm, dialog } = useConfirmDialog();
  const kpis = useQuery({ queryKey: ['kpis'], queryFn: api.listKpis });
  const variables = useQuery({ queryKey: ['kpiVariables'], queryFn: api.kpiVariables });
  const [draft, setDraft] = useState<Draft | null>(null);
  const [error, setError] = useState<string | null>(null);
  const formulaRef = useRef<HTMLInputElement>(null);

  const done = () => { setDraft(null); setError(null); queryClient.invalidateQueries(); };
  const save = useMutation({
    mutationFn: (d: Draft) => {
      const body = { name: d.name.trim(), formula: d.formula.trim(), format: d.format, description: d.description?.trim() || null };
      return d.id ? api.updateKpi(d.id, body) : api.createKpi(body);
    },
    onSuccess: done,
    onError: (e: Error) => setError(e.message),
  });
  const remove = useMutation({ mutationFn: (id: number) => api.deleteKpi(id), onSuccess: done });

  function insert(name: string) {
    if (!draft) return;
    const el = formulaRef.current;
    const at = el?.selectionStart ?? draft.formula.length;
    const before = draft.formula.slice(0, at), after = draft.formula.slice(at);
    const pad = before && !/[\s(]$/.test(before) ? ' ' : '';
    setDraft({ ...draft, formula: `${before}${pad}${name}${after && !/^[\s)]/.test(after) ? ' ' : ''}${after}` });
    requestAnimationFrame(() => el?.focus());
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>Custom KPIs</CardTitle>
        <CardDescription>
          Each KPI becomes a dashboard tile, worked out for whatever period the dashboard shows. A formula uses
          + − × ÷ and brackets over the names below, e.g. <code>income - savings - investment</code> or{' '}
          <code>(emi + insurance) / income</code>.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        <div className="divide-y rounded-md border">
          {kpis.data?.length === 0 && <p className="px-3 py-3 text-sm text-muted-foreground">No custom KPIs yet.</p>}
          {kpis.data?.map((k) => (
            <div key={k.id} className="flex flex-wrap items-center gap-3 px-3 py-2">
              <span className="font-medium">{k.name}</span>
              <code className="text-sm text-muted-foreground">{k.formula}</code>
              <span className="text-xs text-muted-foreground">{FORMAT_LABEL[k.format]}</span>
              <span className="ml-auto flex gap-1">
                <Button variant="ghost" size="icon" className="size-8" aria-label={`Edit ${k.name}`}
                  onClick={() => { setError(null); setDraft({ ...k }); }}>
                  <Pencil className="size-4" />
                </Button>
                <Button variant="ghost" size="icon" className="size-8" aria-label={`Delete ${k.name}`}
                  onClick={async () => { if (await confirm(`Delete the "${k.name}" KPI?`)) remove.mutate(k.id); }}>
                  <Trash2 className="size-4" />
                </Button>
              </span>
            </div>
          ))}
        </div>

        {!draft ? (
          <Button size="sm" variant="outline" onClick={() => { setError(null); setDraft({ ...EMPTY }); }}>
            <Plus className="size-4" /> New KPI
          </Button>
        ) : (
          <form className="space-y-3 rounded-md border p-3" onSubmit={(e) => { e.preventDefault(); save.mutate(draft); }}>
            <div className="flex flex-wrap gap-3">
              <Input id="kpi-name" value={draft.name} onChange={(e) => setDraft({ ...draft, name: e.target.value })}
                placeholder="Name, e.g. Fixed costs" className="h-9 w-48" maxLength={64} required />
              <Input id="kpi-formula" ref={formulaRef} value={draft.formula}
                onChange={(e) => setDraft({ ...draft, formula: e.target.value })}
                placeholder="Formula, e.g. emi + insurance" className="h-9 min-w-56 flex-1 font-mono" maxLength={300} required />
              <select id="kpi-format" value={draft.format} aria-label="Show as"
                onChange={(e) => setDraft({ ...draft, format: e.target.value as KpiFormat })}
                className="h-9 rounded-md border bg-background px-2 text-sm">
                {(Object.keys(FORMAT_LABEL) as KpiFormat[]).map((f) => <option key={f} value={f}>{FORMAT_LABEL[f]}</option>)}
              </select>
            </div>
            <div className="flex flex-wrap items-center gap-1.5 text-sm">
              <span className="mr-1 text-muted-foreground">Insert:</span>
              {variables.data?.map((v) => (
                <button key={v.name} type="button" title={v.label} onClick={() => insert(v.name)}
                  className="rounded border px-2 py-0.5 font-mono text-xs hover:bg-accent">{v.name}</button>
              ))}
            </div>
            <Input id="kpi-description" value={draft.description ?? ''} maxLength={300}
              onChange={(e) => setDraft({ ...draft, description: e.target.value })}
              placeholder="Optional: what it means (shown when hovering the tile)" className="h-9" />
            {error && <p className="text-sm text-destructive">{error}</p>}
            <div className="flex gap-2">
              <Button type="submit" size="sm" disabled={save.isPending}>{draft.id ? 'Save' : 'Add KPI'}</Button>
              <Button type="button" size="sm" variant="ghost" onClick={() => { setDraft(null); setError(null); }}>Cancel</Button>
            </div>
          </form>
        )}
      </CardContent>
      {dialog}
    </Card>
  );
}
