import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { api } from '../lib/api';
import { fmtMs as ms } from '../lib/duration';
import type { TimingRow } from '../lib/types';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { ToggleGroup, ToggleGroupItem } from '@/components/ui/toggle-group';

const SHOWN = 8;

function Section({ title, what, rows }: { title: string; what: string; rows: TimingRow[] }) {
  const [all, setAll] = useState(false);
  if (!rows.length) return <p className="text-sm text-muted-foreground">{title}: nothing yet.</p>;
  const shown = all ? rows : rows.slice(0, SHOWN);
  return (
    <div>
      <h2 className="mb-1 text-sm font-semibold">{title}</h2>
      {/* Reached with Tab, so a keyboard can scroll it sideways on a phone. */}
      <div className="overflow-x-auto" tabIndex={0} role="region" aria-label={title}>
        <table className="w-full text-sm">
          <thead className="text-left text-xs text-muted-foreground">
            <tr>
              <th className="py-1 pr-3 font-medium">{what}</th>
              <th className="py-1 pr-3 text-right font-medium">Times</th>
              <th className="py-1 pr-3 text-right font-medium" title="Half took this long or less">Typical</th>
              <th className="py-1 pr-3 text-right font-medium" title="95 in 100 took this long or less">Slowest 5%</th>
              <th className="py-1 pr-3 text-right font-medium">Slowest</th>
              <th className="py-1 text-right font-medium">Failed</th>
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
      </div>
      {rows.length > SHOWN && (
        <Button size="sm" variant="ghost" className="mt-1" onClick={() => setAll(!all)}>
          {all ? 'Show fewer' : `Show all ${rows.length}`}
        </Button>
      )}
    </div>
  );
}

/** On the Admin page: how long the app, the Sheets sync and the AI take, and
 *  what failed. Kept on this computer for 7 days, never sent anywhere. */
export function SpeedCard() {
  const [days, setDays] = useState(1);
  const timings = useQuery({ queryKey: ['timings', days], queryFn: () => api.timings(days), refetchInterval: 60_000 });
  const t = timings.data;
  return (
    <Card>
      <CardHeader>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <CardTitle className="text-sm font-semibold">Speed and errors</CardTitle>
          <ToggleGroup type="single" size="sm" variant="outline" value={String(days)} onValueChange={(v) => v && setDays(Number(v))}>
            <ToggleGroupItem value="1">Today</ToggleGroupItem>
            <ToggleGroupItem value="7">7 days</ToggleGroupItem>
          </ToggleGroup>
        </div>
        <CardDescription>
          How long the app, the Google Sheets sync and the AI take, and what failed, slowest first. Kept on this
          computer for 7 days, never sent anywhere.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-5">
        {timings.error && <p className="text-sm text-destructive">{(timings.error as Error).message}</p>}
        {t && (
          <>
            <Section title="The app" what="Request" rows={t.request} />
            <Section title="Google Sheets sync" what="Profile" rows={t.sync} />
            <Section title="AI" what="Feature · model" rows={t.ai} />
          </>
        )}
      </CardContent>
    </Card>
  );
}
