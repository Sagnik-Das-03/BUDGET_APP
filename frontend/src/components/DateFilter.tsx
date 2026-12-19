import { useState } from 'react';
import { CalendarDays, ChevronDown } from 'lucide-react';
import { addDays, todayValue } from '../lib/dates';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover';

const write = (iso: string) => new Date(`${iso}T00:00:00`).toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' });

function describe(from: string, to: string): string {
  if (from && to) return from === to ? write(from) : `${write(from)} – ${write(to)}`;
  return from ? `From ${write(from)}` : to ? `Until ${write(to)}` : 'Any day';
}

/** One day, or from one to another. Either end can stay open. */
export function DateFilter({ from, to, onChange }: { from: string; to: string; onChange: (from: string, to: string) => void }) {
  const [open, setOpen] = useState(false);
  const today = todayValue();
  const yesterday = addDays(today, -1);
  const ready = [
    { name: 'Today', from: today, to: today },
    { name: 'Yesterday', from: yesterday, to: yesterday },
    { name: 'Last 7 days', from: addDays(today, -6), to: today },
    { name: 'Last 30 days', from: addDays(today, -29), to: today },
  ];

  function choose(a: string, b: string) {
    onChange(a, b);
    setOpen(false);
  }

  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>
        <Button variant="outline" size="sm">
          <CalendarDays className="size-3.5 opacity-60" /> {describe(from, to)} <ChevronDown className="size-3.5 opacity-60" />
        </Button>
      </PopoverTrigger>
      <PopoverContent align="start" className="w-72 space-y-3 p-3">
        <div className="grid grid-cols-2 gap-1.5">
          {ready.map((r) => (
            <Button
              key={r.name} variant="outline" size="sm" aria-pressed={from === r.from && to === r.to} className="aria-pressed:bg-accent"
              onClick={() => choose(r.from, r.to)}
            >
              {r.name}
            </Button>
          ))}
        </div>
        <div className="grid grid-cols-[auto_1fr] items-center gap-2">
          <Label htmlFor="date-from" className="text-xs text-muted-foreground">From</Label>
          <Input id="date-from" type="date" value={from} onChange={(e) => onChange(e.target.value, to && to < e.target.value ? e.target.value : to)} />
          <Label htmlFor="date-to" className="text-xs text-muted-foreground">To</Label>
          <Input id="date-to" type="date" value={to} min={from || undefined} onChange={(e) => onChange(from, e.target.value)} />
        </div>
        {(from || to) && <Button variant="ghost" size="sm" className="w-full" onClick={() => choose('', '')}>Any day</Button>}
      </PopoverContent>
    </Popover>
  );
}
