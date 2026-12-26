// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

const server = vi.hoisted(() => ({ accounts: [] as string[], calls: [] as unknown[][], readOnly: false, fail: false }));
vi.mock('../lib/api', () => ({
  api: {
    capabilities: async () => ({ read_only: server.readOnly, features: { admin: !server.readOnly } }),
    listLoginAccounts: async () => server.accounts.map((username) => ({ username, deleted_at: null })),
    createAccount: async (name: string) => { server.calls.push(['account', name]); server.accounts.push(name); },
    accountLogin: async (name: string, password: string) => { server.calls.push(['login', name, password]); return { tenants: [] }; },
    createTenant: async (account: string, name: string, more?: unknown) => {
      if (server.fail) throw new Error('Disk is full');
      server.calls.push(['profile', account, name, more]);
    },
    activateUser: async (name: string) => { server.calls.push(['open', name]); },
  },
}));
const { Login } = await import('../pages/Login');
const { accountName } = await import('../components/Welcome');

function show() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><Login /></QueryClientProvider>);
}

beforeEach(() => { Object.assign(server, { accounts: [], calls: [], readOnly: false, fail: false }); });
afterEach(cleanup);

describe('the first start', () => {
  it('asks only for a name, then makes the account and its profile and opens it', async () => {
    show();
    fireEvent.change(await screen.findByLabelText('Your name'), { target: { value: 'Asha Roy' } });
    expect(screen.queryByText('Admin')).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: 'Start' }));
    await waitFor(() => expect(server.calls.at(-1)).toEqual(['open', 'Personal']));
    expect(server.calls).toEqual([
      ['account', 'Asha-Roy'], ['login', 'Asha-Roy', ''], ['profile', 'Asha-Roy', 'Personal', undefined], ['open', 'Personal']]);
  });

  it('puts made-up data in a profile of its own, and only when asked', async () => {
    show();
    fireEvent.change(await screen.findByLabelText('Your name'), { target: { value: 'Asha' } });
    fireEvent.click(screen.getByRole('checkbox'));
    fireEvent.click(screen.getByRole('button', { name: 'Start' }));
    await waitFor(() => expect(server.calls.at(-1)).toEqual(['open', 'Example']));
    expect(server.calls.filter((c) => c[0] === 'profile')).toEqual([
      ['profile', 'Asha', 'Personal', undefined], ['profile', 'Asha', 'Example', { seedDemoData: true }]]);
  });

  it('goes on to the usual login if it stopped halfway', async () => {
    server.fail = true;
    show();
    fireEvent.change(await screen.findByLabelText('Your name'), { target: { value: 'Asha' } });
    fireEvent.click(screen.getByRole('button', { name: 'Start' }));
    expect(await screen.findByRole('button', { name: 'Asha' })).toBeTruthy();
  });

  it('is not shown once there is an account, nor on the phone', async () => {
    server.accounts = ['Asha'];
    show();
    expect(await screen.findByRole('button', { name: 'Asha' })).toBeTruthy();
    expect(screen.queryByLabelText('Your name')).toBeNull();
    cleanup();
    Object.assign(server, { accounts: [], readOnly: true });
    show();
    expect(await screen.findByText(/No accounts yet/)).toBeTruthy();
    expect(screen.queryByLabelText('Your name')).toBeNull();
  });
});

describe('accountName', () => {
  it('turns what people type into what the server takes', () => {
    expect(['Asha', ' Asha Roy ', 'José', 'D\'Souza', '---', 'সাগ্নিক', 'a'.repeat(50)].map(accountName))
      .toEqual(['Asha', 'Asha-Roy', 'Jose', 'D-Souza', '', '', 'a'.repeat(32)]);
  });
});
