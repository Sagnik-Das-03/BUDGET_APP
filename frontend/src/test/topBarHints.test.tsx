// @vitest-environment jsdom
// The top-right icons carry the app's own label (no browser title), and the
// label doesn't get in the way of the drawer the same button opens. The first
// row of figures on the Dashboard reads larger.
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, describe, expect, it, vi } from 'vitest';

globalThis.ResizeObserver ??= class { observe() {} unobserve() {} disconnect() {} } as never;
vi.mock('../lib/api', async () => {
  const { EMPTY } = await import('./emptyServer');
  const mine: Record<string, unknown> = {
    capabilities: async () => ({ read_only: false, here: true, features: { sync_logs: true }, ai: {} }),
    syncLogs: async () => [],
  };
  const api = new Proxy(EMPTY, { get: (t, name: string) => mine[name] ?? t[name] });
  return { api, ApiError: class extends Error { status = 0; } };
});
const { TopRightDrawers } = await import('../components/TopRightDrawers');
const { KpiRow } = await import('../components/KpiRow');

function show(node: React.ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><MemoryRouter>{node}</MemoryRouter></QueryClientProvider>);
}
afterEach(() => { cleanup(); localStorage.clear(); });

describe('the top-right icons', () => {
  it('show their own label on focus, and the button still opens its drawer', async () => {
    show(<TopRightDrawers />);
    const logs = await screen.findByRole('button', { name: 'Sync logs' });
    expect(logs.getAttribute('title')).toBeNull();
    act(() => logs.focus());
    expect((await screen.findByRole('tooltip')).textContent).toContain('Sync logs');
    fireEvent.click(logs);
    expect(await screen.findByRole('dialog')).toBeTruthy();
  });

  it('have no browser titles left', async () => {
    show(<TopRightDrawers />);
    await screen.findByRole('button', { name: 'Sync logs' });
    const titled = screen.getAllByRole('button').filter((b) => b.hasAttribute('title'));
    expect(titled.map((b) => b.getAttribute('aria-label'))).toEqual([]);
  });
});

describe('the Dashboard figures', () => {
  it('make the first row larger, following the columns on each screen width', () => {
    const tiles = Array.from({ length: 8 }, (_, i) => ({ id: `t${i}`, label: `Tile ${i}`, value: `${i}` }));
    show(<KpiRow tiles={tiles} revealed />);
    const value = (i: number) => screen.getByText(`${i}`, { selector: 'div' }).className;
    expect(value(0)).toContain('text-xl');
    expect(value(1)).toContain('text-xl');
    expect(value(2)).toContain('sm:text-xl');
    expect(value(3)).toContain('lg:text-xl');
    expect(value(5)).toContain('xl:text-xl');
    expect(value(6)).not.toContain('text-xl');
    expect(value(6)).toContain('text-base');
  });
});
