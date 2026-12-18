import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { api } from '../lib/api';
import { fmtMoney, fmtMoneyExact, fmtPct } from '../lib/format';
import type { RangeKey } from '../lib/types';
import { useCapabilities } from '../lib/useCapabilities';
import { AccountSync } from '../components/AccountSync';
import { CategoryChart } from '../components/CategoryChart';
import { RangeToggle } from '../components/RangeToggle';
import { TrendChart } from '../components/TrendChart';
import { Badge } from '@/components/ui/badge';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';

const RANGE_LABEL: Record<RangeKey, string> = {
  this_week: 'This Week', this_month: 'This Month', this_year: 'This Year', all_time: 'All Time',
};

function Tile({ label, value, sub }: { label: string; value: string; sub?: string }) {
  return (
    <Card className="min-w-[150px] flex-1 py-0">
      <CardContent className="px-4 py-3.5">
        <div className="truncate text-[11px] font-semibold tracking-wide text-muted-foreground uppercase">{label}</div>
        <div className="mt-1 text-xl font-semibold tabular-nums">{value}</div>
        {sub && <div className="text-xs text-muted-foreground">{sub}</div>}
      </CardContent>
    </Card>
  );
}

export function AccountView() {
  const { readOnly } = useCapabilities();
  const [range, setRange] = useState<RangeKey>('this_month');
  const view = useQuery({ queryKey: ['accountView', range], queryFn: () => api.accountView(range), retry: false });
  const data = view.data;

  return (
    <div>
      <div className="mb-5 flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">All profiles</h1>
          <p className="text-sm text-muted-foreground">
            {data ? `Account ${data.account}: ${data.profiles.length} profile${data.profiles.length === 1 ? '' : 's'} added up` : 'Your whole account, added up'}
          </p>
        </div>
        <RangeToggle value={range} onChange={setRange} />
      </div>

      {view.isError && <Card><CardContent className="text-sm text-destructive">{(view.error as Error).message}</CardContent></Card>}
      {data && (
        <div className="flex flex-col gap-4">
          <div className="flex flex-wrap gap-3">
            <Tile label="Income" value={fmtMoney(data.total.income)} />
            <Tile label="Expenses" value={fmtMoney(data.total.expenses)} />
            {data.total.groups.filter((g) => !g.counts_as_expense && g.total > 0).map((g) => (
              <Tile key={g.key} label={g.name} value={fmtMoney(g.total)} />
            ))}
            <Tile label="Net savings" value={fmtMoney(data.total.net)} sub={data.total.income ? `${fmtPct(data.total.savings_rate)} of income` : undefined} />
          </div>

          <Card className="gap-0 py-0">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead className="pl-6">Profile</TableHead>
                  <TableHead className="text-right">Income</TableHead>
                  <TableHead className="text-right">Expenses</TableHead>
                  <TableHead className="text-right">Net savings</TableHead>
                  <TableHead className="pr-6 text-right">Saved</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {data.profiles.map((p) => (
                  <TableRow key={p.name}>
                    <TableCell className="pl-6 font-medium">{p.name}</TableCell>
                    <TableCell className="text-right tabular-nums">{fmtMoney(p.income)}</TableCell>
                    <TableCell className="text-right tabular-nums">{fmtMoney(p.expenses)}</TableCell>
                    <TableCell className="text-right tabular-nums">{fmtMoney(p.net)}</TableCell>
                    <TableCell className="pr-6 text-right tabular-nums">{p.income ? fmtPct(p.savings_rate) : '–'}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
            <p className="border-t px-6 py-2.5 text-xs text-muted-foreground">
              Money moved between your own profiles counts in both, as income in one and spending in the other.
            </p>
          </Card>

          {!readOnly && <AccountSync />}

          <div className="grid gap-4 *:min-w-0 lg:grid-cols-2">
            <TrendChart data={data.trend} height={300} />
            <CategoryChart tree={data.categories} rangeLabel={RANGE_LABEL[range]} height={300} />
          </div>

          <Card className="gap-0 py-0">
            <CardHeader className="py-4"><CardTitle className="text-sm font-semibold">Latest transactions</CardTitle></CardHeader>
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead className="pl-6">Date</TableHead>
                  <TableHead>Description</TableHead>
                  <TableHead>Profile</TableHead>
                  <TableHead>Category</TableHead>
                  <TableHead className="pr-6 text-right">Amount</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {data.recent.map((t) => (
                  <TableRow key={`${t.profile}/${t.transaction_id}`}>
                    <TableCell className="pl-6 whitespace-nowrap">{t.date}</TableCell>
                    <TableCell>{t.description}</TableCell>
                    <TableCell><Badge variant="secondary">{t.profile}</Badge></TableCell>
                    <TableCell>{t.category}</TableCell>
                    <TableCell className="pr-6 text-right tabular-nums">
                      {t.transaction_type === 'Income' ? '+' : ''}{fmtMoneyExact(t.amount)}
                    </TableCell>
                  </TableRow>
                ))}
                {data.recent.length === 0 && (
                  <TableRow><TableCell colSpan={5} className="py-8 text-center text-muted-foreground">Nothing in this period.</TableCell></TableRow>
                )}
              </TableBody>
            </Table>
          </Card>
        </div>
      )}
    </div>
  );
}
