import { SquareArrowOutUpRight } from 'lucide-react';
import { cn } from '@/lib/utils';
import { handOver, openInNewTabUrl } from '@/lib/tabProfile';

/** Opens a profile in a new browser tab; this tab stays where it is. */
export function NewTabLink({ profile, className }: { profile: string; className?: string }) {
  const label = `Open ${profile} in a new tab`;
  return (
    <a
      href={openInNewTabUrl(profile)} target="_blank" rel="noopener" title={label} aria-label={label}
      onClick={(e) => handOver(e.currentTarget)} onAuxClick={(e) => handOver(e.currentTarget)}
      className={cn('inline-flex size-6 shrink-0 items-center justify-center rounded text-muted-foreground hover:bg-accent hover:text-foreground', className)}
    >
      <SquareArrowOutUpRight className="size-3.5" />
    </a>
  );
}
