import { useState } from 'react';
import { ChevronDown } from 'lucide-react';
import { currencySymbol, fmtMoneyExact } from '../lib/format';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover';

/** As typed; blank is no limit. */
export interface AmountRange { min: string; max: string }

export function describeAmount({ min, max }: AmountRange): string {
  if (min && max) return min === max ? fmtMoneyExact(Number(min)) : `${fmtMoneyExact(Number(min))} – ${fmtMoneyExact(Number(max))}`;
  if (min) return `${fmtMoneyExact(Number(min))} or more`;
  return max ? `Up to ${fmtMoneyExact(Number(max))}` : 'Amount';
}

export function AmountFilter({ amount, onChange }: { amount: AmountRange; onChange: (a: AmountRange) => void }) {
  const [open, setOpen] = useState(false);
  const set = !!(amount.min || amount.max);
  const wrongWayRound = !!amount.min && !!amount.max && Number(amount.min) > Number(amount.max);

  function field(key: keyof AmountRange, label: string, placeholder: string) {
    return (
      <>
        <Label htmlFor={`amount-${key}`} className="text-xs text-muted-foreground">{label}</Label>
        <Input
          id={`amount-${key}`} type="number" inputMode="decimal" min="0" step="any" placeholder={placeholder} value={amount[key]}
          onChange={(e) => onChange({ ...amount, [key]: e.target.value })}
          onKeyDown={(e) => { if (e.key === 'Enter') setOpen(false); }}
        />
      </>
    );
  }

  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>
        <Button
          variant="outline" size="sm" aria-label={`Amount: ${set ? describeAmount(amount) : 'any'}`}
          className={set ? 'bg-accent text-accent-foreground dark:bg-accent' : ''}
        >
          {describeAmount(amount)} <ChevronDown className="size-3.5 opacity-60" />
        </Button>
      </PopoverTrigger>
      <PopoverContent align="start" className="w-64 space-y-3 p-3">
        <div className="grid grid-cols-[auto_1fr] items-center gap-2">
          {field('min', `From ${currencySymbol()}`, 'No minimum')}
          {field('max', `To ${currencySymbol()}`, 'No maximum')}
        </div>
        {wrongWayRound && <p className="text-xs text-destructive">From is larger than To, so nothing matches.</p>}
        {set && <Button variant="ghost" size="sm" onClick={() => { onChange({ min: '', max: '' }); setOpen(false); }}>Any amount</Button>}
      </PopoverContent>
    </Popover>
  );
}
