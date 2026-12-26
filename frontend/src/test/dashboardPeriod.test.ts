import { describe, expect, it } from 'vitest';
import { periodFollowers } from '../lib/dashboardPeriod';
import { monthBounds, quarterSpan, yearBounds } from '../lib/dates';

const TODAY = '2026-12-26';
const pick = (o: Partial<Parameters<typeof periodFollowers>[0]>) =>
  periodFollowers({ range: 'this_month', drill: null, month: null, quarter: null, year: null, bounds: undefined, today: TODAY, ...o });

describe('the Dashboard following the picked period', () => {
  it('leaves everything on today without a pick', () => {
    expect(pick({})).toEqual({ past: false, monthly: true, map: null, months: null });
  });

  it('sends a past year to the charts and leaves the month-only figures out', () => {
    expect(pick({ drill: 'year', year: '2022', bounds: yearBounds('2022') }))
      .toEqual({ past: true, monthly: false, map: { zoom: 'year', at: '2022-01-01' }, months: '2022-12' });
  });

  it('keeps the month-only figures for the year we are in', () => {
    expect(pick({ drill: 'year', year: '2026', bounds: yearBounds('2026') }).past).toBe(false);
  });

  it('opens a picked month and a picked quarter on their first month', () => {
    expect(pick({ drill: 'month', month: '2024-03', bounds: monthBounds('2024-03') }))
      .toEqual({ past: true, monthly: false, map: { zoom: 'month', at: '2024-03-01' }, months: '2024-03' });
    expect(pick({ drill: 'quarter', quarter: '2026-10', bounds: quarterSpan('2026-10') }))
      .toEqual({ past: false, monthly: false, map: { zoom: 'month', at: '2026-10-01' }, months: '2026-10' });
  });

  it('shows what needs attention only while this month is on screen', () => {
    for (const range of ['this_year', 'this_fy', 'all_time']) expect(pick({ range }).monthly).toBe(false);
    expect(pick({ range: 'all_time', drill: 'year', year: '2026', bounds: yearBounds('2026') }).monthly).toBe(false);
    expect(pick({ range: 'this_week' }).monthly).toBe(true);
    expect(pick({ range: 'all_time', drill: 'month', month: '2026-12', bounds: monthBounds('2026-12') }).monthly).toBe(true);
  });
});
