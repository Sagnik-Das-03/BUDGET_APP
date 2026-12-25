import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useRef } from 'react';
import { Link } from 'react-router-dom';
import { CardContent } from '@/components/ui/card';
import { Button } from '@/components/ui/button';
import { Label } from '@/components/ui/label';

/** One Google key: upload a downloaded JSON key file, or remove it. Shows whose it is.
 * `heldBy`: the key is the account's (named), so it's changed on the Account page, not here. */
export function KeyRow({ label, email, upload, clear, help, heldBy = null }: {
  label: string;
  email: string | null;
  upload: (json: string) => Promise<unknown>;
  clear: () => Promise<unknown>;
  help: string;
  heldBy?: string | null;
}) {
  const queryClient = useQueryClient();
  const done = () => queryClient.invalidateQueries({ queryKey: ['syncConfig'] });
  const save = useMutation({ mutationFn: upload, onSuccess: done });
  const profiles = (save.data as { profiles?: string[] } | undefined)?.profiles;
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
  if (heldBy) {
    return (
      <CardContent className="flex flex-wrap items-center gap-2.5 border-b pb-4">
        <Label className="text-sm">{label}</Label>
        <span className="text-sm text-muted-foreground">
          {heldBy}'s: <span className="font-medium text-foreground">{email}</span>. Change it on the{' '}
          <Link className="underline" to="/account-settings">Account</Link> page.
        </span>
      </CardContent>
    );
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
      {profiles && profiles.length > 0 && (
        <span className="w-full text-sm text-green-600">Now used by {profiles.join(', ')}.</span>
      )}
      {save.isError && <span className="w-full text-sm text-destructive">{(save.error as Error).message}</span>}
      <span className="w-full text-xs text-muted-foreground">{help}</span>
    </CardContent>
  );
}
