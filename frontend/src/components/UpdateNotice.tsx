import { useEffect, useRef } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ArrowUpCircle, LoaderCircle } from 'lucide-react';
import { api } from '../lib/api';
import { Button } from '@/components/ui/button';

const reloadPage = () => window.location.reload();

/** The installed Windows app: a newer version, one click away. Nothing shows
 *  otherwise. The setup closes the app and starts the new one, so this keeps
 *  asking until another version answers, then loads its page. */
export function UpdateNotice({ reload = reloadPage }: { reload?: () => void }) {
  const queryClient = useQueryClient();
  const start = useMutation({
    mutationFn: api.installUpdate,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['update'] }),
  });
  const update = useQuery({
    queryKey: ['update'], queryFn: api.updateStatus, retry: false, staleTime: 60 * 60 * 1000,
    refetchInterval: (q) => (['downloading', 'installing'].includes(q.state.data?.step ?? '') ? 1000 : 6 * 60 * 60 * 1000),
  });
  const check = useMutation({
    mutationFn: api.checkForUpdate,
    onSuccess: (d) => queryClient.setQueryData(['update'], d),
  });
  const { current, latest, step, progress, error, can_check } = update.data ?? {};
  const first = useRef<string | undefined>(undefined);
  useEffect(() => {
    if (!current) return;
    if (first.current && first.current !== current) reload();
    first.current ??= current;
  }, [current, reload]);

  if (!latest) {
    if (!can_check) return null;
    // Up to date as far as the last look knows: ask now, on request.
    return (
      <div className="flex flex-col gap-0.5 px-1 text-xs">
        <button type="button" disabled={check.isPending} onClick={() => check.mutate()}
          className="w-fit text-muted-foreground underline underline-offset-2 hover:text-foreground">
          {check.isPending ? 'Checking for updates…' : 'Check for updates'}
        </button>
        {check.isSuccess && <span className="text-muted-foreground">Up to date ({current})</span>}
        {check.isError && <span className="text-destructive">{(check.error as Error).message}</span>}
      </div>
    );
  }
  const working = step === 'downloading' || step === 'installing';
  const problem = step === 'failed' ? error : start.isError ? (start.error as Error).message : null;
  return (
    <div className="flex flex-col gap-1.5 rounded-md border p-2.5 text-xs" role="status">
      <span className="flex items-center gap-1.5 font-medium">
        {working ? <LoaderCircle className="size-3.5 animate-spin" /> : <ArrowUpCircle className="size-3.5" />}
        {step === 'downloading' ? `Downloading ${latest}: ${Math.round((progress ?? 0) * 100)}%`
          : step === 'installing' ? `Installing ${latest}` : `${latest} is available`}
      </span>
      {working
        ? <span className="text-muted-foreground">The app closes for a moment, then this page comes back by itself.</span>
        : <Button size="sm" className="h-7 text-xs" disabled={start.isPending} onClick={() => start.mutate()}>
            {problem ? 'Try again' : 'Update'}
          </Button>}
      {problem && !working && <span className="text-destructive">{problem}</span>}
    </div>
  );
}
