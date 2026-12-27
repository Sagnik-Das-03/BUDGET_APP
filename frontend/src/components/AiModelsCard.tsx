import { useRef, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { CheckCircle2, Download, LoaderCircle, Trash2, Upload } from 'lucide-react';
import { api } from '../lib/api';
import type { AiModel, AiModels } from '../lib/types';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Button } from '@/components/ui/button';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';

const gb = (bytes: number) => `${(bytes / 1024 ** 3).toFixed(bytes < 1024 ** 3 ? 2 : 1)} GB`;
const OFF = '__off__';

/** On the Admin page: the local AI's models, for the whole app (backend/app/llm/models_store.py).
 *  Download one from Hugging Face, or upload a copy you have, then say which does what. */
export function AiModelsCard() {
  const queryClient = useQueryClient();
  const models = useQuery({
    queryKey: ['aiModels'], queryFn: api.aiModels,
    refetchInterval: (q) => (q.state.data?.models.some((m) => m.busy) ? 1000 : false),
  });
  const show = (d: AiModels) => {
    queryClient.setQueryData(['aiModels'], d);
    queryClient.invalidateQueries({ queryKey: ['llmStatus'] });  // the AI parts turn on or off
  };
  const download = useMutation({ mutationFn: api.downloadModel, onSuccess: show });
  const remove = useMutation({ mutationFn: api.removeModel, onSuccess: show });
  const choose = useMutation({ mutationFn: ({ task, model }: { task: string; model: string | null }) => api.chooseTaskModel(task, model), onSuccess: show });
  const [uploading, setUploading] = useState<{ key: string; share: number } | null>(null);
  const upload = useMutation({
    mutationFn: ({ key, file }: { key: string; file: File }) =>
      api.uploadModel(key, file, (share) => setUploading({ key, share })),
    onMutate: ({ key }) => setUploading({ key, share: 0 }),
    onSettled: () => setUploading(null),
    onSuccess: show,
  });
  const picker = useRef<HTMLInputElement>(null);
  const [pickFor, setPickFor] = useState<AiModel | null>(null);

  const data = models.data;
  if (!data) return null;
  const here = data.models.filter((m) => m.here);
  const name = (key: string) => data.models.find((m) => m.key === key)?.name ?? key;
  const taskName = (task: string) => data.tasks.find((t) => t.task === task)?.name ?? task;
  const failed = download.error ?? remove.error ?? choose.error ?? upload.error;

  return (
    <Card>
      <CardHeader>
        <CardTitle>AI models</CardTitle>
        <CardDescription>
          The local AI runs these on this computer, for every account and profile. Each is a one-time download
          from Hugging Face, or upload a copy you already have (from another computer, or a copy of the app run
          from the code: <code>backend\models</code>). Then choose below which features use it: a feature with
          no model stays off.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-5">
        {!data.runtime && (
          <p className="text-sm text-destructive">This copy of the app has no AI runtime, so models can't run here.</p>
        )}
        <ul className="divide-y rounded-md border">
          {data.models.map((m) => {
            const busy = m.busy || uploading?.key === m.key;
            const share = uploading?.key === m.key ? uploading.share : m.size ? m.done / m.size : 0;
            return (
              <li key={m.key} className="flex flex-wrap items-center gap-x-4 gap-y-1.5 px-4 py-3 text-sm">
                <div className="min-w-0 flex-1 basis-60">
                  <div className="flex items-center gap-1.5 font-medium">
                    {m.here && <CheckCircle2 className="size-3.5 text-emerald-700 dark:text-emerald-400" aria-label="Installed" />}
                    {m.name} <span className="font-normal text-muted-foreground">{gb(m.size)}</span>
                  </div>
                  <div className="text-xs text-muted-foreground">{m.for}</div>
                  {m.here && (
                    <div className="text-xs">
                      {m.tasks.length
                        ? <>In use: {m.tasks.map(taskName).join(', ')}</>
                        : <span className="text-amber-700 dark:text-amber-400">Not used yet: choose it for a feature below.</span>}
                    </div>
                  )}
                  {m.error && !busy && <div className="text-xs text-destructive">{m.error}</div>}
                </div>
                {busy ? (
                  <span className="flex items-center gap-1.5 text-xs text-muted-foreground" role="status">
                    <LoaderCircle className="size-3.5 animate-spin" />
                    {m.busy === 'download' ? 'Downloading' : 'Uploading'} {Math.round(share * 100)}%
                  </span>
                ) : m.here ? (
                  <Button size="sm" variant="ghost" className="text-muted-foreground" disabled={remove.isPending}
                    onClick={() => { if (window.confirm(`Remove ${m.name}? It can be added again later.`)) remove.mutate(m.key); }}>
                    <Trash2 className="size-3.5" /> Remove
                  </Button>
                ) : (
                  <span className="flex gap-2">
                    <Button size="sm" variant="outline" disabled={!data.runtime || download.isPending || !!uploading}
                      onClick={() => download.mutate(m.key)}>
                      <Download className="size-3.5" /> Download
                    </Button>
                    <Button size="sm" variant="outline" disabled={!data.runtime || !!uploading}
                      title={`Choose ${m.file}`} onClick={() => { setPickFor(m); picker.current?.click(); }}>
                      <Upload className="size-3.5" /> Upload
                    </Button>
                  </span>
                )}
              </li>
            );
          })}
        </ul>
        <input
          ref={picker} type="file" accept=".litertlm" hidden aria-label="Model file"
          onChange={(e) => {
            const file = e.target.files?.[0];
            e.target.value = '';
            if (file && pickFor) upload.mutate({ key: pickFor.key, file });
          }}
        />
        {failed && <p className="text-sm text-destructive">{(failed as Error).message}</p>}

        <div>
          <h2 className="text-sm font-semibold">Which model does what</h2>
          <p className="mb-2 text-xs text-muted-foreground">
            {here.length === 0 ? 'Add a model above, then choose it here.' : 'Only the models added above are listed. A feature with no model stays off.'}
          </p>
          <ul className="divide-y rounded-md border">
            {data.tasks.map((t) => {
              const recommendedHere = here.some((m) => m.key === t.recommended);
              return (
                <li key={t.task} className="flex flex-wrap items-center justify-between gap-2 px-4 py-2 text-sm">
                  <div>
                    <div>{t.name}</div>
                    <div className="text-xs text-muted-foreground">
                      Recommended: {name(t.recommended)}{recommendedHere ? '' : ' (not added yet)'}
                    </div>
                  </div>
                  <Select
                    value={t.chosen && here.some((m) => m.key === t.chosen) ? t.chosen : OFF}
                    disabled={here.length === 0}
                    onValueChange={(v) => choose.mutate({ task: t.task, model: v === OFF ? null : v })}
                  >
                    <SelectTrigger className="h-8 w-56 text-xs" aria-label={`Model for ${t.name}`}><SelectValue /></SelectTrigger>
                    <SelectContent>
                      <SelectItem value={OFF}>No model (feature off)</SelectItem>
                      {here.map((m) => (
                        <SelectItem key={m.key} value={m.key}>{m.name}{m.key === t.recommended ? ' (recommended)' : ''}</SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                </li>
              );
            })}
          </ul>
        </div>
      </CardContent>
    </Card>
  );
}
