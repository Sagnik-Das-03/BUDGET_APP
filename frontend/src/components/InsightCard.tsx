import { useQuery } from '@tanstack/react-query';
import { useEffect, useState } from 'react';
import { ChevronUp, Sparkles } from 'lucide-react';
import { api, type DateBounds } from '../lib/api';
import { useElapsedSeconds } from '../lib/useElapsedSeconds';
import { useLastDuration } from '../lib/useLastDuration';
import { ModelBadge } from './ModelBadge';
import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';

interface InsightProps {
  range: string;
  dateBounds?: DateBounds;
  label: string;
}

// One detailed explanation covering both the overall picture and any unusual
// transactions. Kept as a manually-triggered useQuery (not useMutation),
// keyed on the period, so it lives in the shared QueryClient cache: leaving
// the page and coming back keeps the generation, and the chip (which starts
// it) and the panel (which shows it) read the same result without sharing
// any state of their own.
function useInsight({ range, dateBounds, label }: InsightProps) {
  return useQuery({
    queryKey: ['insight', range, dateBounds?.date_from, dateBounds?.date_to],
    queryFn: () => api.insight(range, dateBounds, label),
    enabled: false,
    retry: false,
    gcTime: 30 * 60 * 1000, // these are expensive to generate - keep them around a while
  });
}

/** Compact launcher sized like the metric chips it sits beside. */
export function InsightChip(props: InsightProps) {
  const insight = useInsight(props);
  const elapsed = useElapsedSeconds(insight.isFetching);
  return (
    <Card className="min-w-[230px] flex-1 py-0">
      <CardContent className="flex items-center gap-3 px-4 py-3">
        <div className="flex size-9 shrink-0 items-center justify-center rounded-full bg-accent text-primary">
          <Sparkles className="size-4" />
        </div>
        <div className="min-w-0 flex-1">
          <div className="truncate text-[11px] font-semibold tracking-wide text-muted-foreground uppercase">
            AI Explain — {props.label}
          </div>
          <div className="truncate text-xs text-muted-foreground">
            {insight.isFetching ? `Thinking… ${elapsed}s` : insight.data ? 'Shown below' : 'Summary + anything unusual'}
          </div>
        </div>
        <Button
          size="sm" variant="outline" className="shrink-0"
          disabled={insight.isFetching}
          onPointerDown={(e) => e.stopPropagation()}
          onClick={() => insight.refetch()}
        >
          {insight.isFetching ? '…' : insight.data ? 'Regenerate' : 'Generate'}
        </Button>
      </CardContent>
    </Card>
  );
}

/** The explanation itself, full width under the metrics row - rendered only
 * once there's something to show, so the row stays compact until then. */
export function InsightPanel(props: InsightProps) {
  const insight = useInsight(props);
  const elapsed = useElapsedSeconds(insight.isFetching);
  const duration = useLastDuration(insight.isFetching);
  const [open, setOpen] = useState(true);
  useEffect(() => { if (insight.isFetching) setOpen(true); }, [insight.isFetching]);

  if (!insight.isFetching && !insight.isError && !insight.data) return null;

  return (
    <Card className="mb-5 py-0">
      <CardContent className="px-5 py-4">
        <div className="flex items-center gap-2.5">
          <Sparkles className="size-4 text-primary" />
          <span className="text-sm font-semibold">Explain — {props.label}</span>
          <ModelBadge task="summarize" />
          {!insight.isFetching && duration !== null && (
            <span className="text-xs text-muted-foreground">· generated in {duration.toFixed(1)}s</span>
          )}
          <Button size="sm" variant="ghost" className="ml-auto h-7 px-2" onClick={() => setOpen(!open)}
            aria-expanded={open} aria-label={open ? 'Collapse explanation' : 'Expand explanation'}>
            <ChevronUp className={`size-4 transition-transform ${open ? '' : 'rotate-180'}`} />
          </Button>
        </div>
        {open && (
          <div className="mt-2">
            {insight.isFetching && (
              <p className="text-sm text-muted-foreground">
                Thinking… {elapsed}s elapsed — a detailed explanation can take up to a minute or more on the local model.
              </p>
            )}
            {insight.isError && !insight.isFetching && (
              <p className="text-sm text-destructive">{(insight.error as Error).message}</p>
            )}
            {!insight.isFetching && !insight.isError && insight.data && (
              <p className="whitespace-pre-line text-sm leading-relaxed">{insight.data.insight}</p>
            )}
          </div>
        )}
      </CardContent>
    </Card>
  );
}
