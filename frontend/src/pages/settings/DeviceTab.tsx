import { numberStyle, setNumberStyle, type NumberStyle } from '@/lib/format';
import { useCapabilities } from '@/lib/useCapabilities';
import { setFinancialYear, useFinancialYear } from '@/lib/yearKind';
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from '@/components/ui/card';
import { Button } from '@/components/ui/button';
import { MostUsedPages } from '@/components/MostUsedPages';

const NUMBER_STYLES: { value: NumberStyle; label: string; example?: string }[] = [
  { value: 'currency', label: 'As the currency does' },
  { value: 'en-IN', label: 'Indian', example: '12,34,567' },
  { value: 'en-US', label: 'International', example: '1,234,567' },
];

const PRESSED = 'aria-pressed:bg-accent aria-pressed:font-semibold aria-pressed:text-accent-foreground dark:aria-pressed:bg-accent';

/** Kept on this device only: how numbers are written, how years count, the most used pages. */
export function DeviceTab() {
  const { has } = useCapabilities();
  const fy = useFinancialYear();
  return <>
    <Card>
      <CardHeader>
        <CardTitle>Number style</CardTitle>
        <CardDescription>How large amounts are written. Charts use the same: L and Cr, or M and B.</CardDescription>
      </CardHeader>
      <CardContent className="flex flex-wrap gap-2">
        {NUMBER_STYLES.map(({ value, label, example }) => (
          <Button
            key={value} variant="outline" size="sm" aria-pressed={numberStyle() === value} onClick={() => setNumberStyle(value)}
            className={PRESSED}
          >
            {label}{example && <span className="font-normal text-muted-foreground">{example}</span>}
          </Button>
        ))}
      </CardContent>
    </Card>

    <Card>
      <CardHeader>
        <CardTitle>Years in charts</CardTitle>
        <CardDescription>Count years January to December, or as financial years (April to March). The same switch is on the charts.</CardDescription>
      </CardHeader>
      <CardContent className="flex flex-wrap gap-2">
        {([[false, 'Calendar year'], [true, 'Financial year']] as const).map(([value, label]) => (
          <Button
            key={label} variant="outline" size="sm" aria-pressed={fy === value} onClick={() => setFinancialYear(value)}
            className={PRESSED}
          >{label}</Button>
        ))}
      </CardContent>
    </Card>
    {has('usage') && <MostUsedPages />}
  </>;
}
