import { useEffect, useRef } from 'react';
import { cn } from '@/lib/utils';

/** Settings, one group of cards at a time. `onPhone`: has something to show
 *  on the phone's read-only copy. */
export const SETTINGS_TABS = [
  { id: 'profile', label: 'Profile', onPhone: false },
  { id: 'sync', label: 'Sync', onPhone: false },
  { id: 'budgets', label: 'Budgets & goal', onPhone: true },
  { id: 'categories', label: 'Categories & KPIs', onPhone: true },
  { id: 'appearance', label: 'Appearance', onPhone: false },
  { id: 'accounts', label: 'Accounts & balances', onPhone: true },
  { id: 'data', label: 'Data', onPhone: false },
  { id: 'device', label: 'This device', onPhone: true },
];

export function SettingsTabs({ tabs, active, onChange }: {
  tabs: typeof SETTINGS_TABS; active: string; onChange: (id: string) => void;
}) {
  // On a phone the bar scrolls sideways: keep the open tab in sight.
  const bar = useRef<HTMLElement>(null);
  useEffect(() => {
    const el = bar.current?.querySelector<HTMLElement>('[aria-selected="true"]');
    if (el && bar.current) bar.current.scrollLeft = el.offsetLeft - (bar.current.clientWidth - el.offsetWidth) / 2;
  }, [active]);
  return (
    <nav ref={bar} role="tablist" aria-label="Settings sections"
      className="-mt-4 flex gap-1 overflow-x-auto border-b [scrollbar-width:none]">
      {tabs.map((t) => (
        <button
          key={t.id} type="button" role="tab" aria-selected={t.id === active} onClick={() => onChange(t.id)}
          className={cn(
            '-mb-px shrink-0 whitespace-nowrap border-b-2 px-3 py-2 text-sm transition-colors',
            t.id === active ? 'border-primary font-medium text-foreground' : 'border-transparent text-muted-foreground hover:text-foreground',
          )}
        >
          {t.label}
        </button>
      ))}
    </nav>
  );
}
