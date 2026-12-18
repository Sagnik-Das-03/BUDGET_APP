import { useState } from 'react';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover';

export function SaveViewPopover({ onSave }: { onSave: (name: string) => void }) {
  const [open, setOpen] = useState(false);
  const [name, setName] = useState('');

  function confirm() {
    const trimmed = name.trim();
    if (!trimmed) return;
    onSave(trimmed);
    setOpen(false);
  }

  return (
    <Popover open={open} onOpenChange={(next) => { setOpen(next); if (next) setName(''); }}>
      <PopoverTrigger asChild>
        <Button variant="ghost" size="sm">Save View</Button>
      </PopoverTrigger>
      <PopoverContent align="start" className="w-64">
        <div className="flex flex-col gap-2.5">
          <Label htmlFor="save-view-name" className="text-xs text-muted-foreground">Name this view</Label>
          <Input
            id="save-view-name"
            autoFocus
            value={name}
            onChange={(e) => setName(e.target.value)}
            onKeyDown={(e) => { if (e.key === 'Enter') confirm(); }}
            placeholder="e.g. Zomato Spending"
          />
          <div className="flex justify-end gap-2">
            <Button variant="outline" size="sm" onClick={() => setOpen(false)}>Cancel</Button>
            <Button size="sm" disabled={!name.trim()} onClick={confirm}>Save</Button>
          </div>
        </div>
      </PopoverContent>
    </Popover>
  );
}
