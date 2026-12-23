import { X } from 'lucide-react';
import type { SavedView } from '@/lib/types';
import { Checkbox } from '@/components/ui/checkbox';

/** The saved filters as chips: click one to use it, tick two or more to compare. */
export function SavedViewsBar({ views, compareIds, onToggleCompare, onApply, onDelete }: {
  views: SavedView[];
  compareIds: Set<number>;
  onToggleCompare: (id: number, checked: boolean) => void;
  onApply: (view: SavedView) => void;
  /** Left out where views can't be deleted (the phone). */
  onDelete?: (id: number) => void;
}) {
  return (
    <div className="mb-4 flex flex-wrap items-center gap-2">
      <span className="text-xs text-muted-foreground">Saved views (check 2+ to compare):</span>
      {views.map((v) => (
        <div key={v.id} className="flex items-center gap-1.5 rounded-full border py-1 pl-2 pr-1 text-xs">
          <Checkbox
            checked={compareIds.has(v.id)}
            onCheckedChange={(c) => onToggleCompare(v.id, c === true)}
            aria-label={`Include ${v.name} in comparison`}
            className="size-3.5"
          />
          <button type="button" className="hover:underline" onClick={() => onApply(v)}>{v.name}</button>
          {onDelete && (
            <button type="button" aria-label={`Delete ${v.name}`} className="text-muted-foreground hover:text-destructive" onClick={() => onDelete(v.id)}>
              <X className="size-3" />
            </button>
          )}
        </div>
      ))}
    </div>
  );
}
