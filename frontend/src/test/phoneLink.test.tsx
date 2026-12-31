// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import type { LinkedPhone, PhoneInbox } from '../lib/types';
import { CODE_NEEDED } from '../lib/twoStep';

const PIXEL: LinkedPhone = { id: 'p1', name: 'Test phone', nearby: false, error: '', on_phone: true, not_on_phone: [] };
const EMPTY: PhoneInbox = { phone: '', phones: [], looking: false, nearby: false, error: '', linking: null, on_phone: false, not_on_phone: [], items: [], categories: {} };

const server = vi.hoisted(() => ({
  calls: [] as unknown[][],
  unlinked: null as unknown,
  look: [] as unknown[][],
  needCode: false,
  confirms: [] as unknown[],
}));
vi.mock('../lib/api', () => ({ api: {
  phoneSearch: async () => ({}), phoneStop: async () => ({}),
  phoneUnlink: async (id: string) => { server.calls.push(['unlink', id]); return server.unlinked; },
  phoneAddMyAccount: async (id: string) => { server.calls.push(['add', id]); return {}; },
  phoneRemoveMyAccount: async (id: string) => { server.calls.push(['remove', id]); return {}; },
  phoneLook: async () => server.look.shift() ?? [],
  phoneLinkStart: async (sent: { address: string; code?: string }) => {
    server.calls.push(['start', sent]);
    if (server.needCode && !sent.code) throw Object.assign(new Error(CODE_NEEDED), { status: 401 });
    return { ...EMPTY, linking: { name: 'Test phone', code: '123456' } };
  },
  phoneLinkConfirm: async () => server.confirms.shift(),
  phoneLinkCancel: async () => EMPTY,
  phoneLinkQr: async (code?: string) => {
    server.calls.push(['qr', code]);
    if (server.needCode && !code) throw Object.assign(new Error(CODE_NEEDED), { status: 401 });
    return { text: 'budget-link:abc', code: '987654', seconds: 120 };
  },
  phoneLinkQrConfirm: async (code: string) => { server.calls.push(['qrConfirm', code]); return EMPTY; },
} }));
const { PhoneLinkCard, PhoneConnection } = await import('../components/PhoneLink');

function show(data: PhoneInbox, which: 'card' | 'connection' = 'card') {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const node = which === 'card' ? <PhoneLinkCard data={data} /> : <PhoneConnection data={data} />;
  render(<QueryClientProvider client={client}>{node}</QueryClientProvider>);
  return client;
}

afterEach(() => { cleanup(); Object.assign(server, { calls: [], unlinked: null, look: [], needCode: false, confirms: [] }); });

describe('phone link', () => {
  it('says which new profiles are not on the phone yet', () => {
    show({ ...EMPTY, phone: 'Test phone', phones: [{ ...PIXEL, not_on_phone: ['Trip', 'Car'] }] });
    expect(screen.getByText(/2 new profiles aren't on it yet \(Trip, Car\)/)).toBeTruthy();
    expect(screen.getByText('Link another phone')).toBeTruthy();
  });

  it("unlinking asks first, and says when the phone wasn't reached", async () => {
    server.unlinked = { ...EMPTY, phone_told: false };
    show({ ...EMPTY, phone: 'Test phone', phones: [PIXEL] });
    fireEvent.click(screen.getByRole('button', { name: 'Unlink' }));
    expect(await screen.findByText('Unlink Test phone?')).toBeTruthy();
    fireEvent.click(screen.getAllByRole('button', { name: 'Unlink' }).at(-1)!);
    expect(await screen.findByText("Test phone wasn't reached.")).toBeTruthy();
    expect(server.calls).toEqual([['unlink', 'p1']]);
  });

  it('unlinking keeps the phone for the other accounts on it', async () => {
    server.unlinked = { ...EMPTY, phones: [{ ...PIXEL, on_phone: false }] };
    show({ ...EMPTY, phone: 'Test phone', phones: [PIXEL] });
    fireEvent.click(screen.getByRole('button', { name: 'Unlink' }));
    fireEvent.click((await screen.findAllByRole('button', { name: 'Unlink' })).at(-1)!);
    expect(await screen.findByText('Your account is off Test phone.')).toBeTruthy();
  });

  it('adds or takes off only this account', async () => {
    show({ ...EMPTY, phone: 'Test phone', phones: [{ ...PIXEL, on_phone: false }] });
    expect(screen.getByText(/Your account isn't on it/)).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'Add my account' }));
    await vi.waitFor(() => expect(server.calls).toEqual([['add', 'p1']]));
    cleanup();
    show({ ...EMPTY, phone: 'Test phone', phones: [PIXEL] });
    fireEvent.click(screen.getByRole('button', { name: 'Take my account off' }));
    fireEvent.click(await screen.findByRole('button', { name: 'Take it off' }));
    await vi.waitFor(() => expect(server.calls.at(-1)).toEqual(['remove', 'p1']));
  });

  it('a phone found on the Wi-Fi asks for the two-step code before it links', async () => {
    server.needCode = true;
    server.look = [[], [{ address: '192.168.1.30', name: 'Test phone' }]];
    show(EMPTY);
    fireEvent.click(screen.getByRole('button', { name: /Look for phone/ }));
    fireEvent.click(await screen.findByRole('button', { name: /Test phone/ }, { timeout: 3000 }));
    const code = await screen.findByLabelText('Code from your authenticator app');
    fireEvent.change(code, { target: { value: '246810' } });
    fireEvent.click(screen.getByRole('button', { name: 'Link' }));
    await vi.waitFor(() => expect(server.calls).toEqual([
      ['start', { address: '192.168.1.30' }],
      ['start', { address: '192.168.1.30', code: '246810' }],
    ]));
  });

  it('the numbers to compare: Same number asks until the phone said yes too', async () => {
    server.confirms = [{ ...EMPTY, linking: { name: 'Test phone', code: '123456' } }, EMPTY];
    show({ ...EMPTY, linking: { name: 'Test phone', code: '123456' } });
    expect(screen.getByText('Link Test phone?')).toBeTruthy();
    expect(screen.getByText('123 456')).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'Same number' }));
    expect(await screen.findByText(/Now tap "Same number" on the phone/)).toBeTruthy();
    await vi.waitFor(() => expect(server.confirms).toEqual([]), { timeout: 4000 });
  });

  it('the QR code waits for the two-step code, then shows the number to compare', async () => {
    server.needCode = true;
    show(EMPTY);
    fireEvent.click(screen.getByRole('button', { name: /Link with a QR code/ }));
    expect(await screen.findByText('Your two-step code first.')).toBeTruthy();
    fireEvent.change(screen.getByLabelText('Code from your authenticator app'), { target: { value: '135790' } });
    fireEvent.click(screen.getByRole('button', { name: 'Show' }));
    expect(await screen.findByRole('img', { name: 'QR code to link the phone' })).toBeTruthy();
    expect(screen.getByText('987 654')).toBeTruthy();
    expect(screen.getByText(/Only for 2:00 more/)).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'Linked' }));
    await vi.waitFor(() => expect(server.calls).toEqual([['qr', undefined], ['qr', '135790'], ['qrConfirm', '987654']]));
  });

  it("the queue page says what's wrong while looking", () => {
    show({ ...EMPTY, phone: 'Test phone', phones: [{ ...PIXEL, error: 'refused' }], looking: true }, 'connection');
    expect(screen.getByText(/The phone is there, but refused/)).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Stop' })).toBeTruthy();
  });
});
