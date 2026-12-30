import { expect, test } from 'vitest';
import { convertTyped, goalBoxText, goalPercent } from '../lib/goalInput';

const BASE = 90787;

test('money is saved as its percent of the monthly budget', () => {
  expect(goalPercent(26000, 'money', BASE)).toEqual({ percent: 28.64 });
  expect(goalPercent(28.5, 'percent', BASE)).toEqual({ percent: 28.5 });
});

test('limits: above 0, at most the budget, at least 0.01%', () => {
  expect(goalPercent(0, 'money', BASE)).toEqual({ error: 'Enter an amount above 0' });
  expect(goalPercent(BASE, 'money', BASE)).toEqual({ percent: 100 });
  expect(goalPercent(BASE + 1, 'money', BASE)).toEqual({ error: 'Enter at most the monthly budget' });
  expect(goalPercent(101, 'percent', BASE)).toEqual({ error: 'Enter at most 100%' });
  expect(goalPercent(1, 'money', BASE)).toEqual({ error: 'That is less than 0.01% of the monthly budget' });
});

test('the box shows a saved goal in either unit, and switching keeps what was typed', () => {
  expect(goalBoxText('money', 28.5, 25874.3)).toBe('25874');
  expect(goalBoxText('percent', 28.5, 25874.3)).toBe('28.5');
  expect(goalBoxText('percent', null, undefined)).toBe('');
  expect(convertTyped('10', 'money', BASE)).toBe('9079');
  expect(convertTyped('9079', 'percent', BASE)).toBe('10');
  expect(convertTyped('', 'money', BASE)).toBe('');
});
