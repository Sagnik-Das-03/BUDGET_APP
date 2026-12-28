import { describe, expect, it } from 'vitest';
import { dueIn } from '../lib/dueIn';

describe('dueIn', () => {
  it('says when, in months', () => {
    expect(dueIn(0)).toBe('due this month');
    expect(dueIn(1)).toBe('due next month');
    expect(dueIn(5)).toBe('due in 5 months');
  });
});
