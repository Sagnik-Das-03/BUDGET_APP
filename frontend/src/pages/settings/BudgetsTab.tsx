import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { Lock, LockOpen } from 'lucide-react';
import { api } from '@/lib/api';
import { fmtMoney, fmtPct } from '@/lib/format';
import { convertTyped, goalBoxText, goalPercent, type GoalUnit } from '@/lib/goalInput';
import { budgetSplit, goalKind, KIND_LABEL, KIND_TEXT } from '@/lib/budgetSplit';
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from '@/components/ui/card';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';
import { GoalSplit } from '@/components/GoalSplit';
import { EnvelopeSets } from '@/components/EnvelopeSets';

/** The monthly Net Savings goal, and a goal per category (its envelope). */
export function BudgetsTab({ readOnly }: { readOnly: boolean }) {
  const queryClient = useQueryClient();
  const invalidate = (key: string) => queryClient.invalidateQueries({ queryKey: [key] });
  const savingsGoal = useQuery({ queryKey: ['savingsGoal'], queryFn: api.getSavingsGoal });
  const budgets = useQuery({ queryKey: ['budgets'], queryFn: api.listBudgets });
  const suggestions = useQuery({ queryKey: ['budgetSuggestions'], queryFn: api.budgetSuggestions });
  const categories = useQuery({ queryKey: ['categories'], queryFn: api.listCategories });
  const categoryGroups = useQuery({ queryKey: ['categoryGroups'], queryFn: api.listCategoryGroups });

  // The box shows the saved goal, again whenever it changes; the null start
  // also fills it on the first render, when the goal is already loaded.
  const [goalInput, setGoalInput] = useState('');
  const [shownGoal, setShownGoal] = useState<typeof savingsGoal.data | null>(null);
  if (shownGoal !== savingsGoal.data) {
    setShownGoal(savingsGoal.data);
    if (savingsGoal.data?.goal_amount) setGoalInput(String(savingsGoal.data.goal_amount));
  }
  const saveSavingsGoal = useMutation({
    mutationFn: (amount: number) => api.setSavingsGoal(amount),
    onSuccess: () => invalidate('savingsGoal'),
  });
  const clearSavingsGoal = useMutation({
    mutationFn: () => api.clearSavingsGoal(),
    onSuccess: () => { setGoalInput(''); invalidate('savingsGoal'); },
  });

  const setCategoryEssential = useMutation({
    mutationFn: ({ id, isEssential }: { id: number; isEssential: boolean }) => api.setCategoryEssential(id, isEssential),
    onSuccess: () => invalidate('categories'),
  });

  const [budgetInputs, setBudgetInputs] = useState<Record<string, string>>({});
  // Goals are saved as percents of the monthly budget; they can be typed as money too.
  const [goalUnit, setGoalUnit] = useState<GoalUnit>('percent');
  const [fixedRows, setFixedRows] = useState<Record<string, boolean>>({});
  // The monthly budget: goals are typed as a percent of it once there is one.
  const budgetBase = budgets.data?.base?.median || null;
  const saveBudget = useMutation({
    mutationFn: ({ category, value, fixed = false }: { category: string; value: number; fixed?: boolean }) =>
      api.setBudget(category, fixed ? { goal_amount: value, fixed: true } : budgetBase ? { goal_percent: value } : { goal_amount: value }),
    onSuccess: () => { invalidate('budgets'); invalidate('envelopes'); },
    // More than the monthly budget, all goals together (backend/app/api/budgets.py): says how much this one can be.
    onError: (err: Error) => alert(err.message),
  });
  const clearBudget = useMutation({
    mutationFn: (category: string) => api.clearBudget(category),
    onSuccess: () => { invalidate('budgets'); invalidate('envelopes'); },
  });

  const goalByCategory: Record<string, number> = {};
  const percentByCategory: Record<string, number | null> = {};
  const savedFixed: Record<string, boolean> = {};
  budgets.data?.goals.filter((b) => !b.period_key).forEach((b) => {
    goalByCategory[b.category] = b.goal_amount;
    percentByCategory[b.category] = b.goal_percent;
    savedFixed[b.category] = !!b.fixed;
  });
  // A fixed goal is typed and kept as money, whatever the income (the lock on its row).
  const isFixed = (category: string) => fixedRows[category] ?? savedFixed[category] ?? false;
  /** What's typed in the goal box: a percent once there's a budget, else an amount. */
  const goalText = (category: string) => {
    if (budgetBase) return goalBoxText(isFixed(category) ? 'money' : goalUnit, percentByCategory[category], goalByCategory[category]);
    return goalByCategory[category] ? String(goalByCategory[category]) : '';
  };
  const switchUnit = (unit: GoalUnit) => {
    if (!budgetBase || unit === goalUnit) return;
    setBudgetInputs(Object.fromEntries(Object.entries(budgetInputs).map(([c, v]) => [c, isFixed(c) ? v : convertTyped(v, unit, budgetBase)])));
    setGoalUnit(unit);
  };
  /** A suggestion (an amount) as it goes in the box: to the nearest half percent once there's a budget. */
  const suggestionText = (amount: number) => budgetBase && goalUnit === 'percent' ? String(Math.round(amount / budgetBase * 200) / 2) : String(amount);
  const plannedTotal = Object.values(goalByCategory).reduce((sum, v) => sum + v, 0);
  const split = categories.data ? budgetSplit(categories.data, goalByCategory, budgetBase) : [];
  const suggestedFor = new Map((suggestions.data ?? []).map((s) => [s.category, s] as const));
  // Categories the history has a figure for, with no goal and nothing typed in yet.
  const emptyWithSuggestion = [...suggestedFor.keys()].filter((c) => !goalByCategory[c] && !budgetInputs[c]);

  return <>
    <Card>
      <CardHeader>
        <CardTitle>Net Savings Goal</CardTitle>
        <CardDescription>A monthly target on overall Net Savings (Income minus true Expenses) - separate from per-category budgets.</CardDescription>
      </CardHeader>
      <CardContent className="flex flex-wrap items-center gap-2.5">
        <Input type="number" step="0.01" min="0" placeholder="e.g. 30000" className="w-36"
          value={goalInput} onChange={(e) => setGoalInput(e.target.value)} />
        <Button size="sm" onClick={() => {
          const v = parseFloat(goalInput);
          if (!v || v <= 0) { alert('Enter a goal amount greater than 0'); return; }
          saveSavingsGoal.mutate(v);
        }}>Save</Button>
        {savingsGoal.data?.goal_amount ? (
          <Button size="sm" variant="outline" onClick={() => clearSavingsGoal.mutate()}>Clear</Button>
        ) : null}
        <span className="text-xs text-muted-foreground">
          {savingsGoal.data?.goal_amount ? `Current goal: ${fmtMoney(savingsGoal.data.goal_amount)} / month` : 'No goal set'}
        </span>
      </CardContent>
    </Card>

    <Card>
      <CardHeader>
        <CardTitle>Budgets</CardTitle>
        <CardDescription>A monthly goal per category: its envelope. The Dashboard shows what's left in each and warns you when a category crosses 90% of its goal.</CardDescription>
        {budgets.data && (budgetBase ? (
          <p className="pt-1 text-sm">
            Monthly budget <span className="font-semibold tabular-nums">{fmtMoney(budgetBase)}</span>
            <span className="text-muted-foreground">
              {' '}- the median income of your last {budgets.data.base!.months.length} months
              (average {fmtMoney(budgets.data.base!.average)}). Goals are a percent of it, so they follow your income.
              {' '}Planned: <span className="tabular-nums">{fmtPct(plannedTotal / budgetBase)}</span>
              {' '}({fmtMoney(plannedTotal)}), {plannedTotal > budgetBase + 0.5
                ? <span className="font-medium text-destructive">over the budget by <span className="tabular-nums">{fmtMoney(plannedTotal - budgetBase)}</span></span>
                : <>not planned: <span className="tabular-nums">{fmtMoney(budgetBase - plannedTotal)}</span></>}.
            </span>
            {!readOnly && <span className="ml-2 inline-block align-middle"><EnvelopeSets /></span>}
          </p>
        ) : null)}
        {budgets.data && budgetBase && !readOnly && (
          <div className="flex items-center gap-2 pt-1 text-sm text-muted-foreground">
            <span id="goal-unit">Type goals as</span>
            <div className="flex gap-1 rounded-md bg-muted p-0.5" role="group" aria-labelledby="goal-unit">
              {(['percent', 'money'] as const).map((u) => (
                <button key={u} type="button" aria-pressed={goalUnit === u} onClick={() => switchUnit(u)}
                  className={`rounded px-2.5 py-0.5 text-xs ${goalUnit === u ? 'bg-background font-medium text-foreground shadow-sm' : ''}`}>
                  {u === 'percent' ? '% of budget' : 'Amount'}
                </button>
              ))}
            </div>
            <span>{goalUnit === 'money' ? 'Saved as its percent of the budget, so it follows your income.' : ''}
              {' '}The lock on a row fixes its amount instead (rent, a SIP).</span>
          </div>
        )}
        {plannedTotal > 0 && <GoalSplit parts={split} base={budgetBase} />}
        {budgets.data && !budgetBase && (
          <p className="pt-1 text-sm text-muted-foreground">
            There's no monthly budget yet: it needs income in 3 of the last 6 months. Set goals as amounts for now;
            they become percents of the budget once there is one.
          </p>
        )}
        {suggestedFor.size > 0 && (
          <div className="flex flex-wrap items-center gap-2 pt-1 text-sm text-muted-foreground">
            <span>"From your history" is your typical month of the last {suggestions.data?.[0]?.months ?? 6}, rounded up.</span>
            {emptyWithSuggestion.length > 0 && (
              <Button size="sm" variant="outline" onClick={() => setBudgetInputs((old) => ({
                ...old, ...Object.fromEntries(emptyWithSuggestion.map((c) => [c, suggestionText(suggestedFor.get(c)!.suggested)])),
              }))}>Fill the {emptyWithSuggestion.length} without a goal</Button>
            )}
          </div>
        )}
      </CardHeader>
      <CardContent className="px-0">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead className="pl-6">Category</TableHead>
              <TableHead title="Essential or discretionary spending (also on Categories & KPIs), or money kept">Kind</TableHead>
              {suggestedFor.size > 0 && <TableHead className="text-right">From your history</TableHead>}
              <TableHead className="text-right">{!budgetBase ? 'Monthly Goal' : goalUnit === 'money' ? 'Monthly Goal (amount)' : 'Monthly Goal (% of budget)'}</TableHead><TableHead className="pr-6"><span className="sr-only">Actions</span></TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {categories.data?.filter((c) => !c.is_income && !c.is_transfer).map((c) => {
              const goal = goalByCategory[c.name];
              const inputValue = budgetInputs[c.name] ?? goalText(c.name);
              const typed = parseFloat(inputValue);
              const fixed = isFixed(c.name);
              const unit: GoalUnit = fixed ? 'money' : goalUnit;
              return (
                <TableRow key={c.id}>
                  <TableCell className="pl-6">
                    <span className="mr-1.5 inline-block size-2.5 rounded-full align-middle ring-1 ring-border" style={{ background: c.color_hex }} /> {c.name}
                  </TableCell>
                  <TableCell className="text-sm">
                    {goalKind(c) === 'kept' ? (
                      <span className="text-muted-foreground">{categoryGroups.data?.find((g) => g.id === c.group_id)?.name ?? 'Kept'}</span>
                    ) : readOnly ? (
                      <span className={KIND_TEXT[goalKind(c)]}>{KIND_LABEL[goalKind(c)]}</span>
                    ) : (
                      <button type="button" className={`underline decoration-dotted underline-offset-2 ${KIND_TEXT[goalKind(c)]}`}
                        title="Click to flip: essential or discretionary spending"
                        aria-label={`${c.name}: ${KIND_LABEL[goalKind(c)]}, click to make it ${c.is_essential ? 'discretionary' : 'essential'}`}
                        disabled={setCategoryEssential.isPending}
                        onClick={() => setCategoryEssential.mutate({ id: c.id, isEssential: !c.is_essential })}>
                        {KIND_LABEL[goalKind(c)]}
                      </button>
                    )}
                  </TableCell>
                  {suggestedFor.size > 0 && (
                    <TableCell className="text-right text-sm text-muted-foreground">
                      {suggestedFor.has(c.name) ? (
                        <button type="button" className="tabular-nums underline decoration-dotted underline-offset-2 hover:text-foreground"
                          title={`Typical month ${fmtMoney(suggestedFor.get(c.name)!.typical)}, with spending in ${suggestedFor.get(c.name)!.months_with_spending} of the last ${suggestedFor.get(c.name)!.months}. Click to use it, then Save.`}
                          onClick={() => setBudgetInputs({ ...budgetInputs, [c.name]: suggestionText(suggestedFor.get(c.name)!.suggested) })}>
                          {fmtMoney(suggestedFor.get(c.name)!.suggested)}
                        </button>
                      ) : '–'}
                    </TableCell>
                  )}
                  <TableCell className="text-right">
                    <div className="flex items-center justify-end gap-2">
                      {budgetBase && typed > 0 && (
                        <span className="text-xs text-muted-foreground tabular-nums">
                          {unit === 'money' ? fmtPct(typed / budgetBase) : fmtMoney(budgetBase * typed / 100)}
                        </span>
                      )}
                      {!readOnly && (
                        <button type="button" aria-pressed={fixed}
                          aria-label={fixed ? `${c.name}: a fixed amount, click to make it follow your income` : `${c.name}: follows your income, click to fix the amount`}
                          title={fixed ? 'Fixed amount: stays the same whatever your income. Click to make it follow your income.'
                            : 'Follows your income. Click to fix the amount (rent, a SIP), then Save.'}
                          className={`rounded p-1 ${fixed ? 'text-foreground' : 'text-muted-foreground/60 hover:text-foreground'}`}
                          onClick={() => {
                            const to = !fixed;
                            const text = budgetInputs[c.name] ?? goalText(c.name);
                            const now = to ? 'money' : goalUnit;
                            setBudgetInputs({ ...budgetInputs, [c.name]: budgetBase && unit !== now ? convertTyped(text, now, budgetBase) : text });
                            setFixedRows({ ...fixedRows, [c.name]: to });
                          }}>
                          {fixed ? <Lock className="size-3.5" /> : <LockOpen className="size-3.5" />}
                        </button>
                      )}
                      {readOnly && fixed && <Lock className="size-3.5 text-muted-foreground" aria-label="A fixed amount" />}
                      <Input type="number" step={budgetBase && unit === 'percent' ? '0.5' : budgetBase ? '1' : '0.01'} min="0"
                        max={!budgetBase || fixed ? undefined : unit === 'money' ? String(budgetBase) : '100'}
                        className="w-24 text-right" placeholder="No goal" value={inputValue}
                        aria-label={budgetBase && unit === 'percent' ? `${c.name} goal, percent of the monthly budget` : `${c.name} goal amount`}
                        onChange={(e) => setBudgetInputs({ ...budgetInputs, [c.name]: e.target.value })} />
                      {budgetBase && <span className="w-3 text-sm text-muted-foreground" aria-hidden="true">{unit === 'percent' ? '%' : ''}</span>}
                    </div>
                  </TableCell>
                  <TableCell className="pr-6">
                    <div className="flex justify-end gap-1.5">
                      <Button size="sm" variant="outline" onClick={() => {
                        if (fixed) {
                          if (!(typed > 0)) { alert('Enter an amount above 0'); return; }
                          saveBudget.mutate({ category: c.name, value: typed, fixed: true });
                          return;
                        }
                        if (budgetBase) {
                          const got = goalPercent(typed, goalUnit, budgetBase);
                          if ('error' in got) { alert(got.error); return; }
                          saveBudget.mutate({ category: c.name, value: got.percent });
                          return;
                        }
                        if (!typed || typed <= 0) { alert('Enter a goal amount greater than 0'); return; }
                        saveBudget.mutate({ category: c.name, value: typed });
                      }}>Save</Button>
                      {goal ? <Button size="sm" variant="ghost" onClick={() => clearBudget.mutate(c.name)}>Clear</Button> : null}
                    </div>
                  </TableCell>
                </TableRow>
              );
            })}
          </TableBody>
        </Table>
      </CardContent>
    </Card>
  </>;
}
