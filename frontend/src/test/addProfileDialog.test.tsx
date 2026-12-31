// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

const server = vi.hoisted(() => ({ created: [] as unknown[], refuse: '' }));
vi.mock('../lib/api', () => ({ api: {
  getCurrency: async () => ({ code: 'INR', symbol: '₹', grouping: 'en-IN',
    options: [{ code: 'EUR', name: 'Euro', symbol: '€' }, { code: 'CHF', name: 'Swiss franc', symbol: 'CHF' }] }),
  createTenant: async (...args: unknown[]) => {
    if (server.refuse) throw new Error(server.refuse);
    server.created.push(args);
    return {};
  },
} }));
const { AddProfileDialog } = await import('../components/AddProfileDialog');

let openChanges: boolean[] = [];
function show(keyEmails: { writer: string | null; reader: string | null } = { writer: 'writer@keys.example', reader: null }) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <AddProfileDialog account="home" open keyEmails={keyEmails} onOpenChange={(o) => openChanges.push(o)} />
    </QueryClientProvider>);
}
const name = () => screen.getByLabelText('Name');
const addButton = () => screen.getByRole('button', { name: 'Add profile' }) as HTMLButtonElement;

afterEach(() => { cleanup(); server.created = []; server.refuse = ''; openChanges = []; });

describe('add a profile', () => {
  it('only takes a name of letters, digits, - and _', () => {
    show();
    expect(addButton().disabled).toBe(true);
    fireEvent.change(name(), { target: { value: 'my savings' } });
    expect(screen.getByText('Letters, digits, - and _ only, up to 32.')).toBeTruthy();
    expect(addButton().disabled).toBe(true);
    fireEvent.change(name(), { target: { value: 'x'.repeat(33) } });
    expect(addButton().disabled).toBe(true);
    fireEvent.change(name(), { target: { value: ' home-savings_2 ' } });
    expect(addButton().disabled).toBe(false);
  });

  it('sends the trimmed name, the currency, the colour and the bare Sheet ID, then closes', async () => {
    show();
    fireEvent.change(name(), { target: { value: ' trip ' } });
    await screen.findByRole('option', { name: 'Euro (€, EUR)' });
    expect(screen.getByRole('option', { name: 'Swiss franc (CHF)' })).toBeTruthy(); // the code once when it's the symbol
    fireEvent.change(screen.getByLabelText('Currency'), { target: { value: 'EUR' } });
    const colour = screen.getAllByRole('button', { name: /^Colour / })[1];
    fireEvent.click(colour);
    expect(screen.getByText('Click again for automatic.')).toBeTruthy();
    fireEvent.change(screen.getByLabelText(/Google Sheet/), {
      target: { value: ' https://docs.google.com/spreadsheets/d/1AbC_d-9/edit#gid=0 ' } });
    fireEvent.click(screen.getByRole('checkbox'));
    fireEvent.click(addButton());
    await vi.waitFor(() => expect(server.created).toEqual([['home', 'trip',
      { currency: 'EUR', color: colour.getAttribute('aria-label')!.replace('Colour ', ''), spreadsheetId: '1AbC_d-9', seedDemoData: true }]]));
    expect(openChanges).toEqual([false]);
  });

  it('a second click on the colour goes back to automatic', () => {
    show();
    const colour = screen.getAllByRole('button', { name: /^Colour / })[0];
    fireEvent.click(colour);
    expect(colour.getAttribute('aria-pressed')).toBe('true');
    fireEvent.click(colour);
    expect(colour.getAttribute('aria-pressed')).toBe('false');
    expect(screen.getByText('Automatic.')).toBeTruthy();
  });

  it('Enter adds it too, and a refusal stays on screen', async () => {
    server.refuse = "Profile 'trip' already exists";
    show();
    fireEvent.change(name(), { target: { value: 'trip' } });
    fireEvent.keyDown(name(), { key: 'Enter' });
    expect(await screen.findByText("Profile 'trip' already exists")).toBeTruthy();
    expect(openChanges).toEqual([]);
  });

  it('says which keys to share the Sheet with, or that there are none', () => {
    show({ writer: 'writer@keys.example', reader: 'reader@keys.example' });
    expect(screen.getByText(/writer@keys\.example/).closest('p')!.textContent)
      .toBe("Share it with writer@keys.example (Editor) and reader@keys.example (Viewer): home's keys.");
    cleanup();
    show({ writer: null, reader: null });
    expect(screen.getByText('home has no Google keys yet: set them under Google keys to sync.')).toBeTruthy();
  });
});
