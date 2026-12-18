import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect, useRef, useState } from 'react';
import { useLocation } from 'react-router-dom';
import { Pencil, Plus, Trash2 } from 'lucide-react';
import { api } from '../lib/api';
import { currencySymbol } from '../lib/format';
import { useConfirmDialog } from '../lib/useConfirmDialog';
import type { KpiDefinition, KpiFormat } from '../lib/types';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { FormulaBuilder, FormulaChips, analyse, formulaFromTokens, parseFormula, type Token } from './FormulaBuilder';

type Draft = { id?: number; name: string; tokens: Token[]; format: KpiFormat; description: string };
const EMPTY: Draft = { name: '', tokens: [], format: 'money', description: '' };
const FORMATS: KpiFormat[] = ['money', 'pct_of_income'];
const formatLabel = (f: KpiFormat) => (f === 'money' ? `${currencySymbol()} amount` : '% of income');

const toDraft = (k: KpiDefinition): Draft => ({
  id: k.id, name: k.name, tokens: parseFormula(k.formula), format: k.format, description: k.description ?? '',
});

// Formulas are built from options (FormulaBuilder), never typed, and the
// server still validates every one (app/kpi_formula.py) as a second check.
export function CustomKpisCard() {
  const queryClient = useQueryClient();
  const { confirm, dialog } = useConfirmDialog();
  const kpis = useQuery({ queryKey: ['kpis'], queryFn: api.listKpis });
  const variables = useQuery({ queryKey: ['kpiVariables'], queryFn: api.kpiVariables });
  const vars = variables.data ?? [];
  const [draft, setDraft] = useState<Draft | null>(null);
  const [error, setError] = useState<string | null>(null);
  const cardRef = useRef<HTMLDivElement>(null);
  const { hash } = useLocation();

  // A tile's gear icon links here as /settings#kpi-<id>: open that KPI's
  // editor and bring it into view once the list has loaded.
  useEffect(() => {
    const id = Number(/^#kpi-(\d+)$/.exec(hash)?.[1]);
    const k = id ? kpis.data?.find((x) => x.id === id) : undefined;
    if (!k) return;
    setError(null);
    setDraft(toDraft(k));
    requestAnimationFrame(() => cardRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' }));
  }, [hash, kpis.data]);

  const done = () => { setDraft(null); setError(null); queryClient.invalidateQueries(); };
  const save = useMutation({
    mutationFn: (d: Draft) => {
      const body = { name: d.name.trim(), formula: formulaFromTokens(d.tokens), format: d.format, description: d.description.trim() || null };
      return d.id ? api.updateKpi(d.id, body) : api.createKpi(body);
    },
    onSuccess: done,
    onError: (e: Error) => setError(e.message),
  });
  const remove = useMutation({ mutationFn: (id: number) => api.deleteKpi(id), onSuccess: done });

  const ready = !!draft && !!draft.name.trim() && analyse(draft.tokens, new Set(vars.map((v) => v.name))).complete;

  return (
    <Card ref={cardRef} id="custom-kpis">
      <CardHeader>
        <CardTitle>Custom KPIs</CardTitle>
        <CardDescription>
          Each KPI becomes a dashboard tile, worked out for whatever period the dashboard shows. Build its formula from
          values and operators, e.g. Income − Savings − Investments, or (EMI + Insurance) ÷ Income shown as a % of income.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        <div className="divide-y rounded-md border">
          {kpis.data?.length === 0 && <p className="px-3 py-3 text-sm text-muted-foreground">No custom KPIs yet.</p>}
          {kpis.data?.map((k) => (
            <div key={k.id} className="flex flex-wrap items-center gap-3 px-3 py-2">
              <span className="font-medium">{k.name}</span>
              <FormulaChips formula={k.formula} variables={vars} />
              <span className="text-xs text-muted-foreground">{formatLabel(k.format)}</span>
              <span className="ml-auto flex gap-1">
                <Button variant="ghost" size="icon" className="size-8" aria-label={`Edit ${k.name}`}
                  onClick={() => { setError(null); setDraft(toDraft(k)); }}>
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
          <form className="space-y-4 rounded-md border p-3" onSubmit={(e) => { e.preventDefault(); if (ready) save.mutate(draft); }}>
            <div className="flex flex-wrap gap-3">
              <Input id="kpi-name" value={draft.name} onChange={(e) => setDraft({ ...draft, name: e.target.value })}
                placeholder="Name, e.g. Fixed costs" className="h-9 w-56" maxLength={64} required />
              <select id="kpi-format" value={draft.format} aria-label="Show as"
                onChange={(e) => setDraft({ ...draft, format: e.target.value as KpiFormat })}
                className="h-9 rounded-md border bg-background px-2 text-sm">
                {FORMATS.map((f) => <option key={f} value={f}>Show as {formatLabel(f)}</option>)}
              </select>
            </div>
            <FormulaBuilder tokens={draft.tokens} variables={vars} onChange={(tokens) => setDraft({ ...draft, tokens })} />
            <Input id="kpi-description" value={draft.description} maxLength={300}
              onChange={(e) => setDraft({ ...draft, description: e.target.value })}
              placeholder="Optional: what it means (shown when hovering the tile)" className="h-9" />
            {error && <p className="text-sm text-destructive">{error}</p>}
            <div className="flex gap-2">
              <Button type="submit" size="sm" disabled={!ready || save.isPending}>{draft.id ? 'Save' : 'Add KPI'}</Button>
              <Button type="button" size="sm" variant="ghost" onClick={() => { setDraft(null); setError(null); }}>Cancel</Button>
            </div>
          </form>
        )}
      </CardContent>
      {dialog}
    </Card>
  );
}
