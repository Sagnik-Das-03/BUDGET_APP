import { useQuery } from '@tanstack/react-query';
import { Store } from 'lucide-react';
import { api, type DateBounds } from '../lib/api';
import { fmtMoney, fmtPct } from '../lib/format';
import { MASK } from '../lib/mask';
import { useLocalStorage } from '../lib/useLocalStorage';
import { ChartTypeToggle } from './ChartTypeToggle';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';

const BY = [{ type: 'money', label: 'By money' }, { type: 'visits', label: 'By visits' }];

/** Where the money goes: the merchants most spent at, or most often. A
 *  category says what it was for; this says where. */
export function MerchantsCard({ range, dateBounds, revealed }: { range: string; dateBounds?: DateBounds; revealed: boolean }) {
  const [by, setBy] = useLocalStorage('dashboard.merchants.by', 'money');
  const found = useQuery({
    queryKey: ['merchants', range, dateBounds?.date_from, dateBounds?.date_to, by],
    queryFn: () => api.merchants(range, by as 'money' | 'visits', dateBounds),
  });
  const items = found.data?.items ?? [];
  const money = (v: number) => (revealed ? fmtMoney(v) : MASK);
  const widest = Math.max(1, ...items.map((i) => (by === 'visits' ? i.visits : i.total)));

  return (
    <Card>
      <CardHeader className="gap-2">
        <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 pr-14">
          <CardTitle className="flex items-center gap-2 text-sm font-semibold"><Store className="size-4 text-primary" /> Merchants</CardTitle>
          <ChartTypeToggle value={by} onChange={setBy} options={BY} />
        </div>
        {!!found.data?.merchants && (
          <p className="text-sm text-muted-foreground">
            {found.data.merchants} place{found.data.merchants === 1 ? '' : 's'} for {money(found.data.spent)} of spending
            {found.data.merchants > items.length && <>, the top {items.length} here</>}.
          </p>
        )}
      </CardHeader>
      <CardContent>
        {!items.length ? (
          <p className="py-6 text-center text-sm text-muted-foreground">{found.isPending ? 'Loading…' : 'No spending in this period.'}</p>
        ) : (
          <table className="w-full text-sm">
            <thead className="text-xs text-muted-foreground">
              <tr className="border-b">
                <th className="py-2 text-left font-normal">Merchant</th>
                <th className="hidden w-1/4 py-2 font-normal sm:table-cell" aria-label="Bar" />
                <th className="py-2 text-right font-normal">Visits</th>
                <th className="py-2 text-right font-normal">Average</th>
                <th className="py-2 text-right font-normal">Spent</th>
                <th className="py-2 text-right font-normal">Share</th>
              </tr>
            </thead>
            <tbody className="divide-y">
              {items.map((i) => (
                <tr key={`${i.merchant}-${i.category}`} title={`Mostly ${i.category}, last on ${i.last}`}>
                  <td className="max-w-[220px] truncate py-2 pr-2">
                    {i.merchant}
                    <span className="ml-1.5 text-xs text-muted-foreground">{i.category}</span>
                  </td>
                  <td className="hidden py-2 pr-3 sm:table-cell" aria-hidden>
                    <div className="h-2 rounded-full bg-primary/70" style={{ width: `${((by === 'visits' ? i.visits : i.total) / widest) * 100}%` }} />
                  </td>
                  <td className="py-2 text-right tabular-nums">{i.visits}</td>
                  <td className="py-2 text-right tabular-nums">{money(i.average)}</td>
                  <td className="py-2 text-right font-medium tabular-nums">{money(i.total)}</td>
                  <td className="py-2 text-right tabular-nums text-muted-foreground">{fmtPct(i.share)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </CardContent>
    </Card>
  );
}
