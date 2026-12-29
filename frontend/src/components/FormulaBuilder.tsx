import { useState } from 'react';
import { Delete, Plus, RotateCcw, X } from 'lucide-react';
import type { KpiVariable } from '../lib/types';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { cn } from '@/lib/utils';
import { OP_LABEL, analyse, isValue, parseFormula, withoutValue, type Token } from '../lib/formula';

const OPS = [
  { v: '+', label: '+', title: 'plus' },
  { v: '-', label: '−', title: 'minus' },
  { v: '*', label: '×', title: 'times' },
  { v: '/', label: '÷', title: 'divided by' },
] as const;

/** Read-only chips for a saved formula, using each name's label. */
export function FormulaChips({ formula, variables, className }: { formula: string; variables: KpiVariable[]; className?: string }) {
  const label = new Map(variables.map((v) => [v.name, v.label]));
  return (
    <span className={cn('inline-flex flex-wrap items-center gap-1', className)}>
      {parseFormula(formula).map((k, i) => <Chip key={i} token={k} label={label} />)}
    </span>
  );
}

function Chip({ token, label }: { token: Token; label: Map<string, string> }) {
  if (token.t === 'var') {
    return <span className="rounded-md border bg-accent/60 px-1.5 py-0.5 text-xs font-medium">{label.get(token.v) ?? token.v}</span>;
  }
  if (token.t === 'num') return <span className="rounded-md border px-1.5 py-0.5 text-xs tabular-nums">{token.v}</span>;
  return <span className="px-0.5 text-sm font-semibold text-muted-foreground">{token.t === 'op' ? OP_LABEL[token.v] : token.t}</span>;
}

/** Builds a formula from options instead of free text: values come from a
 * list, operators from buttons, and only the moves that keep the formula
 * well-formed are enabled at each step (value, operator, value, ...). */
export function FormulaBuilder({ tokens, onChange, variables }: {
  tokens: Token[];
  onChange: (tokens: Token[]) => void;
  variables: KpiVariable[];
}) {
  const [num, setNum] = useState('');
  const known = new Set(variables.map((v) => v.name));
  const label = new Map(variables.map((v) => [v.name, v.label]));
  const state = analyse(tokens, known);
  // A part of the formula picked to be changed. Only like for like (a value for
  // a value), so the formula stays well-formed.
  const [picked, setPicked] = useState<number | null>(null);
  const current = picked === null ? undefined : tokens[picked];
  const valueNext = current ? isValue(current) : state.expectValue;
  const opNext = current ? current.t === 'op' : !state.expectValue;
  const change = (next: Token[]) => { onChange(next); setPicked(null); };
  const add = (k: Token) => change(current ? tokens.map((old, i) => (i === picked ? k : old)) : [...tokens, k]);
  const numValue = Number(num);
  const numOk = num.trim() !== '' && Number.isFinite(numValue) && numValue >= 0;
  const addNumber = () => { if (valueNext && numOk) { add({ t: 'num', v: numValue }); setNum(''); } };

  return (
    <div className="space-y-3">
      <div
        className={cn('flex min-h-11 flex-wrap items-center gap-1 rounded-md border px-2 py-1.5',
          state.complete ? 'border-emerald-500/50' : 'border-border')}
        aria-label="Formula"
      >
        {tokens.length === 0
          ? <span className="text-sm text-muted-foreground">Your formula appears here</span>
          : tokens.map((k, i) => (k.t === '(' || k.t === ')' ? <Chip key={i} token={k} label={label} /> : (
            <button key={i} type="button" aria-pressed={i === picked} title="Click to change"
              onClick={() => setPicked(i === picked ? null : i)}
              className={cn('rounded-md hover:ring-1 hover:ring-primary/50', i === picked && 'ring-2 ring-primary hover:ring-2 hover:ring-primary')}>
              <Chip token={k} label={label} />
            </button>
          )))}
        {state.expectValue && !current && <span className="ml-0.5 h-5 w-0.5 animate-pulse bg-primary" aria-hidden />}
      </div>

      <div className="flex flex-wrap items-start gap-x-6 gap-y-3">
        <div className="space-y-1.5">
          <div className="text-xs font-medium text-muted-foreground">Value</div>
          <div className="flex flex-wrap gap-1.5">
            {variables.map((v) => (
              <Button key={v.name} type="button" size="sm" variant="outline" title={v.hint}
                disabled={!valueNext} onClick={() => add({ t: 'var', v: v.name })}
                className={cn(v.kind === 'total' && 'font-semibold')}>
                {v.label}
              </Button>
            ))}
          </div>
          {/* Not a <form>: this sits inside the KPI editor's form, and forms can't nest. */}
          <div className="flex items-center gap-1.5">
            <Input id="kpi-number" type="number" min={0} step="any" inputMode="decimal" value={num}
              onChange={(e) => setNum(e.target.value)} placeholder="Number" className="h-8 w-28"
              onKeyDown={(e) => { if (e.key === 'Enter') { e.preventDefault(); addNumber(); } }}
              disabled={!valueNext} aria-label="Number to add" />
            <Button type="button" size="sm" variant="outline" disabled={!valueNext || !numOk} onClick={addNumber}>
              <Plus className="size-4" /> {current ? 'Use number' : 'Add number'}
            </Button>
          </div>
        </div>

        <div className="space-y-1.5">
          <div className="text-xs font-medium text-muted-foreground">Operator</div>
          <div className="flex flex-wrap gap-1.5">
            {OPS.map((o) => (
              <Button key={o.v} type="button" size="sm" variant="outline" className="w-10 text-base" title={o.title}
                aria-label={o.title} disabled={!opNext} onClick={() => add({ t: 'op', v: o.v })}>
                {o.label}
              </Button>
            ))}
            <Button type="button" size="sm" variant="outline" className="w-10" title="open bracket" aria-label="open bracket"
              disabled={!!current || !state.expectValue} onClick={() => add({ t: '(' })}>(</Button>
            <Button type="button" size="sm" variant="outline" className="w-10" title="close bracket" aria-label="close bracket"
              disabled={!!current || state.expectValue || state.open === 0} onClick={() => add({ t: ')' })}>)</Button>
          </div>
        </div>

        <div className="space-y-1.5">
          <div className="text-xs font-medium text-muted-foreground">Edit</div>
          <div className="flex flex-wrap gap-1.5">
            {isValue(current) && (
              <Button type="button" size="sm" variant="ghost" onClick={() => change(withoutValue(tokens, picked!))}>
                <X className="size-4" /> Remove
              </Button>
            )}
            <Button type="button" size="sm" variant="ghost" disabled={!tokens.length} onClick={() => change(tokens.slice(0, -1))}>
              <Delete className="size-4" /> Undo last
            </Button>
            <Button type="button" size="sm" variant="ghost" disabled={!tokens.length} onClick={() => change([])}>
              <RotateCcw className="size-4" /> Clear
            </Button>
          </div>
        </div>
      </div>

      <p className={cn('text-sm', state.complete && !current ? 'text-emerald-700 dark:text-emerald-400' : 'text-muted-foreground')}>
        {current ? `Pick another ${current.t === 'op' ? 'operator' : 'value'} to put here.`
          : state.complete ? 'Formula complete. Click any part to change it.' : state.problem}
      </p>
    </div>
  );
}
