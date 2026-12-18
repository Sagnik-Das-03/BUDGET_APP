import { TriangleAlert } from 'lucide-react';
import type { PhoneInbox } from '../lib/types';

/** Same amount, two days apart at most. Only a warning: two coffees can cost the same. */
export function PossibleDuplicate({ item }: { item: PhoneInbox['items'][number] }) {
  if (!item.duplicate) return null;
  return (
    <div className="mt-0.5 flex items-start gap-1 text-xs whitespace-normal text-amber-700 dark:text-amber-400">
      <TriangleAlert className="mt-0.5 size-3 shrink-0" />
      <span>Maybe already in {item.profile}: {item.duplicate.description}, {item.duplicate.date}</span>
    </div>
  );
}
