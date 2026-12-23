import { Check, TrendingDown, TrendingUp } from 'lucide-react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { api } from '../lib/api';
import { profileColors } from '../lib/profileColors';
import { useIsDark } from '@/lib/useIsDark';
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover';
import { fmtMoney, fmtPct } from '../lib/format';
import type { ProfileOverview } from '../lib/types';
import { Badge } from '@/components/ui/badge';
import { Card } from '@/components/ui/card';
import { cn } from '@/lib/utils';

/** `by` is already written out; nothing is shown for no change. */
function Change({ up, good, by }: { up: boolean; good: boolean; by: string }) {
  const Icon = up ? TrendingUp : TrendingDown;
  return (
    <span className={cn('inline-flex items-center gap-1 text-xs font-medium whitespace-nowrap', good ? 'text-emerald-600 dark:text-emerald-400' : 'text-destructive')}>
      <Icon className="size-3" aria-hidden /><span className="sr-only">{up ? 'up' : 'down'}</span>{by}
    </span>
  );
}

function Row({ label, now, before, p, upIsBad = false, net = false }: {
  label: string; now: number; before?: number; p: ProfileOverview; upIsBad?: boolean; net?: boolean;
}) {
  const diff = before === undefined ? 0 : now - before;
  // A percentage of nothing means nothing, nor does one of net savings, which
  // can be near zero or a loss: say the amount.
  const by = before && !net ? `${Math.round(Math.abs(diff / before) * 100)}%` : fmtMoney(Math.abs(diff), p.currency);
  return (
    <div className={cn('flex items-baseline justify-between gap-3', net && 'border-t pt-2 font-semibold')}>
      <dt className={cn('min-w-0 truncate', !net && 'text-muted-foreground')}>{label}</dt>
      <dd className="flex items-baseline gap-2 tabular-nums">
        {/[1-9]/.test(by) && <Change up={diff > 0} good={diff > 0 !== upIsBad} by={by} />}
        <span>{fmtMoney(now, p.currency)}</span>
      </dd>
    </div>
  );
}

/** The profile's dot; a button that picks its colour where editing is allowed. */
function ColorDot({ p, color, canPick }: { p: ProfileOverview; color?: string; canPick: boolean }) {
  const palette = profileColors(useIsDark());
  const queryClient = useQueryClient();
  const pick = useMutation({
    mutationFn: (slot: number | null) => api.setProfileColor(p.name, slot),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['accountView'] }),
  });
  const dot = <span className="block size-2.5 shrink-0 rounded-full bg-muted-foreground" style={color ? { backgroundColor: color } : undefined} aria-hidden />;
  if (!canPick) return dot;
  return (
    <Popover>
      <PopoverTrigger asChild>
        <button type="button" className="-m-1.5 rounded-full p-1.5 hover:bg-muted" title={`Colour of ${p.name}`} aria-label={`Colour of ${p.name}`}>{dot}</button>
      </PopoverTrigger>
      <PopoverContent className="w-auto p-2" align="start">
        <div className="grid grid-cols-4 gap-1.5" role="radiogroup" aria-label={`Colour of ${p.name}`}>
          {palette.map((c, slot) => (
            <button key={c} type="button" role="radio" aria-checked={p.color_slot === slot} aria-label={`Colour ${slot + 1}`}
              disabled={pick.isPending} onClick={() => pick.mutate(slot)}
              className="grid size-7 place-items-center rounded-full ring-offset-2 ring-offset-popover hover:ring-2 hover:ring-ring"
              style={{ backgroundColor: c }}>
              {p.color_slot === slot && <Check className="size-3.5 text-white" />}
            </button>
          ))}
        </div>
        <button type="button" disabled={pick.isPending || p.color_slot === null} onClick={() => pick.mutate(null)}
          className="mt-2 w-full rounded px-2 py-1 text-left text-xs text-muted-foreground hover:bg-muted disabled:opacity-50">
          Automatic (next free colour)
        </button>
        <p className="mt-1 max-w-[176px] px-2 text-[11px] text-muted-foreground">A colour another profile wears swaps with it.</p>
      </PopoverContent>
    </Popover>
  );
}

/** One profile's own figures. `groups`: the rows every card has, so that they line up. */
export function ProfileCard({ p, color, canPick = false, best, groups, moves }: {
  p: ProfileOverview; color?: string; canPick?: boolean; best: boolean; groups: { key: string; name: string }[];
  /** Whether any card has money moved in or out, so that the rows line up. */
  moves: { in: boolean; out: boolean };
}) {
  // Nothing at all back then is no comparison.
  const before = p.before && (p.before.income || p.before.expenses || p.before.moved_in || p.before.moved_out
    || p.before.groups.some((g) => g.total)) ? p.before : null;
  const points = p.savings_rate !== null && before && before.savings_rate !== null
    ? Math.round((p.savings_rate - before.savings_rate) * 100) : 0;
  const total = (of: { key: string; total: number }[], key: string) => of.find((g) => g.key === key)?.total ?? 0;

  return (
    <Card className="gap-3 px-5 py-4" role="group" aria-label={p.name}>
      <div>
        <div className="flex items-center gap-2">
          <ColorDot p={p} color={color} canPick={canPick} />
          <h2 className="min-w-0 flex-1 truncate text-sm font-semibold" title={p.name}>{p.name}</h2>
          {best && <Badge variant="secondary">Saves most</Badge>}
        </div>
        {p.tags.length > 0 && (
          <div className="mt-1.5 flex flex-wrap gap-1 pl-[18px]" aria-label="Tags">
            {p.tags.map((t) => <Badge key={t} variant="outline" className="h-5 px-1.5 text-[11px] font-normal">{t}</Badge>)}
          </div>
        )}
      </div>
      <div>
        <div className="flex flex-wrap items-baseline gap-x-2">
          <span className="text-2xl font-semibold">{p.savings_rate === null ? '–' : fmtPct(p.savings_rate)}</span>
          {points !== 0 && <Change up={points > 0} good={points > 0} by={`${Math.abs(points)} ${Math.abs(points) === 1 ? 'point' : 'points'}`} />}
        </div>
        <div className="text-xs text-muted-foreground">{p.savings_rate === null ? 'Nothing came in this period' : p.moved_in ? 'of income and money moved in, saved' : 'of income saved'}</div>
      </div>
      <dl className="flex flex-col gap-2 text-sm">
        <Row label="Income" now={p.income} before={before?.income} p={p} />
        <Row label="Expenses" now={p.expenses} before={before?.expenses} p={p} upIsBad />
        {moves.in && <Row label="Moved in" now={p.moved_in} before={before?.moved_in} p={p} />}
        {moves.out && <Row label="Moved out" now={p.moved_out} before={before?.moved_out} p={p} upIsBad />}
        {groups.map((g) => (
          <Row key={g.key} label={g.name} now={total(p.groups, g.key)} before={before ? total(before.groups, g.key) : undefined} p={p} />
        ))}
        <Row label="Net savings" now={p.net} before={before?.net} p={p} net />
        {p.balance !== null && p.balance !== undefined && (
          <div className="flex justify-between border-t pt-2" title="What its tracked accounts hold now">
            <dt className="text-muted-foreground">Balance now</dt><dd className="font-medium tabular-nums">{fmtMoney(p.balance, p.currency)}</dd>
          </div>
        )}
      </dl>
      <p className="mt-auto truncate text-xs text-muted-foreground">
        {p.top_category ? <>Most spent on <span className="text-foreground">{p.top_category.name}</span>, {fmtMoney(p.top_category.total, p.currency)}</> : 'Nothing spent'}
      </p>
    </Card>
  );
}
