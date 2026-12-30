import { AI_OFF_NOTE, useCapabilities } from '../lib/useCapabilities';
import { useQuery } from '@tanstack/react-query';
import { useState } from 'react';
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
// the page and coming back keeps the generation, and the button (which starts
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

/** Starts the explanation, from the top of the page. */
export function InsightButton(props: InsightProps) {
  const ai = useCapabilities().aiFor('summarize');
  if (ai === 'off') {
    return (
      <Button size="sm" variant="outline" className="gap-1.5 text-xs opacity-50" aria-disabled title={AI_OFF_NOTE}
        onClick={() => window.alert(AI_OFF_NOTE)}>
        <Sparkles className="size-3.5" /> AI Explain
      </Button>
    );
  }
  return ai === 'ready' ? <ReadyInsightButton {...props} /> : null;
}

function ReadyInsightButton(props: InsightProps) {
  const insight = useInsight(props);
  const elapsed = useElapsedSeconds(insight.isFetching);
  return (
    <Button
      size="sm" variant="outline" className="gap-1.5 text-xs"
      disabled={insight.isFetching}
      title={`Explain ${props.label}, and point out anything unusual`}
      onClick={() => insight.refetch()}
    >
      <Sparkles className="size-3.5 text-primary" />
      {insight.isFetching ? `Thinking… ${elapsed}s` : insight.data ? 'Explain again' : 'AI Explain'}
    </Button>
  );
}

/** The explanation itself, full width - rendered only once there's
 * something to show. */
export function InsightPanel(props: InsightProps) {
  return useCapabilities().aiFor('summarize') === 'ready' ? <ReadyInsightPanel {...props} /> : null;
}

function ReadyInsightPanel(props: InsightProps) {
  const insight = useInsight(props);
  const elapsed = useElapsedSeconds(insight.isFetching);
  const duration = useLastDuration(insight.isFetching);
  const [open, setOpen] = useState(true);
  const [wasFetching, setWasFetching] = useState(insight.isFetching);
  if (wasFetching !== insight.isFetching) {  // a new answer coming: open again
    setWasFetching(insight.isFetching);
    if (insight.isFetching) setOpen(true);
  }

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
