// @vitest-environment jsdom
import { act, cleanup, render, screen } from '@testing-library/react';
import { afterEach, expect, test, vi } from 'vitest';
import { useToday } from '../lib/useNow';

function Today() {
  return <p>{useToday()}</p>;
}

afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

test('a page left open past midnight moves on to the new day', () => {
  vi.useFakeTimers();
  vi.setSystemTime(new Date(2026, 11, 30, 23, 59, 30));
  render(<Today />);
  expect(screen.getByText('2026-12-30')).toBeTruthy();
  act(() => { vi.advanceTimersByTime(60_000); });
  expect(screen.getByText('2026-12-31')).toBeTruthy();
});
