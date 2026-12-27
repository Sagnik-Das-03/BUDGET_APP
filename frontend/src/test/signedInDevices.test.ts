import { describe, expect, it } from 'vitest';
import { lastUsed } from '../components/SignedInDevices';

describe('lastUsed', () => {
  const now = Date.UTC(2026, 11, 27, 12, 0, 0);
  const ago = (minutes: number) => now / 1000 - minutes * 60;
  it('says how long ago, then the date', () => {
    expect(lastUsed(ago(2), now)).toBe('just now');
    expect(lastUsed(ago(5), now)).toBe('5 min ago');
    expect(lastUsed(ago(59), now)).toBe('59 min ago');
    expect(lastUsed(ago(60), now)).toBe('1 h ago');
    expect(lastUsed(ago(23 * 60 + 59), now)).toBe('23 h ago');
    expect(lastUsed(ago(24 * 60), now)).toMatch(/2026/);
  });
});
