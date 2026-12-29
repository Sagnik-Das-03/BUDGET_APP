// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { CloseResult } from '../lib/types';

// Stands in for the server: what each close answers, and whether it still answers.
const server = vi.hoisted(() => ({ answers: [] as CloseResult[], asked: [] as boolean[], up: true }));
vi.mock('../lib/api', () => ({
  ApiError: class extends Error { status = 0; },
  api: {
    accountSync: async () => [],
    syncAndClose: async (force: boolean) => { server.asked.push(force); return server.answers.shift()!; },
  },
}));
const { ClosingScreen } = await import('../components/ClosingScreen');
const closing = await import('../lib/closing');

function show(installed = true) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  client.setQueryData(['capabilities'], { installed });
  render(<QueryClientProvider client={client}><ClosingScreen /></QueryClientProvider>);
}

beforeEach(() => {
  server.asked = [];
  server.up = true;
  vi.stubGlobal('fetch', async () => {
    if (!server.up) throw new TypeError('Failed to fetch');
    return new Response('{}', { status: 200 });
  });
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe('Sync and close', () => {
  it('says it closed, once the app stops answering, and how to open it again', async () => {
    server.answers = [{ closing: true, profiles: [{ name: 'Home', error: '', conflicts: 0 }, { name: 'Trip', error: '', conflicts: 2 }] }];
    show();
    await screen.findByText('Waiting for the app to stop.');
    server.up = false;
    expect(await screen.findByText('Budget Tracker is closed', {}, { timeout: 3000 })).toBeTruthy();
    expect(screen.getByText(/Every profile is in step with its Sheet/)).toBeTruthy();
    expect(screen.getByText(/2 conflicts kept/)).toBeTruthy();  // closed anyway, kept for later
    expect(screen.getByText(/Start menu or the desktop shortcut/)).toBeTruthy();
    expect(server.asked).toEqual([false]);
  });

  it('stops for a profile that failed: keep it open, or close anyway', async () => {
    server.answers = [
      { closing: false, profiles: [{ name: 'Home', error: 'Google said no', conflicts: 0 }, { name: 'Trip', error: '', conflicts: 0 }] },
      { closing: true, profiles: [] },
    ];
    show();
    expect(await screen.findByText("Some changes didn't reach their Sheet")).toBeTruthy();
    expect(screen.getByText('Google said no')).toBeTruthy();
    fireEvent.click(screen.getByText('Close anyway'));
    await screen.findByText('Waiting for the app to stop.');
    expect(server.asked).toEqual([false, true]);
  });

  it('keeping it open brings the app back', async () => {
    server.answers = [{ closing: false, profiles: [{ name: 'Home', error: 'Google said no', conflicts: 0 }] }];
    closing.startClosing();
    function Probe() { return <p>{closing.useClosing() ? 'closing' : 'open'}</p>; }
    show();
    render(<Probe />);
    expect(screen.getByText('closing')).toBeTruthy();
    fireEvent.click(await screen.findByText('Keep it open'));
    expect(await screen.findByText('open')).toBeTruthy();
  });
});
