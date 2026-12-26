// @vitest-environment jsdom
import { act, render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { useKept } from '../lib/kept';

function Counter() {
  const [n, setN] = useKept('test.counter', 0);
  return <button onClick={() => setN((v) => v + 1)}>{n}</button>;
}

describe('state kept through a page rebuild', () => {
  it('survives the page being unmounted and mounted again', () => {
    const first = render(<Counter />);
    act(() => screen.getByRole('button').click());
    act(() => screen.getByRole('button').click());
    first.unmount();  // hiding or showing amounts rebuilds the page
    render(<Counter />);
    expect(screen.getByRole('button').textContent).toBe('2');
  });
});
