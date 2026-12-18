import type { LucideIcon } from 'lucide-react';
import { cn } from '@/lib/utils';

/** The other device, with rings around it while looking for it. */
export function PhoneRadar({ icon: Icon, looking, found }: { icon: LucideIcon; looking: boolean; found: boolean }) {
  return (
    <div className="relative flex size-20 shrink-0 items-center justify-center">
      {looking && !found && [0, 1].map((i) => (
        <span
          key={i}
          className="absolute inset-2 animate-ping rounded-full bg-primary/20 motion-reduce:animate-none"
          style={{ animationDuration: '2s', animationDelay: `${i}s` }}
        />
      ))}
      <span className={cn(
        'relative flex size-14 items-center justify-center rounded-full transition-colors',
        found ? 'bg-emerald-600 text-white' : looking ? 'bg-primary text-primary-foreground' : 'bg-muted text-muted-foreground',
      )}>
        <Icon className="size-7" />
      </span>
    </div>
  );
}
