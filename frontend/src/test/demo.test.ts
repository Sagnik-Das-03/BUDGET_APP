import { describe, expect, it } from 'vitest';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { HANDLERS, answerFor, demoServer, keyOf } from '../demo/install';
import type { Transaction } from '../lib/types';
import cases from './demoKeys.json';

const at = (path: string) => new URL(path, 'https://example.org');

// The same cases are checked against scripts/record_demo.py (backend/tests/test_record_demo.py):
// a key built differently on either side would leave the demo's pages empty.
describe('the demo', () => {
  it('looks answers up by the same key the recording saved them under', () => {
    for (const [path, key] of cases) expect(keyOf('get', at(path))).toBe(key);
  });

  const rec = {
    recorded_at: '2026-12-27T10:00:00+00:00',
    answers: {
      'GET /api/dashboard/summary?range=this_month': { status: 200, body: { month: 'December' } },
      'GET /api/dashboard/summary?range=all_time': { status: 200, body: { month: 'all' } },
      'GET /api/capabilities': { status: 200, body: { demo_edit: ['transactions', 'trash'] } },
      'GET /api/accounts': { status: 200, body: [{ name: 'Savings' }, { name: 'Main bank', is_default: true }] },
      'GET /api/transactions': {
        status: 200,
        body: [
          { transaction_id: 'TXN-2026-000001', date: '2026-12-20', description: 'Rent', amount: 22000, category: 'Rent', account: 'Main bank', transaction_type: 'Expense' },
          { transaction_id: 'TXN-2026-000002', date: '2026-11-03', description: 'Salary', amount: 90000, category: 'Salary', account: 'Main bank', transaction_type: 'Income' },
        ],
      },
    },
  };

  it('gives the recorded answer, or the nearest one for the same page', () => {
    expect(answerFor(rec, 'GET', at('/api/dashboard/summary?range=all_time')).body).toEqual({ month: 'all' });
    expect(answerFor(rec, 'GET', at('/api/dashboard/summary?range=custom&date_from=2026-01-01')).status).toBe(200);
    expect(answerFor(rec, 'GET', at('/api/budgets')).status).toBe(404);
  });

  it('refuses every other change, saying it is a demo', () => {
    for (const method of ['POST', 'PUT', 'PATCH', 'DELETE']) {
      const { status, body } = answerFor(rec, method, at('/api/dashboard/summary?range=this_month'));
      expect(status).toBe(403);
      expect((body as { detail: string }).detail).toMatch(/demo/);
    }
  });

  it('keeps added transactions in the page, in the list they belong to, until deleted', () => {
    const server = demoServer(rec, () => new Date('2026-12-27T10:00:00Z'));
    const list = (q: string) => server('GET', at(`/api/transactions?${q}`), null).body as Transaction[];
    const [tea] = server('POST', at('/api/transactions/bulk'), {
      transactions: [{ date: '2026-12-24', description: 'Tea stall', amount: 40, transaction_type: 'Expense', category: 'Food', account: null }],
    }).body as Transaction[];
    expect(tea.account).toBe('Main bank');  // no account picked: the default one
    expect(tea.period_key).toBe('2026-12');
    expect(list('year=2026&month=12').map((t) => t.description)).toEqual(['Tea stall', 'Rent']);  // newest first
    expect(list('year=2026&month=12&search=tea')).toHaveLength(1);
    expect(list('year=2026&month=11').map((t) => t.description)).toEqual(['Salary']);  // any month, not only the recorded one
    expect(list('type=Income').map((t) => t.description)).toEqual(['Salary']);
    expect(list('year=2026&month=12&category=Food&category_exclude=true').some((t) => t.description === 'Tea stall')).toBe(false);
    expect(server('DELETE', at(`/api/transactions/${tea.transaction_id}`), null).status).toBe(200);
    expect(list('year=2026&month=12').map((t) => t.description)).toEqual(['Rent']);
  });

  it('edits, deletes to the Trash, brings back and deletes for good, in the page', () => {
    const server = demoServer(rec, () => new Date('2026-12-27T10:00:00Z'));
    const list = () => (server('GET', at('/api/transactions?year=2026&month=12'), null).body as Transaction[]).map((t) => `${t.description} ${t.amount}`);
    const trash = () => (server('GET', at('/api/transactions/trash'), null).body as Transaction[]).map((t) => t.description);
    const rent = 'TXN-2026-000001';
    server('PUT', at(`/api/transactions/${rent}`), { date: '2026-12-20', description: 'Rent, December', amount: 21000, transaction_type: 'Expense', category: 'Rent', account: null });
    expect(list()).toEqual(['Rent, December 21000']);
    server('DELETE', at(`/api/transactions/${rent}`), null);
    expect(list()).toEqual([]);
    expect(trash()).toEqual(['Rent, December']);
    server('POST', at(`/api/transactions/${rent}/restore`), null);  // the Undo after a delete
    expect(list()).toEqual(['Rent, December 21000']);
    server('POST', at('/api/transactions/bulk_delete'), { transaction_ids: [rent] });
    expect(server('POST', at('/api/transactions/bulk_permanent_delete'), { transaction_ids: [rent] }).body).toMatchObject({ deleted: 1 });
    expect(trash()).toEqual([]);
    expect(server('PUT', at(`/api/transactions/${rent}`), {}).status).toBe(404);
    // Anything else still says it's a demo.
    expect(server('POST', at(`/api/transactions/TXN-2026-000002/split`), { parts: [] }).status).toBe(403);
  });

  it('changes only what features.yaml marks demo: edit', () => {
    const viewOnly = { ...rec, answers: { ...rec.answers, 'GET /api/capabilities': { status: 200, body: { demo_edit: ['transactions'] } } } };
    const server = demoServer(viewOnly, () => new Date('2026-12-27T10:00:00Z'));
    server('DELETE', at('/api/transactions/TXN-2026-000001'), null);
    // The Trash isn't editable here: restoring is refused, as on any other change.
    expect(server('POST', at('/api/transactions/TXN-2026-000001/restore'), null).status).toBe(403);
  });

  it('has handlers for every feature features.yaml marks demo: edit, and for no other', () => {
    const yaml = readFileSync(resolve(__dirname, '../../../backend/app/core/features.yaml'), 'utf8');
    const edit = [...yaml.matchAll(/^(\w+):\s*\{[^}]*\bdemo:\s*edit\b/gm)].map((m) => m[1]);
    expect(edit.length).toBeGreaterThan(0);
    expect(Object.keys(HANDLERS).sort()).toEqual(edit.sort());
  });
});
