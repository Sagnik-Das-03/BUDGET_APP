// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, describe, expect, it, vi } from 'vitest';
import type { AccountTenant, PhoneInbox, ProfileSync } from '../lib/types';

const server = vi.hoisted(() => ({
  sync: [] as unknown[], trash: [] as unknown[], renamed: [] as unknown[], trashed: [] as string[], restored: [] as string[],
  activated: [] as string[], refuse: '',
}));
vi.mock('../lib/api', () => ({ api: {
  accountSync: async () => server.sync,
  trashedProfiles: async () => server.trash,
  renameUser: async (from: string, to: string) => {
    if (server.refuse) throw new Error(server.refuse);
    server.renamed.push([from, to]);
    return {};
  },
  trashProfile: async (p: string) => { server.trashed.push(p); return [{ name: p, trashed_at: '2026-12-31T10:00:00' }]; },
  restoreProfile: async (p: string) => { server.restored.push(p); return []; },
  activateUser: async (p: string) => { server.activated.push(p); return {}; },
  getCurrency: async () => ({ code: 'INR', symbol: '₹', grouping: 'en-IN', options: [] }),
} }));
vi.mock('../components/ProfileColorPicker', () => ({ ProfileColorPicker: () => null }));
vi.mock('../components/TagsEditor', () => ({ TagsEditor: () => null }));
const { ProfilesHealth } = await import('../components/ProfilesHealth');

const sync = (name: string, over: Partial<ProfileSync> = {}): ProfileSync => ({
  name, state: 'idle', waiting: 0, spreadsheet_id: 'sheet-1', synced_at: null, error: '',
  keys: { writer: 'account', reader: 'account' }, google: 'key', ...over,
});
const PHONE = { phone: 'Pixel', on_phone: true, not_on_phone: [] } as unknown as PhoneInbox;

function show(tenants: AccountTenant[], phone: PhoneInbox | null = PHONE) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <ProfilesHealth account="home" tenants={tenants} colorOf={() => '#000'} tagsOf={() => []} phone={phone ?? undefined}
          keyEmails={{ writer: null, reader: null }} />
      </MemoryRouter>
    </QueryClientProvider>);
}
const row = (profile: string) => screen.getByRole('cell', { name: new RegExp(`^${profile}`) }).closest('tr') as HTMLElement;
const cell = (profile: string, label: string) =>
  within(row(profile)).getByText(`${label}:`).parentElement!.textContent!.replace(`${label}: `, '');

afterEach(() => {
  cleanup();
  Object.assign(server, { sync: [], trash: [], renamed: [], trashed: [], restored: [], activated: [], refuse: '' });
});

describe('profiles on one screen', () => {
  it("shows each profile's Sheet, keys and phone, and what's missing", async () => {
    server.sync = [
      sync('home'),
      sync('trip', { spreadsheet_id: null, keys: { writer: 'own', reader: null } }),
      sync('work', { spreadsheet_id: null, keys: { writer: null, reader: null } }),
      sync('shared', { spreadsheet_id: null, google: 'signin', keys: { writer: null, reader: null } }),
      sync('new', { keys: { writer: 'account', reader: 'account' }, google: 'signin' }),
    ];
    show(['home', 'trip', 'work', 'shared', 'new'].map((u) => ({ username: u, is_active: u === 'home' })),
      { ...PHONE, not_on_phone: ['new'] });
    expect(await screen.findByText("✓ account's")).toBeTruthy();
    expect(cell('home', 'Sheet')).toBe('✓ Linked');
    expect(cell('home', 'Phone')).toBe('✓ On the phone');
    expect(cell('trip', 'Sheet')).toBe('✗ No SheetAdd');
    expect(cell('trip', 'Keys')).toBe('Writer own, reader none');
    expect(cell('trip', 'Phone')).toBe('No reader key');
    expect(cell('work', 'Sheet')).toBe('No writer keyKeys');
    expect(cell('work', 'Keys')).toBe('None');
    expect(cell('shared', 'Sheet')).toBe('Not signed inSign in');
    expect(cell('shared', 'Keys')).toBe('Sign in with Google');
    expect(cell('shared', 'Phone')).toBe('Sign in on the phone');
    expect(cell('new', 'Keys')).toBe('✓ Signed in with Google, phone key');
    expect(cell('new', 'Phone')).toBe('Not yet: connect the phone');
  });

  it('without a linked phone, or not on it, says so', async () => {
    server.sync = [sync('home')];
    show([{ username: 'home', is_active: true }], null); // no phone linked
    await screen.findByText('✓ Linked');
    expect(cell('home', 'Phone')).toBe('—');
    cleanup();
    show([{ username: 'home', is_active: true }], { ...PHONE, on_phone: false });
    await screen.findByText('✓ Linked');
    expect(cell('home', 'Phone')).toBe('Account not on it');
  });

  it("Add on another profile's Sheet opens that profile first", async () => {
    server.sync = [sync('home'), sync('trip', { spreadsheet_id: null })];
    const href = vi.spyOn(window, 'location', 'get').mockReturnValue({ href: '' } as Location);
    show([{ username: 'home', is_active: true }, { username: 'trip', is_active: false }]);
    fireEvent.click(await within(await screen.findByRole('region', { name: 'Profiles' })).findByRole('button', { name: 'Add' }));
    await vi.waitFor(() => expect(server.activated).toEqual(['trip']));
    href.mockRestore();
  });

  it('renames with Enter, and an unchanged name sends nothing', async () => {
    server.sync = [sync('home'), sync('trip')];
    show([{ username: 'home', is_active: true }, { username: 'trip', is_active: false }]);
    fireEvent.click(await screen.findByRole('button', { name: 'More for trip' }));
    fireEvent.click(await screen.findByRole('button', { name: 'Rename' }));
    const box = screen.getByLabelText('New name for trip');
    fireEvent.keyDown(box, { key: 'Enter' });
    expect(server.renamed).toEqual([]);
    expect(screen.queryByLabelText('New name for trip')).toBeNull();

    fireEvent.click(screen.getByRole('button', { name: 'More for trip' }));
    fireEvent.click(await screen.findByRole('button', { name: 'Rename' }));
    fireEvent.change(screen.getByLabelText('New name for trip'), { target: { value: ' holiday ' } });
    fireEvent.keyDown(screen.getByLabelText('New name for trip'), { key: 'Enter' });
    await vi.waitFor(() => expect(server.renamed).toEqual([['trip', 'holiday']]));
  });

  it('shows a refused rename', async () => {
    server.sync = [sync('trip')];
    server.refuse = "Profile 'home' already exists";
    show([{ username: 'trip', is_active: false }]);
    fireEvent.click(await screen.findByRole('button', { name: 'More for trip' }));
    fireEvent.click(await screen.findByRole('button', { name: 'Rename' }));
    fireEvent.change(screen.getByLabelText('New name for trip'), { target: { value: 'home' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save new name' }));
    expect(await screen.findByText("Profile 'home' already exists")).toBeTruthy();
  });

  it('the open profile cannot go to the trash; another one asks first, then can be restored', async () => {
    server.sync = [sync('home'), sync('trip')];
    show([{ username: 'home', is_active: true }, { username: 'trip', is_active: false }]);
    fireEvent.click(await screen.findByRole('button', { name: 'More for home' }));
    expect((await screen.findByRole('button', { name: 'Move to trash' }) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.keyDown(document.activeElement ?? document.body, { key: 'Escape' });

    fireEvent.click(screen.getByRole('button', { name: 'More for trip' }));
    const items = await screen.findAllByRole('button', { name: 'Move to trash' });
    fireEvent.click(items.find((b) => !(b as HTMLButtonElement).disabled)!);
    const ask = await screen.findByRole('alertdialog');
    expect(within(ask).getByText('Move trip to the trash?')).toBeTruthy();
    fireEvent.click(within(ask).getByRole('button', { name: 'Move to trash' }));
    await vi.waitFor(() => expect(server.trashed).toEqual(['trip']));
    fireEvent.click(await screen.findByRole('button', { name: 'Restore' }));
    await vi.waitFor(() => expect(server.restored).toEqual(['trip']));
  });
});
