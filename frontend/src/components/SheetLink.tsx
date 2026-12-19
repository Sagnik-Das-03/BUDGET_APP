import { FileSpreadsheet } from 'lucide-react';
import { sheetUrl } from '../lib/format';
import { cn } from '@/lib/utils';

/** Opens a profile's Google Sheet in a new tab. */
export function SheetLink({ id, profile, className }: { id: string; profile: string; className?: string }) {
  const label = `Open the Google Sheet of ${profile}`;
  return (
    <a
      href={sheetUrl(id)} target="_blank" rel="noreferrer" title={label} aria-label={label}
      className={cn('inline-flex size-6 shrink-0 items-center justify-center rounded text-muted-foreground hover:bg-accent hover:text-foreground', className)}
    >
      <FileSpreadsheet className="size-3.5" />
    </a>
  );
}
