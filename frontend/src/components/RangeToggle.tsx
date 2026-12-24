import type { RangeKey } from '../lib/types';
import { ToggleGroup, ToggleGroupItem } from '@/components/ui/toggle-group';

// `short`: on a phone, so all six fit on one line.
const RANGES: { key: RangeKey; label: string; short: string; title?: string }[] = [
  { key: 'this_week', label: 'This Week', short: 'Week' },
  { key: 'this_month', label: 'This Month', short: 'Month' },
  { key: 'this_quarter', label: 'Quarter', short: 'Qtr', title: 'This quarter: Jan-Mar, Apr-Jun, Jul-Sep or Oct-Dec' },
  { key: 'this_year', label: 'This Year', short: 'Year' },
  { key: 'this_fy', label: 'FY', short: 'FY', title: 'This financial year, April to March' },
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
