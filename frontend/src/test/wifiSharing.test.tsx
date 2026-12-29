// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { WifiSharing } from '../lib/types';

// Stands in for the server: the Wi-Fi setting, and whether the app answers.
const server = vi.hoisted(() => ({
  status: null as WifiSharing | null, saved: [] as boolean[], restarts: 0, up: [] as boolean[],
}));
vi.mock('../lib/api', () => ({
  api: {
    wifiSharing: async () => server.status,
    setWifiSharing: async (on: boolean) => { server.saved.push(on); return { ...server.status!, saved: on }; },
    restartApp: async () => { server.restarts += 1; return { restarting: true }; },
  },
}));
const { WifiSharingCard } = await import('../components/WifiSharingCard');
const { RestartScreen } = await import('../components/RestartScreen');
const closing = await import('../lib/closing');

function show(node: React.ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}>{node}</QueryClientProvider>);
}

const off: WifiSharing = {
  on: false, saved: false, address: null, can_restart: true,
  who: [{ name: 'Asha', kind: 'account', can: true }, { name: 'NoPass', kind: 'account', can: false }],
};

beforeEach(() => { server.saved = []; server.restarts = 0; closing.stopClosing(); });
afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.useRealTimers(); });

describe('Wi-Fi sharing', () => {
  it('saves the choice and offers a restart, which takes over the whole app', async () => {
    server.status = off;
    show(<WifiSharingCard />);
    fireEvent.click(await screen.findByRole('switch', { name: 'Share on Wi-Fi' }));
    expect(await screen.findByText(/takes effect when the app starts again/)).toBeTruthy();
    expect(server.saved).toEqual([true]);
    function Probe() { return <p>{closing.useClosing() ?? 'open'}</p>; }
    render(<Probe />);
    fireEvent.click(screen.getByRole('button', { name: /Restart now/ }));
    expect(await screen.findByText('restart')).toBeTruthy();
  });

  it('a copy run from the code says to start it again by hand', async () => {
    server.status = { ...off, saved: true, can_restart: false };
    show(<WifiSharingCard />);
    expect(await screen.findByText(/stop it and start it again/)).toBeTruthy();
    expect(screen.queryByRole('button', { name: /Restart now/ })).toBeNull();
  });

  it('shows who can log in, and the address while it is on', async () => {
    server.status = { ...off, on: true, saved: true, address: 'http://192.168.0.50:8100' };
    show(<WifiSharingCard />);
    expect(await screen.findByText('http://192.168.0.50:8100')).toBeTruthy();
    expect(screen.getByText(/Can, with its password/)).toBeTruthy();
    expect(screen.getByText(/Can't: no password set/)).toBeTruthy();
  });

  it('the restart screen waits for the app to go and come back, then opens it again', async () => {
    const answers = [true, false, false, true];  // still up, gone, starting, back
    vi.stubGlobal('fetch', async () => {
      if (!(answers.shift() ?? true)) throw new TypeError('Failed to fetch');
      return new Response('{}', { status: 200 });
    });
    const reload = vi.fn();
    vi.stubGlobal('location', { ...window.location, reload });
    show(<RestartScreen />);
    expect(await screen.findByText('Restarting Budget Tracker')).toBeTruthy();
    expect(await screen.findByText('Ready', {}, { timeout: 6000 })).toBeTruthy();
    expect(server.restarts).toBe(1);
    await new Promise((r) => setTimeout(r, 800));
    expect(reload).toHaveBeenCalled();
  }, 10000);
});
