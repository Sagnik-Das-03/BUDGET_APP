import { AI_OFF_NOTE, useCapabilities } from '../lib/useCapabilities';
import { ShareRules } from '../components/ShareRules';
import { useEffect, useMemo, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import ReactECharts from '@/lib/echarts';
import type { EChartsOption } from 'echarts';
import { Check, ChevronRight, GraduationCap, HelpCircle, PenLine, Scale, SearchCheck, Square, Trash2, X, type LucideIcon } from 'lucide-react';
import { api } from '../lib/api';
import type { AiRule, Training as TrainingData, TrainingState, TrainingWord } from '../lib/types';
import { usePalette } from '../lib/usePalette';
import { useIsDark } from '@/lib/useIsDark';
import { chartTheme } from '@/lib/chartTheme';
import { cn } from '@/lib/utils';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { ToggleGroup, ToggleGroupItem } from '@/components/ui/toggle-group';

const STEPS: { key: NonNullable<TrainingState['step']>; name: string; what: string; Icon: LucideIcon }[] = [
  { key: 'write', name: 'Write', what: 'The model writes everyday words for a few of your categories', Icon: PenLine },
  { key: 'check', name: 'Check', what: 'It is asked about each word again, without being told the answer', Icon: SearchCheck },
  { key: 'weigh', name: 'Weigh', what: 'Every rule is compared with your transactions', Icon: Scale },
  { key: 'ask', name: 'Ask you', what: 'You settle the words it is unsure about', Icon: HelpCircle },
];

const LOOKS: Record<TrainingWord['state'], { look: string; says: (w: TrainingWord) => string }> = {
  written: { look: 'border-dashed text-muted-foreground', says: () => 'not checked yet' },
  checking: { look: 'animate-pulse border-primary text-primary', says: () => 'being checked' },
  known: { look: 'bg-muted text-muted-foreground', says: () => 'understood before this round' },
  learned: { look: 'border-emerald-300 bg-emerald-50 text-emerald-900 dark:border-emerald-900 dark:bg-emerald-950/50 dark:text-emerald-200', says: () => 'learned' },
  unsure: { look: 'border-amber-300 bg-amber-50 text-amber-900 dark:border-amber-900 dark:bg-amber-950/50 dark:text-amber-200', says: (w) => (w.other ? `unsure: maybe ${w.other}` : 'unsure') },
  answered: { look: 'border-primary bg-accent text-accent-foreground', says: (w) => (w.answer ? `you said ${w.answer}` : 'you said none of them') },
};

/** Seconds left, counted down here between two answers of the server. */
function useSecondsLeft(state: TrainingState): number | null {
  const [left, setLeft] = useState<number | null>(null);
  useEffect(() => {
    const by = state.answer_by;
    if (!by) return;
    const offset = state.now - Date.now() / 1000; // its clock against this one, as of this answer
    const tick = () => setLeft(Math.max(0, Math.round(by - Date.now() / 1000 - offset)));
    tick();
    const timer = setInterval(tick, 500);
    return () => clearInterval(timer);
  }, [state.answer_by, state.now]);
  return state.answer_by ? left : null;
}

/** What has come through each step so far. */
function counts(words: TrainingWord[]): Record<string, string> {
  const n = (...states: TrainingWord['state'][]) => words.filter((w) => states.includes(w.state)).length;
  const open = n('written', 'checking');
  return {
    write: `${words.length} words`, check: `${words.length - open} of ${words.length} checked`,
    weigh: `${n('learned')} learned`, ask: `${n('unsure')} unsure, ${n('answered')} settled`,
  };
}

function Steps({ state }: { state: TrainingState }) {
  const at = STEPS.findIndex((s) => s.key === state.step);
  const through = state.words?.length ? counts(state.words) : null;
  return (
    <ol className="grid gap-2 sm:grid-cols-4 sm:gap-6">
      {STEPS.map(({ key, name, what, Icon }, i) => {
        const now = state.running && i === at, done = state.running && i < at;
        return (
          <li key={key} aria-current={now ? 'step' : undefined} className={cn('relative rounded-lg border p-3 transition-colors', now && 'border-primary bg-accent', done && 'border-emerald-300 dark:border-emerald-900')}>
            {/* The way to the next step; words run along it while they come through. */}
            {i < STEPS.length - 1 && (
              <span aria-hidden className={cn('absolute top-1/2 -right-6 hidden h-0.5 w-6 overflow-hidden sm:block', done ? 'bg-emerald-400' : 'bg-border')}>
                {now && <span className="block size-full animate-[slide_1s_linear_infinite] bg-primary motion-reduce:animate-none" />}
              </span>
            )}
            <div className="flex items-center gap-2 text-sm font-semibold">
              {done ? <Check className="size-4 text-emerald-700" /> : <Icon className={cn('size-4', now && 'animate-pulse text-primary')} />} {name}
            </div>
            <p className="mt-1 text-xs text-muted-foreground">{what}</p>
            {through && (now || done || !state.running) && <p className="mt-1.5 text-xs font-medium tabular-nums">{through[key]}</p>}
          </li>
        );
      })}
    </ol>
  );
}

function Log({ lines }: { lines: NonNullable<TrainingState['log']> }) {
  return (
    <div>
      <p className="mb-1.5 text-xs font-semibold text-muted-foreground">What is happening</p>
      <ol aria-live="polite" className="max-h-44 space-y-1 overflow-y-auto rounded-lg border bg-muted/40 p-3 text-xs">
        {[...lines].reverse().map((l) => (
          <li key={`${l.at}${l.text}`} className="flex gap-2">
            <span className="shrink-0 tabular-nums text-muted-foreground">{new Date(l.at * 1000).toLocaleTimeString()}</span>
            {l.good === null ? <ChevronRight className="mt-px size-3.5 shrink-0 text-muted-foreground" /> : l.good ? <Check className="mt-px size-3.5 shrink-0 text-emerald-700" /> : <HelpCircle className="mt-px size-3.5 shrink-0 text-amber-700" />}
            <span>{l.text}</span>
          </li>
        ))}
      </ol>
    </div>
  );
}

function Words({ words }: { words: TrainingWord[] }) {
  const groups = [...new Set(words.map((w) => w.group))];
  return (
    <div className="grid gap-3 sm:grid-cols-3">
      {groups.map((g) => (
        <div key={g}>
          <p className="mb-1.5 text-xs font-semibold text-muted-foreground">{g}</p>
          <div className="flex flex-wrap gap-1.5">
            {words.filter((w) => w.group === g).map((w) => (
              <span key={w.key} title={LOOKS[w.state].says(w)} className={cn('rounded-full border px-2.5 py-1 text-xs', LOOKS[w.state].look)}>
                {w.text}<span className="sr-only">, {LOOKS[w.state].says(w)}</span>
              </span>
            ))}
          </div>
        </div>
      ))}
    </div>
  );
}

function Question({ word, categories, busy, onAnswer }: { word: TrainingWord; categories: string[]; busy: boolean; onAnswer: (category: string | null) => void }) {
  const likely = [...new Set([word.meant, word.other].filter((c): c is string => !!c))];
  return (
    <li className="flex flex-wrap items-center gap-2 rounded-lg border p-3">
      <span className="mr-auto text-sm">What does <b>{word.text}</b> mean?</span>
      {likely.map((c) => <Button key={c} size="sm" variant="outline" disabled={busy} onClick={() => onAnswer(c)}>{c}</Button>)}
      <select
        aria-label={`Another category for ${word.text}`} value="" disabled={busy} onChange={(e) => onAnswer(e.target.value)}
        className="h-8 rounded-md border bg-background px-2 text-sm"
      >
        <option value="" disabled>Another…</option>
        {categories.filter((c) => !likely.includes(c)).map((c) => <option key={c}>{c}</option>)}
      </select>
      <Button size="sm" variant="ghost" disabled={busy} onClick={() => onAnswer(null)}>None</Button>
    </li>
  );
}

function RoundsChart({ rounds }: { rounds: TrainingData['rounds'] }) {
  const t = chartTheme(useIsDark());
  const palette = usePalette();
  const option = useMemo<EChartsOption>(() => {
    const share = (n: number, of: number) => (of ? Math.round((n / of) * 100) : 0);
    const bar = { type: 'bar' as const, barMaxWidth: 22, barGap: '10%' };
    return {
      backgroundColor: 'transparent', textStyle: { color: t.text }, animationDuration: 250,
      tooltip: {
        trigger: 'axis', confine: true, axisPointer: { type: 'shadow' }, backgroundColor: t.tooltipBg, borderColor: t.tooltipBorder, textStyle: { color: t.text },
        formatter: (items) => {
          const i = (Array.isArray(items) ? items[0] : items).dataIndex, r = rounds[i];
          return `Round ${i + 1}, ${r.words} words, ${Math.round(r.seconds)} s<br>Understood before: <b>${r.before}</b><br>After: <b>${r.after}</b>`;
        },
      },
      legend: { top: 0, left: 0, itemWidth: 10, itemHeight: 10, textStyle: { color: t.muted } },
      grid: { left: 4, right: 8, top: 34, bottom: 4, containLabel: true },
      xAxis: { type: 'category', data: rounds.map((_, i) => `${i + 1}`), axisTick: { show: false }, axisLine: { lineStyle: { color: t.grid } }, axisLabel: { color: t.muted } },
      yAxis: { type: 'value', min: 0, max: 100, interval: 25, splitLine: { lineStyle: { color: t.grid } }, axisLabel: { color: t.muted, formatter: '{value}%' } },
      series: [
        { ...bar, name: 'Understood before the round', data: rounds.map((r) => share(r.before, r.words)), itemStyle: { color: palette.goal, borderRadius: [4, 4, 0, 0] } },
        { ...bar, name: 'After it', data: rounds.map((r) => share(r.after, r.words)), itemStyle: { color: palette.cashSavings, borderRadius: [4, 4, 0, 0] } },
      ],
    };
  }, [rounds, t, palette.goal, palette.cashSavings]);
  return <ReactECharts option={option} className="w-full" style={{ height: 240 }} notMerge />;
}

const evidence = (r: AiRule) => {
  const parts = [
    r.said !== null && (r.said ? 'You confirmed it' : 'You said no'),
    r.model[0] + r.model[1] > 0 && `model ${r.model[0]} for, ${r.model[1]} against`,
    r.transactions[0] + r.transactions[1] > 0 && `transactions ${r.transactions[0]} for, ${r.transactions[1]} against`,
    r.uses > 0 && `used ${r.uses}×`,
  ].filter(Boolean);
  return parts.join(' · ');
};

function Rule({ rule, busy, onYes, onNo, onForget }: { rule: AiRule; busy: boolean; onYes: () => void; onNo: () => void; onForget: () => void }) {
  return (
    <li className={cn('grid grid-cols-[1fr_auto] items-center gap-x-3 gap-y-1 py-2.5 sm:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)_auto]', !rule.used && 'opacity-60')}>
      <div className="min-w-0">
        <p className="flex flex-wrap items-center gap-1.5 text-sm">
          <b>{rule.phrase}</b> <ChevronRight className="size-3.5 text-muted-foreground" aria-label="means" />
          <span className="size-2.5 rounded-full" style={{ background: rule.color }} /> {rule.category}
          {!rule.used && <Badge variant="outline">not used</Badge>}
        </p>
        <p className="text-xs text-muted-foreground">{evidence(rule)}</p>
      </div>
      <div className="order-last col-span-2 flex items-center gap-2 sm:order-none sm:col-span-1" title={`Weight ${Math.round(rule.weight * 100)}%. Used from 60%.`}>
        <div className="h-2 flex-1 overflow-hidden rounded-full bg-muted">
          <div className="h-full rounded-full transition-[width]" style={{ width: `${rule.weight * 100}%`, background: rule.color }} />
        </div>
        <span className="w-9 text-right text-xs tabular-nums text-muted-foreground">{Math.round(rule.weight * 100)}%</span>
      </div>
      <div className="flex gap-1">
        <Button size="icon-sm" variant="ghost" aria-label={`${rule.phrase} means ${rule.category}: right`} title="Right" disabled={busy || rule.said === true} onClick={onYes}><Check /></Button>
        <Button size="icon-sm" variant="ghost" aria-label={`${rule.phrase} means ${rule.category}: wrong`} title="Wrong, don't use it" disabled={busy || rule.said === false} onClick={onNo}><X /></Button>
        <Button size="icon-sm" variant="ghost" aria-label={`Forget ${rule.phrase}`} title="Forget it" disabled={busy} onClick={onForget}><Trash2 /></Button>
      </div>
    </li>
  );
}

export function Training() {
  const users = useQuery({ queryKey: ['users'], queryFn: () => api.listUsers() });
  const isAdmin = users.data?.some((u) => u.is_active && u.is_admin) ?? false;
  const profiles = users.data?.filter((u) => !u.is_admin) ?? [];
  const [chosen, setChosen] = useState('');
  const ai = useCapabilities().aiFor('query_parse');
  if (!users.data) return null;

  return (
    <div className="space-y-5">
      {ai === 'off' && <p className="rounded-md border px-4 py-3 text-sm text-muted-foreground">{AI_OFF_NOTE}</p>}
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">AI training</h1>
          <p className="mt-1 text-sm text-muted-foreground">
            Teaches a profile which words mean which category. Search, Ask, quick add and category suggestions then know them at once, without waiting for the model.
          </p>
        </div>
        {isAdmin && (
          <select
            aria-label="Profile to train" value={chosen} onChange={(e) => setChosen(e.target.value)}
            className="h-9 rounded-md border bg-background px-2 text-sm"
          >
            <option value="" disabled>Choose a profile</option>
            {profiles.map((u) => <option key={u.username} value={u.username}>{u.username}{u.account && u.account !== u.username ? ` (${u.account})` : ''}</option>)}
          </select>
        )}
      </div>
      {isAdmin && !chosen
        ? <Card><CardContent className="text-sm text-muted-foreground">Every profile learns on its own, because everyone uses other words. Choose one to train it and see what it knows.</CardContent></Card>
        : <ProfileTraining key={chosen} profile={isAdmin ? chosen : undefined} />}
    </div>
  );
}

function ProfileTraining({ profile }: { profile?: string }) {
  // Without a model there's nothing to train with: the button says so, rather than failing.
  const noModel = useCapabilities().aiFor('query_parse') === 'off';
  const queryClient = useQueryClient();
  const [rounds, setRounds] = useState('1');
  const training = useQuery({ queryKey: ['training', profile], queryFn: () => api.training(profile), refetchInterval: (q) => (q.state.data?.state.running ? 1500 : 15_000) });
  const show = (data: TrainingData) => queryClient.setQueryData(['training', profile], data);
  const again = () => queryClient.invalidateQueries({ queryKey: ['training'] });
  const start = useMutation({ mutationFn: () => api.startTraining(Number(rounds), profile), onSuccess: show });
  const stop = useMutation({ mutationFn: () => api.stopTraining(profile), onSuccess: again });
  const goOn = useMutation({ mutationFn: () => api.continueTraining(profile), onSuccess: again });
  const answer = useMutation({ mutationFn: ({ text, category, wrong }: { text: string; category: string | null; wrong?: boolean }) => api.answerTraining(text, category, profile, wrong), onSuccess: show });
  const forget = useMutation({ mutationFn: (id: number) => api.forgetRule(id, profile), onSuccess: show });
  const state: TrainingState = training.data?.state ?? { running: false, now: 0 };
  const left = useSecondsLeft(state);

  if (training.isError) return <p className="text-sm text-destructive">{(training.error as Error).message}</p>;
  if (!training.data) return <p className="text-sm text-muted-foreground">Loading…</p>;
  const { rules, rounds: past, categories } = training.data;
  const words = state.words ?? [];
  const unsure = words.filter((w) => w.state === 'unsure');
  const open = !state.running || state.step === 'ask' ? unsure : [];
  const busy = answer.isPending || forget.isPending;
  const failed = start.error ?? stop.error ?? answer.error ?? forget.error;

  return (
    <>
      <Card>
        <CardHeader>
          <div className="flex flex-wrap items-center gap-3">
            <CardTitle className="mr-auto flex items-center gap-2">
              <GraduationCap className="size-4 text-primary" />
              {state.running ? `Round ${state.round} of ${state.rounds}` : 'Train'}
            </CardTitle>
            {state.running ? (
              <Button variant="outline" size="sm" disabled={stop.isPending} onClick={() => stop.mutate()}><Square className="size-3.5" /> Stop</Button>
            ) : (
              <>
                <ToggleGroup type="single" variant="outline" value={rounds} onValueChange={(v) => v && setRounds(v)} aria-label="How many rounds">
                  {['1', '3', '5'].map((n) => <ToggleGroupItem key={n} value={n} className="px-3 text-sm">{n} {n === '1' ? 'round' : 'rounds'}</ToggleGroupItem>)}
                </ToggleGroup>
                <Button disabled={start.isPending || state.elsewhere || noModel}
                  onClick={() => start.mutate()}>Start training</Button>
              </>
            )}
          </div>
          <CardDescription>
            {state.elsewhere ? 'Another profile is training now.' : 'A round takes a few minutes. You can use other pages meanwhile; other AI answers may be slower.'}
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <Steps state={state} />
          {words.length > 0 && <Words words={words} />}
          {!!state.log?.length && <Log lines={state.log} />}
          {open.length > 0 && (
            <div className="space-y-2">
              <div className="flex flex-wrap items-center gap-2 text-sm">
                <span className="mr-auto font-semibold">{open.length} to settle</span>
                {left !== null && (
                  <>
                    <span className="text-muted-foreground tabular-nums">Goes on in {left} s</span>
                    <Button size="sm" variant="outline" onClick={() => goOn.mutate()}>Go on now</Button>
                  </>
                )}
              </div>
              <ul className="space-y-2">
                {open.map((w) => (
                  <Question
                    key={w.key} word={w} busy={busy} categories={categories}
                    onAnswer={(category) => answer.mutate({ text: w.text, category })}
                  />
                ))}
              </ul>
            </div>
          )}
          {(failed || state.error) && <p className="text-sm text-destructive">{failed ? (failed as Error).message : `Training stopped: ${state.error}`}</p>}
        </CardContent>
      </Card>

      {past.length > 0 && (
        <Card>
          <CardHeader>
            <CardTitle className="text-sm font-semibold">Words understood without the model</CardTitle>
            <CardDescription>Each round tests new words, so "before" shows how well the rules already cover words nobody taught them.</CardDescription>
          </CardHeader>
          <CardContent><RoundsChart rounds={past} /></CardContent>
        </Card>
      )}

      <Card>
        <CardHeader>
          <CardTitle className="text-sm font-semibold">What it has learned ({rules.filter((r) => r.used).length} in use)</CardTitle>
          <CardDescription>A rule is used from a weight of 60%. Your answer is final; otherwise the model and your transactions decide.</CardDescription>
        </CardHeader>
        <CardContent>
          {rules.length === 0
            ? <p className="text-sm text-muted-foreground">Nothing yet. Start a round, or search for something in your own words.</p>
            : (
              <ul className="divide-y">
                {rules.map((r) => (
                  <Rule
                    key={r.id} rule={r} busy={busy} onForget={() => forget.mutate(r.id)}
                    onYes={() => answer.mutate({ text: r.phrase, category: r.category })}
                    onNo={() => answer.mutate({ text: r.phrase, category: r.category, wrong: true })}
                  />
                ))}
              </ul>
            )}
        </CardContent>
      </Card>
      <ShareRules profile={profile} inUse={rules.filter((r) => r.used).length} />
    </>
  );
}
