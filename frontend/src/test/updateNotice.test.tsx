// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import type { UpdateStatus } from '../lib/types';

const idle: UpdateStatus = { current: 'v1.59', latest: 'v1.60', step: 'idle', progress: 0, error: null };
const server = vi.hoisted(() => ({ status: null as unknown, down: false, started: 0, checked: 0, published: null as string | null }));
vi.mock('../lib/api', () => ({
  api: {
    updateStatus: async () => { if (server.down) throw new Error('closed'); return server.status; },
    checkForUpdate: async () => { server.checked += 1; return { ...(server.status as object), latest: server.published }; },
    installUpdate: async () => { server.started += 1; server.status = { ...(server.status as object), step: 'downloading', progress: 0.4 }; },
  },
}));
const { UpdateNotice } = await import('../components/UpdateNotice');

function show(onlyNew = false) {
  const reload = vi.fn();
  render(<QueryClientProvider client={new QueryClient()}><UpdateNotice reload={reload} onlyNew={onlyNew} /></QueryClientProvider>);
  return reload;
}
afterEach(cleanup);

describe('UpdateNotice', () => {
  it('on the login screen: a newer version shows, Check for updates does not', async () => {
    server.status = { ...idle, latest: null, can_check: true };
    show(true);
    await new Promise((r) => setTimeout(r, 50));
    expect(screen.queryByRole('button', { name: 'Check for updates' })).toBeNull();
    cleanup();
    server.status = { ...idle, can_check: true };
    show(true);
    expect(await screen.findByText('v1.60 is available')).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Update' })).toBeTruthy();
  });

  it('offers Check for updates on an installed copy, and says when it is up to date', async () => {
    Object.assign(server, { status: { ...idle, latest: null, can_check: true }, checked: 0, published: null });
    show();
    fireEvent.click(await screen.findByRole('button', { name: 'Check for updates' }));
    expect(await screen.findByText('Up to date (v1.59)')).toBeTruthy();
    server.published = 'v1.60';  // published since
    fireEvent.click(screen.getByRole('button', { name: 'Check for updates' }));
    expect(await screen.findByRole('button', { name: 'Update' })).toBeTruthy();
    expect(server.checked).toBe(2);
  });

  it('shows nothing when there is nothing newer', async () => {
    server.status = { ...idle, latest: null };
    show();
    await new Promise((r) => setTimeout(r, 50));
    expect(screen.queryByRole('status')).toBeNull();
  });

  it('updates in one click, waits while the app is closed, and loads the new page', async () => {
    Object.assign(server, { status: idle, started: 0 });
    const reload = show();
    fireEvent.click(await screen.findByRole('button', { name: 'Update' }));
    expect(await screen.findByText('Downloading v1.60: 40%')).toBeTruthy();
    expect(server.started).toBe(1);
    server.down = true;
    await new Promise((r) => setTimeout(r, 1500));
    expect(screen.getByRole('status')).toBeTruthy();
    expect(reload).not.toHaveBeenCalled();
    Object.assign(server, { down: false, status: { ...idle, current: 'v1.60', latest: null } });
    await waitFor(() => expect(reload).toHaveBeenCalled(), { timeout: 3000 });
  });

  it('says what went wrong and offers another try', async () => {
    server.status = { ...idle, step: 'failed', error: "The download didn't arrive whole. Try again." };
    show();
    expect(await screen.findByRole('button', { name: 'Try again' })).toBeTruthy();
    expect(screen.getByText(/didn't arrive whole/)).toBeTruthy();
  });
});
