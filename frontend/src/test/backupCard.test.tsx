// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, describe, expect, it, vi } from 'vitest';
import type { BackupStatus } from '../lib/types';

const server = vi.hoisted(() => ({ status: null as unknown, folders: [] as (string | null)[], now: 0, refuse: '' }));
vi.mock('../lib/api', () => ({ api: {
  backupStatus: async () => server.status,
  backupFolder: async (folder: string | null) => {
    if (server.refuse) throw new Error(server.refuse);
    server.folders.push(folder);
    return { folder, last_at: folder ? '2026-12-31T10:00:00' : null, last_error: '' };
  },
  backupNow: async () => { server.now += 1; return { last_at: '2026-12-31T11:00:00' }; },
} }));
vi.mock('../components/BackupKey', () => ({ BackupKey: () => null })); // its own test: backupKey.test.tsx
const { BackupCard, BackupNudge } = await import('../components/BackupCard');

const status = (over: Partial<BackupStatus> = {}): BackupStatus => ({
  folder: 'E:\\', drive_found: true, last_at: '2026-12-30T09:00:00', last_error: '', days_since: 1,
  kept: ['2026-12-30'], keep: 14, drives: ['E:\\', 'F:\\'], log: [], public_key: 'age1x', key_checked: true,
  key_made_at: null, unlocked_days: 0, ...over,
});

function show(node: React.ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><MemoryRouter>{node}</MemoryRouter></QueryClientProvider>);
}
const folderBox = () => screen.getByLabelText(/Back up to|Change the folder/) as HTMLInputElement;

afterEach(() => { cleanup(); server.folders = []; server.now = 0; server.refuse = ''; });

describe('daily backup card', () => {
  it('without a drive says the data is only here, and saves the folder picked', async () => {
    server.status = status({ folder: null, last_at: null, days_since: null, kept: [], drives: ['F:\\'] });
    show(<BackupCard />);
    expect(await screen.findByText(/No backup drive is set/)).toBeTruthy();
    expect(screen.queryByRole('button', { name: 'Stop backups' })).toBeNull();
    const save = screen.getByRole('button', { name: 'Save and back up' }) as HTMLButtonElement;
    expect(save.disabled).toBe(true);
    fireEvent.click(screen.getByRole('button', { name: 'Use F:\\' }));
    expect(folderBox().value).toBe('F:\\');
    fireEvent.click(save);
    await vi.waitFor(() => expect(server.folders).toEqual(['F:\\']));
    expect(await screen.findByRole('button', { name: 'Stop backups' })).toBeTruthy(); // now it has a drive
    expect(folderBox().value).toBe('');
  });

  it('with a drive shows the last backup and the days kept, backs up now, and can stop', async () => {
    server.status = status({ kept: ['2026-12-30', '2026-12-29'] });
    show(<BackupCard />);
    expect(await screen.findByText(/2 days on the drive/)).toBeTruthy();
    expect(screen.queryByRole('button', { name: 'Use E:\\' })).toBeNull(); // the one already set
    fireEvent.click(screen.getByRole('button', { name: 'Back up now' }));
    await vi.waitFor(() => expect(server.now).toBe(1));
    fireEvent.click(screen.getByRole('button', { name: 'Stop backups' }));
    await vi.waitFor(() => expect(server.folders).toEqual([null]));
  });

  it('shows the last error, and a refused folder', async () => {
    server.status = status({ last_error: 'The drive E:\\ is not connected', drive_found: false });
    show(<BackupCard />);
    expect(await screen.findByText('The drive E:\\ is not connected')).toBeTruthy();
    server.refuse = "Can't write to Z:\\";
    fireEvent.change(folderBox(), { target: { value: ' Z:\\ ' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save and back up' }));
    expect(await screen.findByText("Can't write to Z:\\")).toBeTruthy();
  });

  it('lists the log: done, skipped and failed', async () => {
    server.status = status({ log: [
      { at: '2026-12-31T09:00:00', result: 'ok', message: '2026-12-31' },
      { at: '2026-12-30T09:00:00', result: 'skipped', message: 'drive not connected' },
      { at: '2026-12-29T09:00:00', result: 'failed', message: 'disk full' },
    ] });
    show(<BackupCard />);
    expect(await screen.findByText('Backup log (3)')).toBeTruthy();
    expect(['Done', 'Skipped', 'Failed'].map((t) => screen.getByText(t).textContent)).toEqual(['Done', 'Skipped', 'Failed']);
  });
});

describe('backup nudge in the sidebar', () => {
  const nudge = async (over: Partial<BackupStatus>) => {
    server.status = status(over);
    show(<BackupNudge />);
    await new Promise((r) => setTimeout(r, 20));
    const text = screen.queryByRole('link')?.textContent?.trim() ?? '';
    cleanup();
    return text;
  };

  it('shows only when backups need a look', async () => {
    expect(await nudge({ folder: null })).toBe('No backup drive set');
    expect(await nudge({ days_since: null, last_error: 'not found' })).toBe('Backup drive not found');
    expect(await nudge({ days_since: null, last_error: '' })).toBe(''); // set today, first one still to come
    expect(await nudge({ days_since: 3 })).toBe('No backup for 3 days');
    expect(await nudge({ days_since: 2 })).toBe('');
  });
});
