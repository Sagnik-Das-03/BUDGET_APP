// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import type { SaveTargets } from '../lib/types';
import { setNumbersShown } from '../lib/numbers';

const LAPTOP = { key: 'target|ab12', name: 'Laptop', amount: 60000, monthly: 10000, start: '2026-12-30', due: '2027-06-01',
  saved: 20000, months_left: 4, source: 'target' as const };
const server = vi.hoisted(() => ({ view: null as unknown, added: [] as unknown[], removed: [] as string[] }));
vi.mock('../lib/api', () => ({ api: {
  saveTargets: async () => server.view,
  addSaveTarget: async (...args: unknown[]) => { server.added.push(args); return server.view; },
  removeSaveTarget: async (id: string) => { server.removed.push(id); return { targets: [], monthly: 0 }; },
} }));
const { SaveTargetsCard } = await import('../components/SaveTargetsCard');

function show(readOnly = false) {
  setNumbersShown(true);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><SaveTargetsCard readOnly={readOnly} /></QueryClientProvider>);
}

afterEach(() => { cleanup(); server.added = []; server.removed = []; });

describe('saving up for', () => {
  it("shows each target's month share and how far along it should be", async () => {
    server.view = { targets: [LAPTOP], monthly: 10000 } satisfies SaveTargets;
    show();
    expect(await screen.findByText('Laptop')).toBeTruthy();
    expect(screen.getByText(/20,000 of .*60,000 by now/)).toBeTruthy();
    expect(screen.getByRole('progressbar', { name: /Laptop/ }).getAttribute('aria-valuenow')).toBe('33');
    fireEvent.click(screen.getByRole('button', { name: 'Remove Laptop' }));
    await vi.waitFor(() => expect(server.removed).toEqual(['ab12']));
  });

  it('adds one by the first of the month picked', async () => {
    server.view = { targets: [], monthly: 0 } satisfies SaveTargets;
    show();
    fireEvent.change(await screen.findByLabelText('For'), { target: { value: ' Trip ' } });
    fireEvent.change(screen.getByLabelText('Amount'), { target: { value: '24000' } });
    fireEvent.change(screen.getByLabelText('By'), { target: { value: '2027-08' } });
    fireEvent.click(screen.getByRole('button', { name: 'Add target' }));
    await vi.waitFor(() => expect(server.added).toEqual([['Trip', 24000, '2027-08-01']]));
  });

  it('shows nothing to look at when it cannot add and has none', async () => {
    server.view = { targets: [], monthly: 0 } satisfies SaveTargets;
    show(true);
    await new Promise((r) => setTimeout(r, 20));
    expect(screen.queryByRole('region', { name: 'Saving up for' })).toBeNull();
  });
});
