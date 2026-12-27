import { describe, expect, it } from 'vitest';
import { fmtMs } from '../lib/duration';

describe('durations', () => {
  it('shows milliseconds, then seconds', () => {
    expect([0, 999, 1000, 2450, 9999, 10_000, 42_400].map(fmtMs)).toEqual(
      ['0 ms', '999 ms', '1.0 s', '2.5 s', '10.0 s', '10 s', '42 s']);
  });
});
