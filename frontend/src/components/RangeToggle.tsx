import type { RangeKey } from '../lib/types';
import { ToggleGroup, ToggleGroupItem } from '@/components/ui/toggle-group';

// `short`: on a phone, so all of them fit on one line.
const RANGES: { key: RangeKey; label: string; short: string; title?: string }[] = [
  { key: 'this_week', label: 'This Week', short: 'Week' },
  { key: 'this_month', label: 'This Month', short: 'Month' },
  { key: 'this_year', label: 'This Year', short: 'Year', title: 'This year, January to December. Its quarters start in January.' },
  { key: 'this_fy', label: 'FY', short: 'FY', title: 'This financial year, April to March. Its quarters start in April.' },
  { key: 'all_time', label: 'All Time', short: 'All' },
];

export function RangeToggle({ value, onChange }: { value: RangeKey; onChange: (r: RangeKey) => void }) {
  return (
    <ToggleGroup
      type="single"
      variant="outline"
      value={value}
      onValueChange={(v) => v && onChange(v as RangeKey)}
      className="flex-wrap bg-card"
    >
      {RANGES.map((r) => (
        <ToggleGroupItem key={r.key} value={r.key} title={r.title} className="text-xs max-sm:px-2.5 sm:text-sm">
          <span className="sm:hidden">{r.short}</span>
          <span className="max-sm:hidden">{r.label}</span>
        </ToggleGroupItem>
      ))}
    </ToggleGroup>
  );
}
