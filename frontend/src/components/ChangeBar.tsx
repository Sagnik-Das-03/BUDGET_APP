import { cn } from '@/lib/utils';

/** A change in spending as a bar from the middle: less to the left, more to the
 * right. The amount always stands next to it, so it isn't read out. */
export function ChangeBar({ by, widest }: { by: number; widest: number }) {
  return (
    <span className="relative block h-3" aria-hidden>
      <span className="absolute -inset-y-0.5 left-1/2 w-px bg-border" />
      <span
        className={cn('absolute inset-y-0', by > 0 ? 'left-1/2 rounded-r bg-red-500/80' : 'right-1/2 rounded-l bg-emerald-500/80')}
        style={{ width: `${(Math.abs(by) / widest) * 50}%` }}
      />
    </span>
  );
}
