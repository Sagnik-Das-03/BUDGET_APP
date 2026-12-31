// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, describe, expect, it, vi } from 'vitest';
import type { SyncStatus, SyncStep } from '../lib/types';

const server = vi.hoisted(() => ({ status: null as unknown, calls: [] as unknown[][] }));
vi.mock('../lib/api', () => ({ api: {
  syncStatus: async () => server.status,
  syncNow: async () => { server.calls.push(['now']); return { queued: true }; },
  syncOff: async (off: boolean) => { server.calls.push(['off', off]); return {}; },
} }));
const { SyncStatusWidget } = await import('../components/SyncStatus');

const IDLE: SyncStatus = {
  state: 'idle', off: false, started_at: null, transactions_synced_at: null, last_synced_at: null, steps: [],
  google_wait_seconds: 0, waiting: 0, conflicts: 0, last_summary: null, last_error: null,
};
const step = (key: SyncStep['key'], state: SyncStep['state'], more: Partial<SyncStep> = {}): SyncStep => ({ key, state, ...more });

function show(status: Partial<SyncStatus>) {
  server.status = { ...IDLE, ...status };
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  render(<QueryClientProvider client={client}><MemoryRouter><SyncStatusWidget /></MemoryRouter></QueryClientProvider>);
}
const line = () => screen.findByTitle('Show sync details').then((b) => b.textContent);

afterEach(() => { cleanup(); server.calls = []; });

describe('the sync line in the sidebar', () => {
  it.each<[string, Partial<SyncStatus>, string]>([
    ['not set up', { state: 'not_configured' }, 'Sync not configured'],
    ['off, with changes kept', { state: 'off', off: true, waiting: 2 }, 'Sync off · 2 changes waiting'],
    ['sending', { state: 'syncing', steps: [step('pull', 'done'), step('push', 'running')] }, 'Syncing transactions…'],
    ['sent, redrawing reports', { state: 'syncing', steps: [step('push', 'done'), step('reports', 'running', { done: 3, total: 9 })] },
      'Synced · updating reports 3/9'],
    ['sent, more came in', { state: 'syncing', waiting: 1, steps: [step('push', 'done')] }, '1 change waiting · sending next'],
    ['sent, but reports failed', { state: 'error', steps: [step('push', 'done'), step('reports', 'failed')] }, 'Synced · report tabs will retry'],
    ['nothing sent and failed', { state: 'error', steps: [step('push', 'failed')] }, 'Sync failed'],
    ['held back by Google', { state: 'rate_limited', steps: [] }, 'Rate limited — retrying soon'],
    ['never synced', {}, 'Waiting for first sync'],
  ])('%s', async (_, status, label) => {
    show(status);
    expect(await line()).toBe(label);
  });

  it('the details list each step, the error, and conflicts to decide', async () => {
    show({
      state: 'error', last_error: 'The Sheet was deleted.', conflicts: 2, waiting: 3,
      steps: [step('pull', 'done', { created: 4, updated: 1 }), step('push', 'failed'), step('reports', 'skipped')],
    });
    fireEvent.click(await screen.findByTitle('Show sync details'));
    expect(screen.getByText('Read your Google Sheet').nextSibling?.textContent).toBe('4 new, 1 changed');
    expect(screen.getByText('Send your changes').nextSibling?.textContent).toBe('Failed');
    expect(screen.getByText('Update report tabs').nextSibling?.textContent).toBe('Nothing changed');
    expect(screen.getByText('The Sheet was deleted.')).toBeTruthy();
    expect(screen.getByText('3 changes not sent yet. They go with the next sync.')).toBeTruthy();
    expect(screen.getByRole('link', { name: '2 conflicts need your decision' }).getAttribute('href')).toBe('/conflicts');
  });

  it('Sync now says Queued when another profile goes first; Sync off switches it off', async () => {
    show({ transactions_synced_at: new Date().toISOString() });
    fireEvent.click(await screen.findByRole('button', { name: /Sync now/ }));
    expect(await screen.findByText('Queued')).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: /Sync off/ }));
    await vi.waitFor(() => expect(server.calls).toEqual([['now'], ['off', true]]));
  });

  it('off: no Sync now, and Turn on asks to switch it back', async () => {
    show({ state: 'off', off: true });
    fireEvent.click(await screen.findByRole('button', { name: /Turn on/ }));
    expect(screen.queryByRole('button', { name: /Sync now/ })).toBeNull();
    await vi.waitFor(() => expect(server.calls).toEqual([['off', false]]));
  });
});
