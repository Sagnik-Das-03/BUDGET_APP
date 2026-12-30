import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { api } from '../lib/api';
import { fmtMs as ms } from '../lib/duration';
import type { TimingRow } from '../lib/types';
import { matches, nextSort, sortRows, type Sort } from '../lib/tableSort';
import { ArrowDown, ArrowUp, ArrowUpDown, Search } from 'lucide-react';
import { Input } from '@/components/ui/input';
import { cn } from '@/lib/utils';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { ToggleGroup, ToggleGroupItem } from '@/components/ui/toggle-group';
import { ReportProblem } from './ReportProblem';

const SHOWN = 8;

type Col = 'key' | 'count' | 'typical_ms' | 'slow_ms' | 'max_ms' | 'errors';
const COLS: { key: Col; label: string; title?: string }[] = [
  { key: 'count', label: 'Times' },
  { key: 'typical_ms', label: 'Typical', title: 'Half took this long or less' },
  { key: 'slow_ms', label: 'Slowest 5%', title: '95 in 100 took this long or less' },
  { key: 'max_ms', label: 'Slowest' },
  { key: 'errors', label: 'Failed' },
];

function SortHeader({ col, label, title, sort, onSort, right }: {
  col: Col; label: string; title?: string; sort: Sort<Col> | null; onSort: (c: Col) => void; right?: boolean;
}) {
  const on = sort?.key === col;
  const Icon = !on ? ArrowUpDown : sort.dir === 'asc' ? ArrowUp : ArrowDown;
  return (
    <th className={cn('py-1 pr-3 font-medium last:pr-0', right && 'text-right')}
      aria-sort={on ? (sort.dir === 'asc' ? 'ascending' : 'descending') : 'none'}>
      <button type="button" title={title} onClick={() => onSort(col)}
        className={cn('inline-flex items-center gap-1 rounded hover:text-foreground', on && 'text-foreground')}>
        {label}<Icon className={cn('size-3', !on && 'opacity-40')} aria-hidden="true" />
      </button>
    </th>
  );
}

function Section({ title, what, rows }: { title: string; what: string; rows: TimingRow[] }) {
  const [all, setAll] = useState(false);
  const [search, setSearch] = useState('');
  const [sort, setSort] = useState<Sort<Col> | null>(null);
  if (!rows.length) return <p className="text-sm text-muted-foreground">{title}: nothing yet.</p>;
  const found = sortRows(
    rows.filter((r) => matches(`${r.key} ${r.last_error?.what ?? ''}`, search)), sort,
    (r, key) => (key === 'key' ? r.key : r[key]),
  );
  const shown = all || search ? found : found.slice(0, SHOWN);
  const onSort = (c: Col) => setSort(nextSort(sort, c, c !== 'key'));
  return (
    <div>
      <div className="mb-1 flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-sm font-semibold">{title}</h2>
        <div className="relative">
          <Search className="pointer-events-none absolute left-2 top-1/2 size-3.5 -translate-y-1/2 text-muted-foreground" aria-hidden="true" />
          <Input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search"
            aria-label={`Search ${title}`} className="h-8 w-48 pl-7 text-sm" />
        </div>
      </div>
      {/* Reached with Tab, so a keyboard can scroll it sideways on a phone. */}
      <div className="overflow-x-auto" tabIndex={0} role="region" aria-label={title}>
        <table className="w-full text-sm">
          <thead className="text-left text-xs text-muted-foreground">
            <tr>
              <SortHeader col="key" label={what} sort={sort} onSort={onSort} />
              {COLS.map((c) => <SortHeader key={c.key} col={c.key} label={c.label} title={c.title} sort={sort} onSort={onSort} right />)}
            </tr>
          </thead>
          <tbody>
            {shown.map((r) => (
              <tr key={r.key} className="border-t align-top">
                <td className="py-1 pr-3">
                  <span className="font-mono text-xs">{r.key}</span>
                  {r.last_error && (
                    <p className="text-xs text-destructive">
                      Last, {new Date(r.last_error.at * 1000).toLocaleString()}: {r.last_error.what}
                    </p>
                  )}
                </td>
                <td className="py-1 pr-3 text-right tabular-nums">{r.count}</td>
                <td className="py-1 pr-3 text-right tabular-nums">{ms(r.typical_ms)}</td>
                <td className="py-1 pr-3 text-right tabular-nums">{ms(r.slow_ms)}</td>
                <td className="py-1 pr-3 text-right tabular-nums">{ms(r.max_ms)}</td>
                <td className="py-1 text-right tabular-nums">
                  <span className={r.errors ? 'font-semibold text-destructive' : ''}>{r.errors}</span>
                  {r.refused > 0 && <span className="block text-xs text-muted-foreground" title="Turned away on purpose: not logged in, not found">{r.refused} turned away</span>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {found.length === 0 && <p className="py-2 text-sm text-muted-foreground">Nothing matches “{search}”.</p>}
      </div>
      {!search && found.length > SHOWN && (
        <Button size="sm" variant="ghost" className="-ml-3 mt-1" onClick={() => setAll(!all)}>
          {all ? 'Show fewer' : `Show all ${found.length}`}
        </Button>
      )}
    </div>
  );
}

/** On the Admin page: how long the app, the Sheets sync and the AI take, and
 *  what failed, here and on a linked phone. Kept on this computer for 7 days,
 *  never sent anywhere. */
export function SpeedCard() {
  const [days, setDays] = useState(1);
  const timings = useQuery({ queryKey: ['timings', days], queryFn: () => api.timings(days), refetchInterval: 60_000 });
  const t = timings.data;
  return (
    <Card>
      <CardHeader>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <CardTitle className="text-sm font-semibold">Speed and errors</CardTitle>
          <div className="flex flex-wrap items-center gap-2">
            <ReportProblem />
            <ToggleGroup type="single" size="sm" variant="outline" value={String(days)} onValueChange={(v) => v && setDays(Number(v))}>
              <ToggleGroupItem value="1">Today</ToggleGroupItem>
              <ToggleGroupItem value="7">7 days</ToggleGroupItem>
            </ToggleGroup>
          </div>
        </div>
        <CardDescription>
          How long the app, the Google Sheets sync and the AI take, and what failed, slowest first. A linked phone
          sends what failed on it over the link. Kept on this computer for 7 days, never sent anywhere.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-5">
        {timings.error && <p className="text-sm text-destructive">{(timings.error as Error).message}</p>}
        {t && (
          <>
            <Section title="The app" what="Request" rows={t.request} />
            <Section title="Google Sheets sync" what="Profile" rows={t.sync} />
            <Section title="AI" what="Feature · model" rows={t.ai} />
            {!!t.phone?.length && <Section title="Phone" what="Phone · what failed" rows={t.phone} />}
          </>
        )}
      </CardContent>
    </Card>
  );
}
