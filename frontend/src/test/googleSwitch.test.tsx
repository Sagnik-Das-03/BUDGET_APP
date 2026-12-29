// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { CODE_NEEDED } from '../lib/twoStep';

class FakeApiError extends Error {
  status: number;
  constructor(message: string, status: number) { super(message); this.status = status; }
}

const server = vi.hoisted(() => ({
  calls: [] as unknown[][], way: 'key' as 'key' | 'signin', twoStep: false, pending: false,
}));
vi.mock('../lib/api', () => ({
  api: {
    googleSwitch: async () => ({
      account: 'Ravi', way: server.way, client_configured: true, signed_in_as: null, same_google: [], pending: server.pending,
      profiles: [{ name: 'Ravi', sheet: 's1', conflicts: 0 }],
    }),
    googleSwitchToSignin: async (password: string, code?: string) => {
      server.calls.push(['to_signin', password, code]);
      if (server.twoStep && !code) throw new FakeApiError(CODE_NEEDED, 401);
      return { synced: [] };
    },
    googleStart: async () => { server.calls.push(['start']); return { url: 'https://accounts.example/' }; },
    googleSwitchCancel: async () => ({ pending: false }),
    googleSwitchToKey: async (key: string, password: string) => {
      server.calls.push(['to_key', JSON.parse(key).client_email, password]);
      return { moved: ['Ravi'], way: 'key' };
    },
  },
}));
const { GoogleSwitchCard } = await import('../components/GoogleSwitch');

const assign = vi.fn();
function show() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><GoogleSwitchCard /></QueryClientProvider>);
}

beforeEach(() => {
  Object.assign(server, { calls: [], way: 'key', twoStep: false, pending: false });
  assign.mockReset();
  Object.defineProperty(window, 'location', { value: { ...window.location, assign }, writable: true });
});
afterEach(cleanup);

describe('switching how an account reaches Google', () => {
  it('syncs first, then opens Google, asking for the two-step code when it is on', async () => {
    server.twoStep = true;
    show();
    fireEvent.click(await screen.findByRole('button', { name: 'Switch to Google sign-in' }));
    fireEvent.change(screen.getByLabelText('Your password'), { target: { value: 'ravi-pw' } });
    fireEvent.click(screen.getByRole('button', { name: 'Sync and sign in' }));
    const box = await screen.findByLabelText('Code from your authenticator app');
    expect(assign).not.toHaveBeenCalled();
    fireEvent.change(box, { target: { value: '123456' } });
    fireEvent.click(screen.getByRole('button', { name: 'Sync and sign in' }));
    await waitFor(() => expect(assign).toHaveBeenCalledWith('https://accounts.example/'));
    expect(server.calls).toEqual([['to_signin', 'ravi-pw', undefined], ['to_signin', 'ravi-pw', '123456'], ['start']]);
  });

  it('switches back to a key with the chosen file, keeping the Sheets', async () => {
    server.way = 'signin';
    show();
    fireEvent.click(await screen.findByRole('button', { name: 'Switch to a service account key' }));
    const file = new File([JSON.stringify({ type: 'service_account', client_email: 'w@p.iam.gserviceaccount.com' })], 'writer.json',
      { type: 'application/json' });
    fireEvent.change(screen.getByLabelText('Service account key file'), { target: { files: [file] } });
    expect(await screen.findByText('writer.json')).toBeTruthy();
    fireEvent.change(screen.getByLabelText('Your password'), { target: { value: 'ravi-pw' } });
    fireEvent.click(screen.getByRole('button', { name: 'Switch' }));
    expect(await screen.findByText(/Ravi keeps the same Sheet, now with the key/)).toBeTruthy();
    expect(server.calls).toEqual([['to_key', 'w@p.iam.gserviceaccount.com', 'ravi-pw']]);
  });

  it('offers to finish a switch that was synced but not signed in yet', async () => {
    server.pending = true;
    show();
    fireEvent.click(await screen.findByRole('button', { name: 'Continue to Google' }));
    await waitFor(() => expect(assign).toHaveBeenCalled());
  });
});
