// @vitest-environment jsdom
// Every page opens and shows its heading on a profile with nothing in it yet:
// a page that crashes on empty answers fails here, not in front of someone
// who just made a profile.
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, render, screen } from '@testing-library/react';
import { Component, type ReactNode } from 'react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { SETTINGS_TABS } from '../lib/settingsTabs';

// jsdom has no ResizeObserver; the colour pickers' popovers ask for one.
globalThis.ResizeObserver ??= class { observe() {} unobserve() {} disconnect() {} } as never;
vi.mock('echarts-for-react', () => ({ default: () => null }));
vi.mock('@/components/ui/select', () => import('./nativeSelect'));
vi.mock('../lib/api', async () => {
  const { EMPTY } = await import('./emptyServer');
  return { api: EMPTY, ApiError: class extends Error { status = 0; } };
});

class Catch extends Component<{ children: ReactNode }, { error: Error | null }> {
  state = { error: null as Error | null };
  static getDerivedStateFromError(error: Error) { return { error }; }
  render() { return this.state.error ? <p>crashed: {this.state.error.message} {this.state.error.stack?.split("\n")[1]}</p> : this.props.children; }
}

const PAGES: [string, () => Promise<ReactNode>, RegExp][] = [
  ['Dashboard', async () => { const { Dashboard } = await import('../pages/Dashboard'); return <Dashboard />; }, /Dashboard|This month/],
  ['Transactions', async () => { const { Transactions } = await import('../pages/Transactions'); return <Transactions />; }, /Transactions/],
  ['Recurring', async () => { const { Recurring } = await import('../pages/Recurring'); return <Recurring />; }, /Recurring/],
  ['Import', async () => { const { Import } = await import('../pages/Import'); return <Import />; }, /Import/],
  ['Compare', async () => { const { Compare } = await import('../pages/Compare'); return <Compare />; }, /Compare/],
  ['Training', async () => { const { Training } = await import('../pages/Training'); return <Training />; }, /AI training|Training/],
  ['Conflicts', async () => { const { Conflicts } = await import('../pages/Conflicts'); return <Conflicts />; }, /Conflicts/],
  ['Trash', async () => { const { Trash } = await import('../pages/Trash'); return <Trash />; }, /Trash/],
  ['Settings', async () => { const { Settings } = await import('../pages/Settings'); return <Settings />; }, /Settings/],
  ['Admin', async () => { const { Admin } = await import('../pages/Admin'); return <Admin />; }, /Admin/],
  ['AccountSettings', async () => { const { AccountSettings } = await import('../pages/AccountSettings'); return <AccountSettings />; }, /Account/],
  ['AccountView', async () => { const { AccountView } = await import('../pages/AccountView'); return <AccountView />; }, /All profiles|profiles/],
  ['Phone', async () => { const { Phone } = await import('../pages/Phone'); return <Phone />; }, /Phone/],
  ['Login', async () => { const { Login } = await import('../pages/Login'); return <Login />; }, /Log in|Budget Tracker/],
];

afterEach(cleanup);

describe('every page on an empty profile', () => {
  it.each(PAGES)('%s opens', async (_name, page, heading) => {
    await opens(await page(), heading);
  });

  it.each(SETTINGS_TABS.map((t) => [t.id]))('Settings > %s opens', async (id) => {
    const { Settings } = await import('../pages/Settings');
    await opens(<Settings />, /Settings/, `/settings?tab=${id}`);
  });
});

async function opens(page: ReactNode, heading: RegExp, url = '/') {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(<QueryClientProvider client={client}><MemoryRouter initialEntries={[url]}><Catch>{page}</Catch></MemoryRouter></QueryClientProvider>);
    expect((await screen.findAllByText(heading, undefined, { timeout: 3000 })).length).toBeGreaterThan(0);
    await new Promise((r) => setTimeout(r, 300));  // the answers arrive
    expect(screen.queryByText(/^crashed:/)?.textContent ?? '').toBe('');
}
