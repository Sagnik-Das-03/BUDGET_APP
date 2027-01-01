// @vitest-environment jsdom
// The sidebar: everyday pages first, the rest under Tools; Conflicts and Trash
// only while they hold something, with how many; and a Close app button that
// asks first, then hands over to the closing screen.
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { renderHook } from '@testing-library/react';

globalThis.ResizeObserver ??= class { observe() {} unobserve() {} disconnect() {} } as never;
const server = vi.hoisted(() => ({ conflicts: 0, trash: 0, canClose: true }));
vi.mock('../lib/api', async () => {
  const { EMPTY } = await import('./emptyServer');
  const mine: Record<string, unknown> = {
    capabilities: async () => ({ read_only: false, here: true, can_close: server.canClose,
      features: { recurring: true, import: true, compare: true, conflicts: true, trash: true, settings: true, account_view: true, account_settings: true } }),
    listUsers: async () => [{ username: 'Household', is_active: true, is_admin: false, account: 'demo', tags: [] }],
    syncStatus: async () => ({ state: 'idle', conflicts: server.conflicts, steps: [], waiting: 0, off: false, started_at: null, transactions_synced_at: null, last_synced_at: null, google_wait_seconds: 0, last_summary: null, last_error: null }),
    listTrash: async () => Array.from({ length: server.trash }, (_, i) => ({ transaction_id: `T${i}` })),
  };
  const api = new Proxy(EMPTY, { get: (t, name: string) => mine[name] ?? t[name] });
  return { api, ApiError: class extends Error { status = 0; } };
});
const { NavBar } = await import('../components/NavBar');
const { useClosing, stopClosing } = await import('../lib/closing');

function show() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><MemoryRouter><NavBar /></MemoryRouter></QueryClientProvider>);
}
// The sidebar (from md up); the phone's menu holds the same once opened.
const sidebar = () => within(document.querySelector('aside')!);

afterEach(() => { cleanup(); stopClosing(); Object.assign(server, { conflicts: 0, trash: 0, canClose: true }); });

describe('the sidebar', () => {
  it('lists everyday pages, then Tools, then Settings; no Conflicts or Trash while empty', async () => {
    show();
    const nav = sidebar();
    await nav.findByText('Tools');
    const names = nav.getAllByRole('link').map((a) => a.textContent);
    expect(names.slice(0, 6)).toEqual(['Dashboard', 'Transactions', 'Recurring', 'Import', 'Compare', 'Settings']);
    expect(nav.queryByRole('link', { name: /Conflicts/ })).toBeNull();
    expect(nav.queryByRole('link', { name: /Trash/ })).toBeNull();
  });

  it('shows Conflicts and Trash with how many they hold', async () => {
    Object.assign(server, { conflicts: 2, trash: 5 });
    show();
    expect((await sidebar().findByRole('link', { name: /Conflicts/ })).textContent).toBe('Conflicts2');
    expect((await sidebar().findByRole('link', { name: /Trash/ })).textContent).toBe('Trash5');
  });
});

describe('Close app', () => {
  it('asks first, and closes only once confirmed', async () => {
    show();
    const closing = renderHook(() => useClosing());
    fireEvent.click(await sidebar().findByRole('button', { name: /Close app/ }));
    const ask = await screen.findByRole('alertdialog');
    expect(within(ask).getByText('Close Budget Tracker?')).toBeTruthy();
    fireEvent.click(within(ask).getByRole('button', { name: 'Cancel' }));
    expect(closing.result.current).toBeNull();
    fireEvent.click(sidebar().getByRole('button', { name: /Close app/ }));
    fireEvent.click(within(await screen.findByRole('alertdialog')).getByRole('button', { name: 'Close app' }));
    await vi.waitFor(() => expect(closing.result.current).toBe('close'));
  });

  it('is not there where the app cannot be closed (another device, the phone)', async () => {
    server.canClose = false;
    show();
    await sidebar().findByText('Tools');
    expect(sidebar().queryByRole('button', { name: /Close app/ })).toBeNull();
  });

  it('lines the sync buttons and Close app up under the sync line, not indented or pushed right', async () => {
    show();
    const syncNow = await sidebar().findByRole('button', { name: /Sync now/ });
    const close = sidebar().getByRole('button', { name: /Close app/ });
    const status = sidebar().getByTitle('Show sync details');
    // Their own row, which takes back the buttons' padding (-ml-2) so each icon starts at the status icon's edge.
    expect(syncNow.parentElement!.className).toContain('-ml-2');
    expect(syncNow.parentElement!.contains(status)).toBe(false);
    expect(close.parentElement!.className).toContain('-ml-2');
    expect(close.parentElement!.className).not.toContain('justify-end');
  });
});
