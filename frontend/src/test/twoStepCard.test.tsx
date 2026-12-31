// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

const server = vi.hoisted(() => ({ on: false, calls: [] as unknown[][] }));
vi.mock('../lib/api', () => ({ api: {
  twoStepStatus: async () => ({ on: server.on, recovery_left: server.on ? 8 : 0 }),
  twoStepStart: async (_who: unknown, password: string) => {
    server.calls.push(['start', password]);
    if (password !== 'right-pw') throw new Error('Wrong password.');
    return { secret: 'JBSWY3DPEHPK3PXP', uri: 'otpauth://totp/Budget:demo?secret=JBSWY3DPEHPK3PXP' };
  },
  twoStepConfirm: async (_who: unknown, code: string) => {
    server.calls.push(['confirm', code]);
    if (code !== '123456') throw new Error("That code isn't right.");
    return { on: true, recovery_left: 10, recovery_codes: ['aaaa-1111', 'bbbb-2222'] };
  },
  twoStepOff: async (_who: unknown, password: string, code: string) => { server.calls.push(['off', password, code]); return { on: false, recovery_left: 0 }; },
  twoStepRecovery: async () => ({ on: true, recovery_left: 10, recovery_codes: ['cccc-3333'] }),
} }));
const { TwoStepCard } = await import('../components/TwoStep');

function show(hasPassword = true) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  render(<QueryClientProvider client={client}><TwoStepCard who={{ account: 'demo' }} hasPassword={hasPassword} /></QueryClientProvider>);
}

afterEach(() => { cleanup(); server.on = false; server.calls = []; });

describe('two-step login card', () => {
  it('needs a password before it can be turned on', async () => {
    show(false);
    expect(await screen.findByText('Set a password first.')).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Turn on' })).toHaveProperty('disabled', true);
  });

  it('password, QR code, a wrong code, the right one, then the recovery codes once', async () => {
    show();
    const turnOn = await screen.findByRole('button', { name: 'Turn on' });
    await vi.waitFor(() => expect(turnOn).toHaveProperty('disabled', false));  // once the status is in
    fireEvent.click(turnOn);
    fireEvent.change(screen.getByLabelText('Your password'), { target: { value: 'wrong' } });
    fireEvent.click(screen.getByRole('button', { name: 'Next' }));
    expect((await screen.findByRole('alert')).textContent).toBe('Wrong password.');

    fireEvent.change(screen.getByLabelText('Your password'), { target: { value: 'right-pw' } });
    fireEvent.click(screen.getByRole('button', { name: 'Next' }));
    expect(await screen.findByRole('img', { name: 'QR code for your authenticator app' })).toBeTruthy();
    expect(screen.getByText('JBSWY3DPEHPK3PXP')).toBeTruthy();
    expect(screen.queryByLabelText('Your password')).toBeNull();  // not kept on screen

    const code = screen.getByLabelText('Code from your authenticator app');
    fireEvent.change(code, { target: { value: '000000' } });
    fireEvent.keyDown(code, { key: 'Enter' });
    expect((await screen.findByRole('alert')).textContent).toBe("That code isn't right.");
    fireEvent.change(code, { target: { value: '123456' } });
    fireEvent.click(screen.getByRole('button', { name: 'Turn on' }));

    const list = await screen.findByRole('list', { name: 'Recovery codes' });
    expect(list.textContent).toBe('aaaa-1111bbbb-2222');
    expect(screen.getByText('On')).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'I saved them' }));
    expect(screen.queryByRole('list', { name: 'Recovery codes' })).toBeNull();
  });

  it('turning it off asks for the password and a code', async () => {
    server.on = true;
    show();
    expect(await screen.findByText(/8 recovery codes left/)).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'Turn off' }));
    const turnOff = screen.getByRole('button', { name: 'Turn off' });
    expect(turnOff).toHaveProperty('disabled', true);
    fireEvent.change(screen.getByLabelText('Your password'), { target: { value: 'right-pw' } });
    fireEvent.change(screen.getByLabelText('Code from your authenticator app'), { target: { value: '654321' } });
    fireEvent.click(turnOff);
    await vi.waitFor(() => expect(server.calls).toEqual([['off', 'right-pw', '654321']]));
    expect(await screen.findByRole('button', { name: 'Turn on' })).toBeTruthy();
  });
});
