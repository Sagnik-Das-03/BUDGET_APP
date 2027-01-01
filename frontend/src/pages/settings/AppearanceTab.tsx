import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from '@/lib/api';
import type { ChartPalette } from '@/lib/types';
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from '@/components/ui/card';
import { Button } from '@/components/ui/button';
import { ColorSwatchInput } from '@/components/ColorSwatchInput';

const PALETTE_KEYS: [keyof ChartPalette, string][] = [
  ['income', 'Income'], ['expenses', 'Expenses'], ['net', 'Net savings'],
  ['goal', 'Goal'], ['sip', 'Investments'], ['cash_savings', 'Savings'],
];

/** This profile's currency symbol and chart colors. */
export function AppearanceTab({ profile }: { profile?: string }) {
  const queryClient = useQueryClient();
  const currency = useQuery({ queryKey: ['currency'], queryFn: api.getCurrency });
  const palette = useQuery({ queryKey: ['chartPalette'], queryFn: api.getPalette });
  const setCurrency = useMutation({
    mutationFn: api.setCurrency,
    onSuccess: (data) => queryClient.setQueryData(['currency'], data),
  });
  const refetchPalette = () => queryClient.invalidateQueries({ queryKey: ['chartPalette'] });
  const setPalette = useMutation({
    mutationFn: (partial: Partial<ChartPalette>) => api.setPalette(partial),
    onSuccess: refetchPalette,
  });
  const resetPalette = useMutation({ mutationFn: () => api.resetPalette(), onSuccess: refetchPalette });

  return <>
    {currency.data &&
    <Card>
      <CardHeader>
        <CardTitle>Currency</CardTitle>
        <CardDescription>
          The symbol for every amount{profile ? ` in ${profile}` : ''}. Amounts aren't
          converted: 500 stays 500. The report tabs in Google Sheets and the phone follow with their next sync.
        </CardDescription>
      </CardHeader>
      <CardContent>
        <select
          aria-label="Currency" value={currency.data.code} disabled={setCurrency.isPending}
          onChange={(e) => setCurrency.mutate(e.target.value)}
          className="h-9 rounded-md border bg-background px-2 text-sm"
        >
          {currency.data.options.map((c) => (
            <option key={c.code} value={c.code}>{c.name} ({c.symbol === c.code ? c.code : `${c.symbol}, ${c.code}`})</option>
          ))}
        </select>
        {setCurrency.isError && <p className="mt-2 text-sm text-destructive">{(setCurrency.error as Error).message}</p>}
      </CardContent>
    </Card>
    }

    <Card>
      <CardHeader>
        <CardTitle>Chart colours</CardTitle>
        <CardDescription>Colors used for Income/Expenses/Net savings/Goal/Investments/Savings across the Dashboard and Compare charts.</CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        <div className="flex flex-wrap gap-4">
          {PALETTE_KEYS.map(([key, label]) => (
            <label key={key} className="flex items-center gap-2 text-sm">
              <ColorSwatchInput
                value={palette.data?.[key] ?? '#898781'}
                onChange={(color) => setPalette.mutate({ [key]: color } as Partial<ChartPalette>)}
                title={`${label} color`}
              />
              {label}
            </label>
          ))}
        </div>
        <Button size="sm" variant="outline" onClick={() => resetPalette.mutate()}>Reset to defaults</Button>
      </CardContent>
    </Card>
  </>;
}
