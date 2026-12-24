import { setFinancialYear, useFinancialYear } from '../lib/yearKind';
import { ChartTypeToggle } from './ChartTypeToggle';

/** Calendar or financial years, for every chart at once. */
export function YearKindToggle() {
  const fy = useFinancialYear();
  return (
    <span title="Count years January to December, or April to March (financial year). Changes every chart.">
      <ChartTypeToggle
        value={fy ? 'fy' : 'calendar'}
        onChange={(v) => setFinancialYear(v === 'fy')}
        options={[{ type: 'calendar', label: 'Jan–Dec' }, { type: 'fy', label: 'FY' }]}
      />
    </span>
  );
}
