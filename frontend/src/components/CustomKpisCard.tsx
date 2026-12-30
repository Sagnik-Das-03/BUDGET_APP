import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect, useRef, useState } from 'react';
import { useLocation } from 'react-router-dom';
import { Pencil, Plus, Trash2 } from 'lucide-react';
import { api } from '../lib/api';
import { formulaKey } from '../lib/formulaKey';
import { currencySymbol, fmtKpi } from '../lib/format';
import { useConfirmDialog } from '../lib/useConfirmDialog';
import type { KpiDefinition, KpiFormat, KpiPreview } from '../lib/types';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { FormulaBuilder, FormulaChips } from './FormulaBuilder';
import { analyse, formulaFromTokens, parseFormula, type Token } from '../lib/formula';

type Draft = { id?: number; name: string; tokens: Token[]; format: KpiFormat; description: string };
const EMPTY: Draft = { name: '', tokens: [], format: 'money', description: '' };
const FORMATS: KpiFormat[] = ['money', 'pct_of_income', 'percent'];
const formatLabel = (f: KpiFormat) => ({ money: `${currencySymbol()} amount`, pct_of_income: '% of income', percent: '%' })[f];

// Offered while their groups exist and no KPI adds up the same yet, in any order.
const READY_MADE: Omit<KpiDefinition, 'id'>[] = [
  { name: 'Fixed costs', formula: 'emi + insurance', format: 'money', description: 'What goes out every month whatever you do: EMI and insurance.' },
  { name: 'Fixed cost share', formula: '( emi + insurance ) / income', format: 'percent', description: 'How much of your income is already promised to EMI and insurance.' },
  { name: 'Left over', formula: 'income - expenses - savings - investment', format: 'money', description: 'What remains after all spending, savings and investments.' },
  { name: 'Investment rate', formula: 'investment / income', format: 'percent', description: 'How much of your income you invest.' },
  { name: 'Set aside per spending', formula: '( savings + investment ) / expenses', format: 'percent', description: 'Savings and investments compared with what you spend. Above 100% you set aside more than you spend.' },
];

const toDraft = (k: KpiDefinition): Draft => ({
  id: k.id, name: k.name, tokens: parseFormula(k.formula), format: k.format, description: k.description ?? '',
});

/** What the tile will show, before it is saved. */
function Result({ preview, format, onFormat }: { preview: KpiPreview; format: KpiFormat; onFormat: (f: KpiFormat) => void }) {
  const hint = preview.is_share && format !== 'percent' ? { text: 'This is already a share, not an amount.', to: 'percent' as const }
    : !preview.is_share && format === 'percent' ? { text: 'This is an amount. A % needs a division, such as Savings ÷ Income.', to: 'pct_of_income' as const }
    : null;
  return (
    <div className="space-y-2 rounded-md bg-muted/50 px-3 py-2.5" aria-live="polite">
      {!(hint && format === 'percent') && (
        <dl className="flex flex-wrap gap-x-8 gap-y-2">
          {([['This month', preview.this_month], ['Last month', preview.last_month]] as const).map(([label, r]) => (
            <div key={label}>
              <dt className="text-xs text-muted-foreground">{label}</dt>
              <dd className={r.error ? 'text-sm text-muted-foreground' : 'text-lg font-semibold tabular-nums'}>{r.error ?? fmtKpi(r.value, format)}</dd>
            </div>
          ))}
        </dl>
      )}
      {hint && (
        <p className="flex flex-wrap items-center gap-2 text-sm text-muted-foreground">
          {hint.text}
          <Button type="button" size="sm" variant="outline" onClick={() => onFormat(hint.to)}>Show as {formatLabel(hint.to)}</Button>
        </p>
      )}
    </div>
  );
}

// Formulas are built from options (FormulaBuilder), never typed, and the
// server still validates every one (app/dashboard/kpi_formula.py) as a second check.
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
  const linkedId = Number(/^#kpi-(\d+)$/.exec(hash)?.[1]);
  const linked = linkedId ? kpis.data?.find((x) => x.id === linkedId) : undefined;
  const [openedFor, setOpenedFor] = useState('');
  if (linked && openedFor !== hash) {  // once per link, not again when the list reloads
    setOpenedFor(hash);
    setError(null);
    setDraft(toDraft(linked));
  }
  useEffect(() => {
    if (linked) requestAnimationFrame(() => cardRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' }));
  }, [hash, !!linked]);  // eslint-disable-line react-hooks/exhaustive-deps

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

  const known = new Set(vars.map((v) => v.name));
  const complete = !!draft && analyse(draft.tokens, known).complete;
  const formula = complete ? formulaFromTokens(draft.tokens) : '';
  const format = draft?.format ?? 'money';
  const preview = useQuery({
    queryKey: ['kpiPreview', formula, format], queryFn: () => api.kpiPreview(formula, format),
    enabled: complete, retry: false, placeholderData: keepPreviousData,
  });
  const notAShare = format === 'percent' && preview.data?.is_share === false;
  const ready = complete && !!draft.name.trim() && !notAShare;

  const taken = new Set(kpis.data?.map((k) => formulaKey(k.formula)));
  const readyMade = READY_MADE.filter((k) => !taken.has(formulaKey(k.formula)) && analyse(parseFormula(k.formula), known).complete);

  return (
    <Card ref={cardRef} id="custom-kpis">
      <CardHeader>
        <CardTitle>Custom KPIs</CardTitle>
        <CardDescription>
          Each KPI becomes a dashboard tile, worked out for whatever period the dashboard shows. Build its formula from
          values and operators, e.g. Income − Savings − Investments, or (EMI + Insurance) ÷ Income shown as %.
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
          <div className="flex flex-wrap items-center gap-2">
            <Button size="sm" variant="outline" onClick={() => { setError(null); setDraft({ ...EMPTY }); }}>
              <Plus className="size-4" /> New KPI
            </Button>
            {readyMade.length > 0 && <span className="ml-2 text-xs text-muted-foreground">Or start from</span>}
            {readyMade.map((k) => (
              <Button key={k.name} size="sm" variant="secondary" title={k.description ?? undefined}
                onClick={() => { setError(null); setDraft({ ...toDraft({ ...k, id: 0 }), id: undefined }); }}>
                {k.name}
              </Button>
            ))}
          </div>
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
            {complete && (preview.isError
              ? <p className="text-sm text-destructive">{(preview.error as Error).message}</p>
              : preview.data && <Result preview={preview.data} format={format} onFormat={(f) => setDraft({ ...draft, format: f })} />)}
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
