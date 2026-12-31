// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import type { BackupStatus } from '../lib/types';

const server = vi.hoisted(() => ({ calls: [] as unknown[][], checkFails: false }));
vi.mock('../lib/api', () => ({ api: {
  backupNewKey: async (replace: boolean) => { server.calls.push(['new', replace]); return { private_key: 'AGE-SECRET-KEY-1SHOWNONCE', public_key: 'age1public' }; },
  backupCheckKey: async (key: string) => {
    server.calls.push(['check', key]);
    if (server.checkFails) throw new Error("That isn't the key backups are locked with.");
    return { opened: '2026-12-30' };
  },
  backupRemoveUnlocked: async () => { server.calls.push(['remove']); return {}; },
  backupExport: async () => ({ blob: new Blob(['x']), name: 'b.age' }),
} }));
const { BackupKey } = await import('../components/BackupKey');

const BASE: BackupStatus = {
  folder: 'E:/Backups', drive_found: true, last_at: null, last_error: '', days_since: null, kept: ['2026-12-29'], keep: 30,
  log: [], public_key: null, key_checked: false, key_made_at: null, unlocked_days: 0,
};

function show(s: Partial<BackupStatus> = {}) {
  const onStatus = vi.fn();
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  render(<QueryClientProvider client={client}><BackupKey s={{ ...BASE, ...s }} onStatus={onStatus} /></QueryClientProvider>);
  return onStatus;
}

afterEach(() => { cleanup(); server.calls = []; server.checkFails = false; });

describe('backup key', () => {
  it('says unlocked backups can be read, and shows a new key once without passing it on', async () => {
    const onStatus = show();
    expect(screen.getByText(/anyone with the drive can read every profile/)).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: /Lock backups with a key/ }));
    expect(await screen.findByText('AGE-SECRET-KEY-1SHOWNONCE')).toBeTruthy();
    expect(screen.getByText(/shown this once/)).toBeTruthy();
    expect(server.calls).toEqual([['new', false]]);
    // The parent gets the status, never the private key.
    expect(onStatus).toHaveBeenCalledWith({ public_key: 'age1public' });
  });

  it('pasting the key back checks it, then forgets the key on screen', async () => {
    show();
    fireEvent.click(screen.getByRole('button', { name: /Lock backups with a key/ }));
    const box = await screen.findByLabelText('Paste the backup key to check it');
    expect(box.getAttribute('type')).toBe('password');
    fireEvent.change(box, { target: { value: '  AGE-SECRET-KEY-1SHOWNONCE ' } });
    fireEvent.keyDown(box, { key: 'Enter' });
    expect(await screen.findByRole('status')).toHaveProperty('textContent', 'The key opened the backup of 2026-12-30.');
    expect(server.calls.at(-1)).toEqual(['check', 'AGE-SECRET-KEY-1SHOWNONCE']);
    expect(screen.queryByText('AGE-SECRET-KEY-1SHOWNONCE')).toBeNull();
  });

  it('a wrong key says so and keeps backups waiting', async () => {
    server.checkFails = true;
    show({ public_key: 'age1public', key_checked: false });
    expect(screen.getByText(/Backups are paused/)).toBeTruthy();
    fireEvent.change(screen.getByLabelText('Paste the backup key to check it'), { target: { value: 'AGE-SECRET-KEY-1WRONG' } });
    fireEvent.click(screen.getByRole('button', { name: 'Check' }));
    expect(await screen.findByText("That isn't the key backups are locked with.")).toBeTruthy();
    expect(screen.queryByRole('status')).toBeNull();
  });

  it('replacing the key asks first, and Cancel makes none', async () => {
    show({ public_key: 'age1qwertyuiopasdfghjkl', key_checked: true });
    expect(screen.getByText(/Locked with your key/)).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'Replace the key' }));
    expect(await screen.findByText(/still need the old key/)).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'Cancel' }));
    await new Promise((r) => setTimeout(r, 20));
    expect(server.calls).toEqual([]);
    fireEvent.click(screen.getByRole('button', { name: 'Replace the key' }));
    fireEvent.click(await screen.findByRole('button', { name: 'Confirm' }));
    await vi.waitFor(() => expect(server.calls).toEqual([['new', true]]));
  });

  it('offers to delete the days saved before the key, after asking', async () => {
    show({ public_key: 'age1qwertyuiopasdfghjkl', key_checked: true, unlocked_days: 3 });
    expect(screen.getByText(/3 older days are on the drive unlocked/)).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'Remove them' }));
    fireEvent.click(await screen.findByRole('button', { name: 'Confirm' }));
    await vi.waitFor(() => expect(server.calls).toEqual([['remove']]));
  });
});
