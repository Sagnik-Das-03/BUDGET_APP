import { useRef, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { CheckCircle2, Download, LoaderCircle, Trash2, Upload } from 'lucide-react';
import { api } from '../lib/api';
import type { AiModels } from '../lib/types';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';

const gb = (bytes: number) => `${(bytes / 1024 ** 3).toFixed(bytes < 1024 ** 3 ? 2 : 1)} GB`;
const OFF = '__off__';

/** On the Admin page: the local AI's models, for the whole app (backend/app/llm/models_store.py).
 *  Any .litertlm file, uploaded or downloaded from a Hugging Face link, named after its file;
 *  then say which does what. No built-in list, nothing suggested. */
export function AiModelsCard() {
  const queryClient = useQueryClient();
  const models = useQuery({
    queryKey: ['aiModels'], queryFn: api.aiModels,
    refetchInterval: (q) => (q.state.data?.models.some((m) => m.busy || (m.here && !m.sha256)) ? 1000 : false),
  });
  const show = (d: AiModels) => {
    queryClient.setQueryData(['aiModels'], d);
    queryClient.invalidateQueries({ queryKey: ['llmStatus'] });  // the AI parts turn on or off
  };
  const [link, setLink] = useState('');
  const download = useMutation({ mutationFn: api.downloadModel, onSuccess: (d) => { setLink(''); show(d); } });
  const remove = useMutation({ mutationFn: api.removeModel, onSuccess: show });
  const runsOn = useMutation({ mutationFn: ({ key, where }: { key: string; where: 'cpu' | 'gpu' }) => api.modelRunsOn(key, where), onSuccess: show });
  const choose = useMutation({ mutationFn: ({ task, model }: { task: string; model: string | null }) => api.chooseTaskModel(task, model), onSuccess: show });
  const [uploading, setUploading] = useState<{ name: string; share: number } | null>(null);
  const upload = useMutation({
    mutationFn: (file: File) => api.uploadModel(file, (share) => setUploading({ name: file.name, share })),
    onMutate: (file) => setUploading({ name: file.name, share: 0 }),
    onSettled: () => setUploading(null),
    onSuccess: show,
  });
  const picker = useRef<HTMLInputElement>(null);

  const data = models.data;
  if (!data) return null;
  const here = data.models.filter((m) => m.here);
  const taskName = (task: string) => data.tasks.find((t) => t.task === task)?.name ?? task;
  const failed = download.error ?? remove.error ?? choose.error ?? runsOn.error ?? upload.error;
  const adding = !!uploading || download.isPending || data.models.some((m) => m.busy);

  return (
    <Card>
      <CardHeader>
        <CardTitle>AI models</CardTitle>
        <CardDescription>
          The local AI runs these on this computer, for every account and profile. Add any LiteRT-LM model
          (a <code>.litertlm</code> file): upload one you have, or paste its Hugging Face download link. Then
          choose below which features use it: a feature with no model stays off.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-5">
        {!data.runtime && (
          <p className="text-sm text-destructive">This copy of the app has no AI runtime, so models can't run here.</p>
        )}
        <div className="flex flex-wrap gap-2">
          <Button size="sm" variant="outline" disabled={!data.runtime || adding} onClick={() => picker.current?.click()}>
            <Upload className="size-3.5" /> Upload a model file
          </Button>
          <form className="flex min-w-0 flex-1 basis-80 gap-2"
            onSubmit={(e) => { e.preventDefault(); if (link.trim()) download.mutate(link.trim()); }}>
            <Input value={link} onChange={(e) => setLink(e.target.value)} className="h-8 text-xs"
              placeholder="https://huggingface.co/…/resolve/…/model.litertlm" aria-label="Hugging Face download link" />
            <Button size="sm" variant="outline" type="submit" disabled={!data.runtime || adding || !link.trim()}>
              <Download className="size-3.5" /> Download
            </Button>
          </form>
        </div>
        <input
          ref={picker} type="file" accept=".litertlm" hidden aria-label="Model file"
          onChange={(e) => {
            const file = e.target.files?.[0];
            e.target.value = '';
            if (file) upload.mutate(file);
          }}
        />
        {failed && <p className="text-sm text-destructive">{(failed as Error).message}</p>}

        {(data.models.length > 0 || uploading) && (
          <ul className="divide-y rounded-md border">
            {uploading && (
              <li className="flex items-center justify-between gap-4 px-4 py-3 text-sm">
                <span className="font-medium">{uploading.name.replace(/\.litertlm$/i, '')}</span>
                <span className="flex items-center gap-1.5 text-xs text-muted-foreground" role="status">
                  <LoaderCircle className="size-3.5 animate-spin" /> Uploading {Math.round(uploading.share * 100)}%
                </span>
              </li>
            )}
            {data.models.filter((m) => !(uploading && m.busy === 'upload')).map((m) => (
              <li key={m.key} className="flex flex-wrap items-center gap-x-4 gap-y-1.5 px-4 py-3 text-sm">
                <div className="min-w-0 flex-1 basis-60">
                  <div className="flex items-center gap-1.5 font-medium">
                    {m.here && <CheckCircle2 className="size-3.5 text-emerald-700 dark:text-emerald-400" aria-label="Installed" />}
                    {m.name} {m.size > 0 && <span className="font-normal text-muted-foreground">{gb(m.size)}</span>}
                  </div>
                  {m.here && (
                    <div className="break-all font-mono text-[11px] text-muted-foreground" title="SHA-256 of the file">
                      SHA-256 {m.sha256 ?? '(working it out…)'}
                    </div>
                  )}
                  {m.here && (
                    <div className="text-xs">
                      {m.tasks.length
                        ? <>In use: {m.tasks.map(taskName).join(', ')}</>
                        : <span className="text-amber-700 dark:text-amber-400">Not used yet: choose it for a feature below.</span>}
                    </div>
                  )}
                  {m.error && <div className="text-xs text-destructive">{m.error}</div>}
                </div>
                {m.busy ? (
                  <span className="flex items-center gap-1.5 text-xs text-muted-foreground" role="status">
                    <LoaderCircle className="size-3.5 animate-spin" />
                    {m.busy === 'download' ? 'Downloading' : 'Uploading'} {m.size ? `${Math.round((m.done / m.size) * 100)}%` : gb(m.done)}
                  </span>
                ) : (
                  <>
                  {m.here && m.runs_on && (
                    <div className="flex items-center gap-2 text-xs">
                      {runsOn.isPending && runsOn.variables?.key === m.key && (
                        <span role="status" className="text-muted-foreground">Checking it starts there…</span>
                      )}
                      <Select value={m.runs_on} disabled={runsOn.isPending && runsOn.variables?.key === m.key}
                        onValueChange={(v) => runsOn.mutate({ key: m.key, where: v as 'cpu' | 'gpu' })}>
                        <SelectTrigger className="h-8 w-44 text-xs" aria-label={`Where ${m.name} runs`}><SelectValue /></SelectTrigger>
                        <SelectContent>
                          <SelectItem value="cpu">Processor (CPU)</SelectItem>
                          <SelectItem value="gpu">Graphics chip (GPU)</SelectItem>
                        </SelectContent>
                      </Select>
                    </div>
                  )}
                  <Button size="sm" variant="ghost" className="text-muted-foreground" disabled={remove.isPending}
                    onClick={() => { if (!m.here || window.confirm(`Remove ${m.name}? It can be added again later.`)) remove.mutate(m.key); }}>
                    <Trash2 className="size-3.5" /> {m.here ? 'Remove' : 'Dismiss'}
                  </Button>
                  </>
                )}
              </li>
            ))}
          </ul>
        )}

        <div>
          <h2 className="text-sm font-semibold">Which model does what</h2>
          <p className="mb-2 text-xs text-muted-foreground">
            {here.length === 0 ? 'Add a model above, then choose it here.' : 'Only the models added above are listed. A feature with no model stays off.'}
          </p>
          <ul className="divide-y rounded-md border">
            {data.tasks.map((t) => (
              <li key={t.task} className="flex flex-wrap items-center justify-between gap-2 px-4 py-2 text-sm">
                <div>{t.name}</div>
                {/* Choosing starts the model first: a file this computer can't run is refused, with why. */}
                {choose.isPending && choose.variables?.task === t.task && choose.variables.model && (
                  <span role="status" className="ml-auto text-xs text-muted-foreground">Checking it starts on this computer…</span>
                )}
                <Select
                  value={t.chosen && here.some((m) => m.key === t.chosen) ? t.chosen : OFF}
                  disabled={here.length === 0 || (choose.isPending && choose.variables?.task === t.task)}
                  onValueChange={(v) => choose.mutate({ task: t.task, model: v === OFF ? null : v })}
                >
                  <SelectTrigger className="h-8 w-56 text-xs" aria-label={`Model for ${t.name}`}><SelectValue /></SelectTrigger>
                  <SelectContent>
                    <SelectItem value={OFF}>{t.same_as ? `Same as ${t.same_as}` : 'No model (feature off)'}</SelectItem>
                    {here.map((m) => <SelectItem key={m.key} value={m.key}>{m.name}</SelectItem>)}
                  </SelectContent>
                </Select>
              </li>
            ))}
          </ul>
        </div>
      </CardContent>
    </Card>
  );
}
