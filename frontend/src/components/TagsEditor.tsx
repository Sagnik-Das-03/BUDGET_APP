import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { Check, Loader2, Tag, X } from 'lucide-react';
import { api } from '../lib/api';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';

/** A profile's tags, shown as badges; click to edit them as "a, b, c". */
export function TagsEditor({ profile, tags }: { profile: string; tags: string[] }) {
  const queryClient = useQueryClient();
  const [editing, setEditing] = useState(false);
  const [value, setValue] = useState('');
  const save = useMutation({
    mutationFn: (next: string[]) => api.setUserTags(profile, next),
    onSuccess: () => { queryClient.invalidateQueries({ queryKey: ['users'] }); setEditing(false); },
  });
  const submit = () => save.mutate(value.split(',').map((t) => t.trim()).filter(Boolean));

  if (editing) {
    return (
      <div className="flex items-center gap-1">
        <Input
          autoFocus value={value} className="h-7 w-48" disabled={save.isPending} placeholder="family, work, ..."
          aria-label={`Tags for ${profile}`}
          onChange={(e) => setValue(e.target.value)}
          onKeyDown={(e) => { if (e.key === 'Enter') submit(); if (e.key === 'Escape') setEditing(false); }}
        />
        <Button variant="ghost" size="icon" className="size-7 text-muted-foreground hover:text-foreground"
          disabled={save.isPending} onClick={submit} aria-label="Save tags">
          {save.isPending ? <Loader2 className="size-3.5 animate-spin" /> : <Check className="size-3.5" />}
        </Button>
        <Button variant="ghost" size="icon" className="size-7 text-muted-foreground hover:text-destructive"
          disabled={save.isPending} onClick={() => setEditing(false)} aria-label="Cancel editing tags">
          <X className="size-3.5" />
        </Button>
        {save.isError && <span className="text-xs text-destructive">{(save.error as Error).message}</span>}
      </div>
    );
  }
  return (
    <button type="button" className="flex flex-wrap items-center gap-1 text-left"
      onClick={() => { setValue(tags.join(', ')); setEditing(true); save.reset(); }}>
      {tags.length > 0
        ? tags.map((t) => <Badge key={t} variant="outline" className="text-[10px] font-normal text-muted-foreground">{t}</Badge>)
        : <span className="inline-flex items-center gap-1 text-xs text-muted-foreground/60 hover:text-muted-foreground"><Tag className="size-3" /> Add tags</span>}
    </button>
  );
}
