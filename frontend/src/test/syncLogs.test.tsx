// @vitest-environment jsdom
// Sync logs: each time says its zone (yours or UTC, your choice, kept), the
// list can be searched, and each column sorts it.
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { findLogs, localZoneName, logTime } from '../lib/syncLogs';
import type { SyncLogEntry } from '../lib/types/sync';

globalThis.ResizeObserver ??= class { observe() {} unobserve() {} disconnect() {} } as never;

const LOGS: SyncLogEntry[] = [
  { timestamp: '2027-01-02T08:30:00+00:00', level: 'info', message: 'Synced 3 changes for demo' },
  { timestamp: '2027-01-02T09:00:00+00:00', level: 'error', message: 'Failed, will retry: database is locked' },
  { timestamp: '2027-01-01T20:15:00+00:00', level: 'warn', message: 'Sheet was busy, skipped this turn' },
];

vi.mock('../lib/api', () => ({ api: { syncLogs: async () => LOGS } }));
const { LogsDrawer } = await import('../components/LogsDrawer');

afterEach(() => { cleanup(); localStorage.clear(); });

function open() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><LogsDrawer trigger={<button type="button">Logs</button>} /></QueryClientProvider>);
  fireEvent.click(screen.getByRole('button', { name: 'Logs' }));
}
const times = () => screen.getAllByRole('row').slice(1).map((r) => within(r).getAllByRole('cell')[0].textContent);
const messages = () => screen.getAllByRole('row').slice(1).map((r) => within(r).getAllByRole('cell')[2].textContent);

describe('the times', () => {
  it('name their zone, in UTC when asked', () => {
    expect(logTime(LOGS[0].timestamp, 'utc', 'en-GB')).toMatch(/2 Jan 2027.*08:30:00.*UTC/);
    const zone = new Intl.DateTimeFormat('en-GB', { timeZoneName: 'short' }).formatToParts(new Date())
      .find((p) => p.type === 'timeZoneName')?.value ?? '';
    expect(logTime(LOGS[0].timestamp, 'local', 'en-GB').endsWith(zone)).toBe(true);
    // The button for your own zone never reads like the UTC one.
    expect(localZoneName('en-GB')).toBe(zone === 'UTC' ? 'Local' : zone);
  });
});

describe('finding a log', () => {
  it('keeps rows with every word, level included, newest first', () => {
    expect(findLogs(LOGS, 'ERROR locked', { key: 'time', dir: 'desc' }).map((r) => r.level)).toEqual(['error']);
    expect(findLogs(LOGS, '', { key: 'time', dir: 'desc' }).map((r) => r.level)).toEqual(['error', 'info', 'warn']);
  });

  it('sorts by level (errors first) and by message', () => {
    expect(findLogs(LOGS, '', { key: 'level', dir: 'desc' }).map((r) => r.level)).toEqual(['error', 'warn', 'info']);
    expect(findLogs(LOGS, '', { key: 'message', dir: 'asc' }).map((r) => r.message[0])).toEqual(['F', 'S', 'S']);
  });
});

describe('the drawer', () => {
  it('searches, sorts on a click, and keeps the zone you chose', async () => {
    open();
    await screen.findByText('Synced 3 changes for demo');
    expect(messages()[0]).toContain('database is locked');  // newest first

    fireEvent.click(screen.getByRole('button', { name: 'Time' }));
    expect(messages()[0]).toContain('Sheet was busy');  // oldest first
    expect(screen.getByRole('columnheader', { name: 'Time' }).getAttribute('aria-sort')).toBe('ascending');

    fireEvent.change(screen.getByRole('textbox', { name: 'Search the logs' }), { target: { value: 'synced' } });
    expect(messages()).toEqual(['Synced 3 changes for demo']);
    fireEvent.change(screen.getByRole('textbox', { name: 'Search the logs' }), { target: { value: 'nothing like it' } });
    expect(screen.getByText('No log matches that search.')).toBeTruthy();

    fireEvent.click(screen.getByRole('radio', { name: 'UTC' }));
    fireEvent.change(screen.getByRole('textbox', { name: 'Search the logs' }), { target: { value: '' } });
    expect(times().every((t) => t?.endsWith('UTC'))).toBe(true);

    cleanup();
    open();  // opened again: still UTC, still oldest first
    await screen.findByText('Synced 3 changes for demo');
    expect(times().every((t) => t?.endsWith('UTC'))).toBe(true);
    expect(messages()[0]).toContain('Sheet was busy');
  });
});
