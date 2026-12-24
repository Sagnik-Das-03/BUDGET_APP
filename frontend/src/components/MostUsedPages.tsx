import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { RotateCcw } from 'lucide-react';
import { api } from '@/lib/api';
import { PAGE_LABELS } from '@/components/NavBar';
import { useConfirmDialog } from '@/lib/useConfirmDialog';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Button } from '@/components/ui/button';

function ago(seconds: number | null): string {
  if (!seconds) return '';
  const days = Math.floor((Date.now() / 1000 - seconds) / 86400);
  return days <= 0 ? 'today' : days === 1 ? 'yesterday' : `${days} days ago`;
}

/** Settings > Most used pages: what this computer opens most, all profiles together. */
export function MostUsedPages() {
  const queryClient = useQueryClient();
  const { confirm, dialog } = useConfirmDialog();
  const pages = useQuery({ queryKey: ['pageVisits'], queryFn: api.pageVisits });
  const reset = useMutation({
    mutationFn: api.resetPageVisits,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['pageVisits'] }),
  });
  const rows = pages.data ?? [];
  const top = rows[0]?.count || 1;
  const total = rows.reduce((sum, p) => sum + p.count, 0);
  return (
    <Card>
      <CardHeader>
        <CardTitle>Most used pages</CardTitle>
        <CardDescription>
          How often each page was opened on this computer, all profiles together. Kept on this computer only, never synced.
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-1.5">
        {rows.length === 0 ? (
          <p className="text-sm text-muted-foreground">Nothing yet: pages are counted from now on.</p>
        ) : (
          <>
            {rows.map((p) => (
              <div key={p.path} className="grid grid-cols-[8rem_1fr_auto] items-center gap-3 text-sm">
                <span className="truncate">{PAGE_LABELS[p.path] ?? p.path}</span>
                <div className="h-2 overflow-hidden rounded-full bg-muted" title={`${Math.round((p.count / total) * 100)}% of all page opens`}>
                  <div className="h-full rounded-full bg-primary/70" style={{ width: `${(p.count / top) * 100}%` }} />
                </div>
                <span className="text-right text-xs tabular-nums text-muted-foreground">
                  {p.count} · {ago(p.last)}
                </span>
              </div>
            ))}
            <div className="mt-2 flex items-center justify-between text-xs text-muted-foreground">
              <span>{total} page opens in all</span>
              <Button
                size="sm" variant="ghost" disabled={reset.isPending}
                onClick={async () => { if (await confirm('Start counting from zero again?')) reset.mutate(); }}
              >
                <RotateCcw className="size-3.5" /> Reset
              </Button>
            </div>
          </>
        )}
      </CardContent>
      {dialog}
    </Card>
  );
}
