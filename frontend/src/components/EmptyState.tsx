import type { LucideIcon } from 'lucide-react';
import type { ReactNode } from 'react';

/** A page or list with nothing in it yet: an icon, what that means, and what
 *  comes next, instead of one grey line in an empty space. */
export function EmptyState({ icon: Icon, title, children }: { icon: LucideIcon; title: string; children?: ReactNode }) {
  return (
    <div className="flex flex-col items-center gap-2 rounded-xl border border-dashed px-6 py-12 text-center" role="status">
      <span className="mb-1 flex size-11 items-center justify-center rounded-full bg-muted">
        <Icon aria-hidden className="size-5 text-muted-foreground" />
      </span>
      <p className="text-sm font-medium">{title}</p>
      {children && <p className="max-w-sm text-sm text-muted-foreground">{children}</p>}
    </div>
  );
}
