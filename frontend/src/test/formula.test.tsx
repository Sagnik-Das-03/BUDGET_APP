// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { useState } from 'react';
import { afterEach, describe, expect, it } from 'vitest';
import { FormulaBuilder, FormulaChips } from '../components/FormulaBuilder';
import { analyse, formulaFromTokens, parseFormula, withoutValue, type Token } from '../lib/formula';
import type { KpiVariable } from '../lib/types';

const VARS: KpiVariable[] = [
  { name: 'income', label: 'Income', kind: 'total', hint: '' },
  { name: 'food', label: 'Food', kind: 'group', hint: '' },
];
const KNOWN = new Set(VARS.map((v) => v.name));
const tokens = (formula: string) => parseFormula(formula);
const text = (t: Token[]) => formulaFromTokens(t);

describe('formula tokens', () => {
  it('reads a saved formula and writes it back the same', () => {
    expect(tokens('(income - food) / income * 100')).toEqual([
      { t: '(' }, { t: 'var', v: 'income' }, { t: 'op', v: '-' }, { t: 'var', v: 'food' }, { t: ')' },
      { t: 'op', v: '/' }, { t: 'var', v: 'income' }, { t: 'op', v: '*' }, { t: 'num', v: 100 }]);
    expect(text(tokens('(income-food)/income*100'))).toBe('( income - food ) / income * 100');
    expect(tokens('food * 1.5')[2]).toEqual({ t: 'num', v: 1.5 });
  });

  it('drops what it cannot read, so the builder shows it as incomplete', () => {
    expect(text(tokens('income % food ^ 2'))).toBe('income food 2');
  });

  it('says what is still missing', () => {
    expect(analyse([], KNOWN).problem).toBe('Pick a value to start.');
    expect(analyse(tokens('income -'), KNOWN).problem).toBe('Add a value after −.');
    expect(analyse(tokens('('), KNOWN).problem).toBe('Add a value inside the bracket.');
    expect(analyse(tokens('((income'), KNOWN).problem).toBe('Close 2 brackets.');
    expect(analyse(tokens('(income'), KNOWN).problem).toBe('Close 1 bracket.');
    expect(analyse(tokens('income + rent'), KNOWN).problem).toBe('"rent" no longer exists. Click it to replace or remove it.');
    const done = analyse(tokens('(income - food) / income'), KNOWN);
    expect(done).toEqual({ open: 0, expectValue: false, complete: true, problem: null });
  });

  it('taking a value out keeps a well-formed formula', () => {
    const f = tokens('income - food');
    expect(text(withoutValue(f, 2))).toBe('income'); // with the operator before it
    expect(text(withoutValue(f, 0))).toBe('food'); // the first: with the one after
    expect(text(withoutValue(tokens('income + (food)'), 3))).toBe('income'); // and its empty brackets
    expect(text(withoutValue(tokens('((food))'), 2))).toBe('');
    expect(text(withoutValue(tokens('(income + food) * 2'), 1))).toBe('( food ) * 2');
  });
});

function Builder({ start = '' }: { start?: string }) {
  const [t, setT] = useState<Token[]>(tokens(start));
  return <><FormulaBuilder tokens={t} onChange={setT} variables={VARS} /><output>{text(t)}</output></>;
}
const box = () => screen.getByLabelText('Formula');
/** A button to add or edit with, not a part of the formula. */
const button = (name: string) => screen.getAllByRole('button', { name })
  .find((b) => !box().contains(b)) as HTMLButtonElement;
/** A part of the formula, to click and change. */
const part = (name: string) => within(box()).getByRole('button', { name });
const formula = () => screen.getByRole('status').textContent;

afterEach(cleanup);

describe('formula builder', () => {
  it('only offers the moves that keep it well-formed', () => {
    render(<Builder />);
    expect(screen.getByText('Pick a value to start.')).toBeTruthy();
    expect(button('plus').disabled).toBe(true);
    expect(button('close bracket').disabled).toBe(true);
    fireEvent.click(button('open bracket'));
    fireEvent.click(button('Income'));
    expect(button('Food').disabled).toBe(true); // a value can't follow a value
    fireEvent.click(button('minus'));
    fireEvent.click(button('Food'));
    expect(screen.getByText('Close 1 bracket.')).toBeTruthy();
    fireEvent.click(button('close bracket'));
    fireEvent.click(button('divided by'));
    fireEvent.change(screen.getByLabelText('Number to add'), { target: { value: '-3' } });
    expect(button('Add number').disabled).toBe(true); // no negative numbers
    fireEvent.change(screen.getByLabelText('Number to add'), { target: { value: '12' } });
    fireEvent.keyDown(screen.getByLabelText('Number to add'), { key: 'Enter' });
    expect(formula()).toBe('( income - food ) / 12');
    expect(screen.getByText('Formula complete. Click any part to change it.')).toBeTruthy();
  });

  it('a part clicked is swapped only for its own kind', () => {
    render(<Builder start="income - food" />);
    fireEvent.click(part('−'));
    expect(screen.getByText('Pick another operator to put here.')).toBeTruthy();
    expect(button('Income').disabled).toBe(true);
    fireEvent.click(button('times'));
    expect(formula()).toBe('income * food');
    fireEvent.click(part('Food'));
    expect(button('times').disabled).toBe(true);
    fireEvent.click(button('Income'));
    expect(formula()).toBe('income * income');
  });

  it('removes a part, undoes the last one, and clears', () => {
    render(<Builder start="income - food + 2" />);
    fireEvent.click(part('Food'));
    fireEvent.click(button('Remove'));
    expect(formula()).toBe('income + 2');
    fireEvent.click(button('Undo last'));
    expect(formula()).toBe('income +');
    fireEvent.click(button('Clear'));
    expect(formula()).toBe('');
    expect(button('Clear').disabled).toBe(true);
  });

  it('chips show each name by its label', () => {
    render(<FormulaChips formula="food / income * 100" variables={VARS} />);
    expect(['Food', 'Income', '100'].every((t) => screen.getByText(t))).toBe(true);
    expect(screen.getByText('÷')).toBeTruthy();
  });
});
