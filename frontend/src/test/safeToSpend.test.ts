import { describe, expect, it } from 'vitest';
import { leftOver, safeToSpend } from '../lib/safeToSpend';

describe('safe to spend today', () => {
  it('shares what is free for everyday spending over the days left, today included', () => {
    // 6,000 likely left after 4,000 of expected everyday spending: 10,000 free over 5 days.
    expect(safeToSpend(6000, 4000, 4)).toEqual({ total: 10000, days: 5, perDay: 2000 });
  });

  it('is nothing once bills and savings to come take it all', () => {
    expect(safeToSpend(-5000, 3000, 9)).toEqual({ total: -2000, days: 10, perDay: 0 });
  });
});

describe('left over', () => {
  it('takes out spending and set-aside money, and counts money moved between profiles', () => {
    // 50,000 in, 30,000 spent, 10,000 saved, 2,000 in from another profile, 500 out to one.
    expect(leftOver(50000, 30000, 10000, 2000, 500)).toBe(11500);
  });
});
