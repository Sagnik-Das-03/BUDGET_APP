// @vitest-environment jsdom
import { cleanup, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import { GoalSplit } from '../components/GoalSplit';
import { budgetSplit } from '../lib/budgetSplit';
import { setNumbersShown } from '../lib/numbers';
import type { Category } from '../lib/types';

const cat = (name: string, essential: boolean, expense = true) =>
  ({ name, is_essential: essential, counts_as_expense: expense }) as Category;
const CATS = [cat('RENT', true), cat('Food', false), cat('SIP', false, false)];

beforeEach(() => setNumbersShown(true));
afterEach(cleanup);

describe('the goals bar', () => {
  it('labels what is not planned as Unallocated', () => {
    render(<GoalSplit parts={budgetSplit(CATS, { RENT: 30000, Food: 10000, SIP: 20000 }, 80000)} base={80000} />);
    expect(screen.getByText('Unallocated').closest('li')!.textContent).toMatch(/^Unallocated25(\.0)?%\(₹20,000\)$/);
    expect(screen.queryByText(/Over the monthly budget/)).toBeNull();
  });

  it('says by how much the goals are over, and keeps the bar inside', () => {
    const { container } = render(<GoalSplit parts={budgetSplit(CATS, { RENT: 34999, Food: 17500, SIP: 44998 }, 90700)} base={90700} />);
    expect(screen.queryByText('Unallocated')).toBeNull();
    expect(screen.getByText(/Over the monthly budget by 7\.5% \(₹6,797\)/)).toBeTruthy();
    const widths = [...container.querySelectorAll<HTMLElement>('[aria-hidden="true"] > span')].map((s) => parseFloat(s.style.width));
    expect(widths.reduce((a, b) => a + b, 0)).toBeCloseTo(100, 5);
  });

  it('without a budget, shows parts of what is planned and no Unallocated', () => {
    render(<GoalSplit parts={budgetSplit(CATS, { RENT: 3000, Food: 1000 }, null)} base={null} />);
    expect(screen.getByText('of what is planned')).toBeTruthy();
    expect(screen.queryByText('Unallocated')).toBeNull();
  });
});
