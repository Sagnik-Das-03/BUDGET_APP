// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react';
import { useEffect } from 'react';
import { MemoryRouter, useLocation } from 'react-router-dom';
import { afterAll, afterEach, beforeAll, describe, expect, it, vi } from 'vitest';
import type { EChartsOption } from 'echarts';
import type { MonthlyBreakdownRow } from '../lib/types';
import { setFinancialYear } from '../lib/yearKind';
import { setNumbersShown } from '../lib/numbers';

type Click = (p: { componentType: string; dataIndex?: number; value?: unknown }) => void;
const drawn = vi.hoisted(() => ({ option: null as EChartsOption | null, click: null as Click | null }));
vi.mock('../lib/api', () => ({ api: { palette: async () => ({}) } }));
vi.mock('@/lib/echarts', () => ({
  default: ({ option, onEvents }: { option: EChartsOption; onEvents: { click: Click } }) => {
    drawn.option = option; drawn.click = onEvents.click; return null;
  },
}));
const { IncomeChart } = await import('../components/IncomeChart');

/** Every month from Jan 2024 to Dec 2026, with income 1000 x the month's number (Mar = 3000). */
const ROWS: MonthlyBreakdownRow[] = [];
for (const year of [2024, 2025, 2026]) {
  for (let m = 1; m <= 12; m++) {
    ROWS.push({ period_key: `${year}-${String(m).padStart(2, '0')}`, income: m * 1000 * (year === 2026 ? 2 : 1),
      expenses: 0, sip: 0, cash_savings: 0, other: 0, net: 0, savings_rate: 0 });
  }
}

const place = { at: '' };
function Where() {
  const where = useLocation();
  useEffect(() => { place.at = where.pathname + where.search; });
  return null;
}
function show(rows = ROWS, focus: string | null = null) {
  setNumbersShown(true);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter><IncomeChart rows={rows} revealed focus={focus} /><Where /></MemoryRouter>
    </QueryClientProvider>);
}
const keys = () => (drawn.option!.xAxis as { data: string[] }).data;
const values = () => ((drawn.option!.series as { data: { value: number | string }[] }[])[0].data).map((d) => d.value);
const button = (name: string) => screen.getByRole('button', { name }) as HTMLButtonElement;

beforeAll(() => { vi.useFakeTimers({ toFake: ['Date'] }); vi.setSystemTime(new Date('2026-12-15T10:00:00')); });
afterAll(() => vi.useRealTimers());
afterEach(() => { cleanup(); setFinancialYear(false); place.at = ''; });

describe('a figure month by month (the Income tile)', () => {
  it('opens on the last twelve months, and the line leaves out the running month', () => {
    show();
    expect(keys()).toEqual(ROWS.slice(-12).map((r) => r.period_key));
    expect(values().slice(0, 3)).toEqual([2000, 4000, 6000]);
    expect(screen.getByText('2026')).toBeTruthy();
    // Jan-Nov 2026 average 12,000 a month; Jan-Nov 2025 6,000: twice as much.
    expect(screen.getByText(/a month on average/).textContent).toMatch(/12,000 a month on average, 100\.0% more than the year before/);
  });

  it('zooms out to three years, then to whole years, and a year pressed zooms back into it', () => {
    show();
    fireEvent.click(button('Zoom out'));
    expect(keys()).toHaveLength(36);
    expect(screen.getByText('Jan 2024 – Dec 2026')).toBeTruthy();
    fireEvent.click(button('Zoom out'));
    expect(keys()).toEqual(['2024', '2025', '2026']);
    expect(values()).toEqual([78000, 78000, 156000]);
    expect(button('Zoom out').disabled).toBe(true);
    act(() => drawn.click!({ componentType: 'series', dataIndex: 1 }));
    expect(keys()).toEqual(ROWS.slice(12, 24).map((r) => r.period_key));
  });

  it('moves a year back and forward, not past the data', () => {
    show();
    expect(button('Forward').disabled).toBe(true);
    fireEvent.click(button('Back'));
    expect(keys()[0]).toBe('2025-01');
    fireEvent.click(button('Back'));
    expect(button('Back').disabled).toBe(true);
    fireEvent.click(button('Forward'));
    fireEvent.click(button('Forward'));
    expect(keys().at(-1)).toBe('2026-12');
  });

  it("a month pressed opens that month's transactions", () => {
    show();
    act(() => drawn.click!({ componentType: 'xAxis', value: '2026-02' }));
    expect(place.at).toBe('/transactions?from=2026-02-01&to=2026-02-28');
  });

  it("follows the Dashboard's period to its year", () => {
    const view = show(ROWS, null);
    view.rerender(
      <QueryClientProvider client={new QueryClient()}>
        <MemoryRouter><IncomeChart rows={ROWS} revealed focus="2024-05" /></MemoryRouter>
      </QueryClientProvider>);
    expect(keys()[0]).toBe('2024-01');
    expect(keys().at(-1)).toBe('2024-12');
  });

  it('Ctrl and the wheel zoom too', () => {
    const { container } = show();
    const box = container.querySelector('.touch-pan-y')!;
    fireEvent.wheel(box, { ctrlKey: true, deltaY: 100 });
    expect(keys()).toHaveLength(36);
    fireEvent.wheel(box, { deltaY: 100 }); // without Ctrl: the page scrolls, the chart stays
    expect(keys()).toHaveLength(36);
  });

  it('a single year has no zoom or move buttons, and the tile is not there without income', () => {
    show(ROWS.slice(-12));
    expect(screen.queryByRole('button', { name: 'Zoom out' })).toBeNull();
    cleanup();
    show(ROWS.map((r) => ({ ...r, income: 0 })));
    expect(screen.queryByText('Income')).toBeNull();
  });
});
