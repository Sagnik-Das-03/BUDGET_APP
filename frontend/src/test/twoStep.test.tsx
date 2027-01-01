// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { CODE_NEEDED } from '../lib/twoStep';

class FakeApiError extends Error {
  status: number;
  constructor(message: string, status: number) { super(message); this.status = status; }
}

const server = vi.hoisted(() => ({ calls: [] as unknown[][], here: true }));
vi.mock('../lib/api', () => ({
  api: {
    capabilities: async () => ({ read_only: false, here: server.here, features: { admin: true } }),
    listLoginAccounts: async () => [{ username: 'Asha', deleted_at: null }],
    accountLogin: async (name: string, password: string, code?: string) => {
      server.calls.push(['login', name, password, code]);
      if (!code) throw new FakeApiError(CODE_NEEDED, 401);
      if (code !== '123456') throw new FakeApiError('Wrong code.', 403);
      return { tenants: [{ username: 'Asha-HDFC', is_active: true }] };
    },
    activateUser: async (name: string) => { server.calls.push(['open', name]); },
    twoStepReset: async (who: unknown, code: string, password: string) => { server.calls.push(['reset', who, code, password]); },
  },
}));
const { Login } = await import('../pages/Login');

function show() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><Login /></QueryClientProvider>);
}

beforeEach(() => { Object.assign(server, { calls: [], here: true }); });
afterEach(cleanup);

describe('two-step login on the login screen', () => {
  it('greets, lists the accounts to pick from, then says which one it logs in to', async () => {
    show();
    expect(await screen.findByRole('heading', { name: 'Welcome back' })).toBeTruthy();
    expect(screen.getByText('Choose your account to continue.')).toBeTruthy();
    fireEvent.click(await screen.findByRole('button', { name: 'Asha' }));
    expect(screen.getByRole('heading', { name: 'Log in to Asha' })).toBeTruthy();
  });

  it('asks for the code after a right password, then logs in with both', async () => {
    show();
    fireEvent.click(await screen.findByRole('button', { name: 'Asha' }));
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'asha-pw' } });
    fireEvent.click(screen.getByRole('button', { name: 'Log in' }));
    const box = await screen.findByLabelText('Code from your authenticator app');
    expect(screen.queryByText(CODE_NEEDED)).toBeNull(); // a question, not an error
    fireEvent.change(box, { target: { value: '000000' } });
    fireEvent.click(screen.getByRole('button', { name: 'Log in' }));
    expect(await screen.findByText('Wrong code.')).toBeTruthy();
    fireEvent.change(box, { target: { value: '123456' } });
    fireEvent.click(screen.getByRole('button', { name: 'Log in' }));
    await waitFor(() => expect(server.calls.at(-1)).toEqual(['open', 'Asha-HDFC']));
    expect(server.calls.filter((c) => c[0] === 'login').map((c) => c[3])).toEqual([undefined, '000000', '123456']);
  });

  it('resets a forgotten password with a code, on this computer only', async () => {
    show();
    fireEvent.click(await screen.findByRole('button', { name: 'Asha' }));
    fireEvent.click(await screen.findByRole('button', { name: 'Forgot password?' }));
    fireEvent.change(screen.getByLabelText('Code from your authenticator app'), { target: { value: 'ABCD-1234' } });
    fireEvent.change(screen.getByLabelText('New password (8 characters or more)'), { target: { value: 'brand-new-pw' } });
    fireEvent.click(screen.getByRole('button', { name: 'Set new password' }));
    expect(await screen.findByText('Password changed. Log in with the new one.')).toBeTruthy();
    expect(server.calls).toEqual([['reset', { account: 'Asha' }, 'ABCD-1234', 'brand-new-pw']]);
  });

  it('offers no reset to another device', async () => {
    server.here = false;
    show();
    fireEvent.click(await screen.findByRole('button', { name: 'Asha' }));
    await screen.findByLabelText('Password');
    await new Promise((done) => setTimeout(done, 50)); // the capabilities have come by now
    expect(screen.queryByRole('button', { name: 'Forgot password?' })).toBeNull();
  });
});
