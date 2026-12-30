// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { Transaction } from '../lib/types';
import { UndoContext } from '../lib/undoContext';

// jsdom has no ResizeObserver; the checkbox asks for one.
globalThis.ResizeObserver ??= class { observe() {} unobserve() {} disconnect() {} } as never;
const server = vi.hoisted(() => ({ calls: [] as unknown[], forgot: [] as number[] }));
vi.mock('@/lib/api', () => ({
  api: {
    bulkRenameTransactions: async (ids: string[], description: string, remember: boolean) => {
      server.calls.push({ ids, description, remember });
      return { renamed: ids.length, remembered: remember ? 1 : 0, rules: remember ? [7] : [] };
    },
    forgetRenameRule: async (id: number) => { server.forgot.push(id); return []; },
  },
}));
const { RenameDialog } = await import('../components/transactions/RenameDialog');

const row = (id: string, description: string) => ({ transaction_id: id, description }) as Transaction;
const ROWS = [row('T1', 'INTERES T CREDIT'), row('T2', 'INT.CREDIT 30-11'), row('T3', 'INTERES T CREDIT')];
let offered: { message: string; undo: () => Promise<unknown> }[] = [];
let done = 0;

function show() {
  const client = new QueryClient();
  render(
    <QueryClientProvider client={client}>
      <UndoContext.Provider value={(message, undo) => offered.push({ message, undo })}>
        <RenameDialog rows={ROWS} open onClose={() => {}} onDone={() => { done += 1; }} />
      </UndoContext.Provider>
    </QueryClientProvider>);
}

beforeEach(() => { server.calls = []; server.forgot = []; offered = []; done = 0; });
afterEach(cleanup);

describe('the Rename dialog', () => {
  it('shows each old name once, and renames all the ticked rows, remembering by default', async () => {
    show();
    expect(screen.getByText('Rename 3 transactions')).toBeTruthy();
    expect(screen.getAllByText('INTERES T CREDIT')).toHaveLength(1);
    const go = screen.getByRole('button', { name: 'Rename' }) as HTMLButtonElement;
    expect(go.disabled).toBe(true);
    fireEvent.change(screen.getByLabelText('New description'), { target: { value: ' Interest credit ' } });
    fireEvent.click(go);
    await waitFor(() => expect(server.calls).toHaveLength(1));
    expect(server.calls[0]).toEqual({ ids: ['T1', 'T2', 'T3'], description: 'Interest credit', remember: true });
    await waitFor(() => expect(done).toBe(1));
    expect(offered[0].message).toBe('Renamed 3 to "Interest credit"');
  });

  it('can rename these only, and Undo puts each old name back and forgets the rule', async () => {
    show();
    fireEvent.change(screen.getByLabelText('New description'), { target: { value: 'Interest' } });
    fireEvent.click(screen.getByRole('checkbox', { name: /Rename later ones too/ }));
    fireEvent.click(screen.getByRole('button', { name: 'Rename' }));
    await waitFor(() => expect(offered).toHaveLength(1));
    expect(server.calls[0]).toMatchObject({ remember: false });

    // Remembered this time, then undone.
    server.calls = []; offered = [];
    fireEvent.click(screen.getByRole('checkbox', { name: /Rename later ones too/ }));
    fireEvent.change(screen.getByLabelText('New description'), { target: { value: 'Interest' } });
    fireEvent.click(screen.getByRole('button', { name: 'Rename' }));
    await waitFor(() => expect(offered).toHaveLength(1));
    await offered[0].undo();
    expect(server.calls.slice(1)).toEqual([
      { ids: ['T1', 'T3'], description: 'INTERES T CREDIT', remember: false },
      { ids: ['T2'], description: 'INT.CREDIT 30-11', remember: false },
    ]);
    expect(server.forgot).toEqual([7]);
  });
});
