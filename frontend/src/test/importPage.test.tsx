// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { ImportDraft } from '../lib/types';

// Stands in for the server: the draft, and what the page sends.
const server = vi.hoisted(() => ({ draft: null as ImportDraft | null, commits: [] as unknown[], undos: 0, read: [] as string[] }));
// 50 rows of the app's Select is slow under coverage: plain <select>s stand in.
vi.mock('@/components/ui/select', () => import('./nativeSelect'));
vi.mock('../lib/api', () => ({
  api: {
    capabilities: async () => ({ read_only: false, features: {} }),
    listCategories: async () => [{ id: 1, name: 'Food' }, { id: 2, name: 'Other' }],
    listAccounts: async () => [{ id: 1, name: 'Primary', is_default: true }],
    importDraft: async () => server.draft,
    importDraftChange: async () => ({ ok: true }),
    importDraftCommit: async (add: unknown, drop: unknown) => {
      server.commits.push({ add, drop });
      return { created_count: (add as unknown[]).length, transaction_ids: [] };
    },
    importPreview: async (file: File) => { server.read.push(file.name); return {}; },
    importDraftUndo: async () => { server.undos += 1; return { removed: 1, restored: 2 }; },
  },
}));
const { Import } = await import('../pages/Import');

function draft(rows: number, canUndo = 0): ImportDraft {
  return {
    id: 1, file_name: 'phonepe.csv', kind: 'phonepe_csv', account: 'Primary', remembered: null, skipped_rows: 0,
    total_rows: rows, created_at: '2026-12-26', guessing: 0, can_undo: canUndo,
    rows: Array.from({ length: rows }, (_, i) => ({
      row: { row_key: `r${i}`, date: '2026-12-01', description: `Shop ${i}`, amount: 10 + i, transaction_type: 'Expense' as const,
             category_guess: 'Food', is_duplicate: i === 1, duplicate_of: i === 1 ? 'TXN-1' : null },
      selected: i !== 1, category: 'Food', guessing: false,
    })),
  };
}

function show() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><MemoryRouter><Import /></MemoryRouter></QueryClientProvider>);
}

beforeEach(() => { server.commits = []; server.undos = 0; server.read = []; });
afterEach(cleanup);

describe('the Import page', () => {
  it('shows 50 rows a page and adds the ticked ones of that page, dropping the unticked', async () => {
    server.draft = draft(120);
    show();
    expect(await screen.findByText('Page 1 of 3')).toBeTruthy();
    const add = screen.getByRole('button', { name: /Add 49 ticked on this page/ });  // the duplicate starts unticked
    act(() => add.click());
    await waitFor(() => expect(server.commits).toHaveLength(1));
    const { add: added, drop } = server.commits[0] as { add: { row_key: string }[]; drop: string[] };
    expect(added).toHaveLength(49);
    expect(drop).toEqual(['r1']);
    expect(added.some((a) => a.row_key === 'r50')).toBe(false);  // the next page stays for later
  });

  it('moves between pages', async () => {
    server.draft = draft(120);
    show();
    await screen.findByText('Page 1 of 3');
    fireEvent.click(screen.getByRole('button', { name: 'Next page' }));
    expect(screen.getByText('Page 2 of 3')).toBeTruthy();
    expect(screen.getByText('Shop 50')).toBeTruthy();
  });

  it('offers Undo for the last page added, and sends it', async () => {
    server.draft = draft(3, 2);
    show();
    const undo = await screen.findByRole('button', { name: /Undo last page \(2\)/ });
    act(() => undo.click());
    await waitFor(() => expect(server.undos).toBe(1));
  });

  it('has no Undo when nothing was added', async () => {
    server.draft = draft(3, 0);
    show();
    await screen.findByText('Shop 0');
    expect(screen.queryByRole('button', { name: /Undo last page/ })).toBeNull();
  });

  it('reads a statement dropped on the box', async () => {
    server.draft = null;
    show();
    const box = (await screen.findByText(/Drop a statement here/)).closest('label')!;
    const file = new File(['a,b'], 'june.csv', { type: 'text/csv' });
    fireEvent.dragOver(box, { dataTransfer: { files: [file] } });
    fireEvent.drop(box, { dataTransfer: { files: [file] } });
    await waitFor(() => expect(server.read).toEqual(['june.csv']));
  });
});
