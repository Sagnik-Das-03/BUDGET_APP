import { describe, expect, it } from 'vitest';
import { fySpan, monthSpan, quarterOf, quarterSpan, shiftMonthValue, yearBounds } from '../lib/dates';

describe('periods', () => {
  it('knows month ends, leap years included', () => {
    expect(monthSpan('2028-02')).toEqual({ date_from: '2028-02-01', date_to: '2028-02-29' });
    expect(monthSpan('2026-02').date_to).toBe('2026-02-28');
  });

  it('crosses year ends when moving months', () => {
    expect(shiftMonthValue('2026-12', 1)).toBe('2027-01');
    expect(shiftMonthValue('2026-01', -13)).toBe('2024-12');
  });

  it('puts a month in its quarter and financial year (April to March)', () => {
    expect(quarterSpan('2026-05')).toEqual({ date_from: '2026-04-01', date_to: '2026-06-30' });
    expect(fySpan('2027-02')).toEqual({ date_from: '2026-04-01', date_to: '2027-03-31' });
    expect(quarterOf('2026-04', true)).toBe(1);
    expect(quarterOf('2026-04', false)).toBe(2);
    expect(yearBounds('2022')).toEqual({ date_from: '2022-01-01', date_to: '2022-12-31' });
  });
});
