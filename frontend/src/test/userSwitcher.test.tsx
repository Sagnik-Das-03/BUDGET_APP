// @vitest-environment jsdom
// The profile switcher: only the logged-in account's profiles, a search over
// a long list, a switch that reloads the page (so nothing of the last profile
// stays on screen), and logging out.
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

const server = vi.hoisted(() => ({ calls: [] as unknown[][], tenants: [] as { username: string; is_active: boolean }[], fail: false }));
vi.mock('../lib/api', async () => {
  const { EMPTY } = await import('./emptyServer');
  const mine: Record<string, unknown> = {
    capabilities: async () => ({ read_only: false, features: { account_settings: true }, here: true }),
    listUsers: async () => server.tenants.map((t) => ({ ...t, tags: [], account: 'Home', is_admin: false })),
    accountMe: async () => ({ username: 'Home', tenants: server.tenants }),
    accountSync: async () => [],
    activateUser: async (name: string) => { server.calls.push(['activate', name]); if (server.fail) throw new Error('That profile is locked.'); return {}; },
    accountLogout: async () => { server.calls.push(['logout']); return {}; },
  };
  const api = new Proxy({}, { get: (_t, name: string) => mine[name] ?? (EMPTY as Record<string, unknown>)[name] });
  return { api, ApiError: class extends Error { status = 0; } };
});
const { UserSwitcher } = await import('../components/UserSwitcher');

const location = { reload: vi.fn(), href: '/' };
beforeEach(() => { Object.defineProperty(window, 'location', { value: location, configurable: true, writable: true }); });
afterEach(() => { cleanup(); server.calls = []; server.fail = false; location.reload.mockClear(); location.href = '/'; });

function show(names: string[]) {
  server.tenants = names.map((username, i) => ({ username, is_active: i === 0 }));
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><MemoryRouter><UserSwitcher /></MemoryRouter></QueryClientProvider>);
}
const open = async (first: string) => fireEvent.click(await screen.findByRole('button', { name: new RegExp(first) }));

describe('the profile switcher', () => {
  it("switches to another of the account's profiles and reloads the page", async () => {
    show(['Household', 'Trip']);
    await open('Household');
    expect(screen.getByRole('link', { name: /Account settings/ }).getAttribute('href')).toBe('/account-settings');
    fireEvent.click(screen.getByRole('button', { name: 'Trip' }));
    await vi.waitFor(() => expect(location.reload).toHaveBeenCalled());
    expect(server.calls).toEqual([['activate', 'Trip']]);
  });

  it("says why a switch didn't happen, and stays", async () => {
    server.fail = true;
    show(['Household', 'Trip']);
    await open('Household');
    fireEvent.click(screen.getByRole('button', { name: 'Trip' }));
    expect(await screen.findByText('That profile is locked.')).toBeTruthy();
    expect(location.reload).not.toHaveBeenCalled();
  });

  it('a long list gets a search box', async () => {
    show(['Household', ...Array.from({ length: 9 }, (_, i) => `Profile ${i + 1}`)]);
    await open('Household');
    fireEvent.change(screen.getByLabelText('Find a profile'), { target: { value: 'profile 7' } });
    expect(screen.getByRole('button', { name: 'Profile 7' })).toBeTruthy();
    expect(screen.queryByRole('button', { name: 'Profile 2' })).toBeNull();
    fireEvent.change(screen.getByLabelText('Find a profile'), { target: { value: 'nothing like it' } });
    expect(screen.getByText('No profile matches.')).toBeTruthy();
  });

  it('logs out and goes to the login page', async () => {
    show(['Household']);
    await open('Household');
    fireEvent.click(screen.getByRole('button', { name: /Log out of Home/ }));
    await vi.waitFor(() => expect(location.href).toBe('/login'));
    expect(server.calls).toEqual([['logout']]);
  });
});
