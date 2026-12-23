import { fmtMoney } from '@/lib/format';
import { computeTotals } from '@/lib/transactionRows';
import type { Category, SavedView, Transaction } from '@/lib/types';
import { Card } from '@/components/ui/card';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';

const METRICS = ['count', 'income', 'expenses', 'savings', 'investments', 'net'] as const;

/** Two or more saved views side by side, one column each. */
export function CompareViewsTable({ views, results, categoryByName, investmentGroupId }: {
  views: SavedView[];
  /** The rows of each view, in the same order as `views`. */
  results: { data?: Transaction[]; isLoading: boolean }[];
  categoryByName: Map<string, Category>;
  investmentGroupId: number | undefined;
}) {
  const totals = views.map((_v, i) => computeTotals(results[i]?.data ?? [], categoryByName, investmentGroupId));
  return (
    <Card className="mb-4 py-0">
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>Metric</TableHead>
            {views.map((v) => <TableHead key={v.id} className="text-right">{v.name}</TableHead>)}
          </TableRow>
        </TableHeader>
        <TableBody>
          {METRICS.map((metric) => (
            <TableRow key={metric}>
              <TableCell className="capitalize">{metric}</TableCell>
              {views.map((v, i) => (
                <TableCell key={v.id} className="text-right tabular-nums">
                  {results[i]?.isLoading ? '…' : metric === 'count' ? totals[i].count : fmtMoney(totals[i][metric])}
                </TableCell>
              ))}
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </Card>
  );
}
