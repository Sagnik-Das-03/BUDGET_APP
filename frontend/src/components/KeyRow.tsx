import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useRef, useState } from 'react';
import { CardContent } from '@/components/ui/card';
import { Button } from '@/components/ui/button';
import { Label } from '@/components/ui/label';

/** One Google key: upload a downloaded JSON key file, or remove it. Shows whose it is. */
export function KeyRow({ label, email, upload, clear, help, account = null }: {
  label: string;
  email: string | null;
  upload: (json: string, wholeAccount: boolean) => Promise<unknown>;
  clear: () => Promise<unknown>;
  help: string;
  // Offers "use for all my profiles": that account's, never another's.
  account?: string | null;
}) {
  const queryClient = useQueryClient();
  const done = () => queryClient.invalidateQueries({ queryKey: ['syncConfig'] });
  const [wholeAccount, setWholeAccount] = useState(false);
  const save = useMutation({ mutationFn: (json: string) => upload(json, account !== null && wholeAccount), onSuccess: done });
  const also = (save.data as { also?: string[] } | undefined)?.also;
  const remove = useMutation({ mutationFn: clear, onSuccess: done });
  const fileRef = useRef<HTMLInputElement>(null);
  function onFile(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    e.target.value = ''; // allow re-selecting the same file later
    if (!file) return;
    const reader = new FileReader();
    reader.onload = () => save.mutate(String(reader.result));
    reader.readAsText(file);
  }
  return (
    <CardContent className="flex flex-wrap items-center gap-2.5 border-b pb-4">
      <Label className="text-sm">{label}</Label>
      <input ref={fileRef} type="file" accept="application/json,.json" className="hidden" onChange={onFile} />
      <Button variant="outline" size="sm" disabled={save.isPending} onClick={() => fileRef.current?.click()}>
        {save.isPending ? 'Uploading…' : email ? 'Replace…' : 'Choose file…'}
      </Button>
      {email && (
        <Button size="sm" variant="outline" disabled={remove.isPending} onClick={() => remove.mutate()}>Remove</Button>
      )}
      <span className="text-sm text-muted-foreground">
        {email ? <>Using: <span className="font-medium text-foreground">{email}</span></> : 'None'}
      </span>
      {account && (
        <label className="flex w-full items-center gap-2 text-sm">
          <input type="checkbox" checked={wholeAccount} onChange={(e) => setWholeAccount(e.target.checked)} />
          Use for all my profiles in {account} that don't have one yet
        </label>
      )}
      {also && (
        <span className="w-full text-sm text-green-600">
          {also.length ? `Also set for ${also.join(', ')}.` : `No other profile in ${account} needed one.`}
        </span>
      )}
      {save.isError && <span className="w-full text-sm text-destructive">{(save.error as Error).message}</span>}
      <span className="w-full text-xs text-muted-foreground">{help}</span>
    </CardContent>
  );
}
