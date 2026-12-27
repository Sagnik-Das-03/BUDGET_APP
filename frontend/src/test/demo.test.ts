import { describe, expect, it } from 'vitest';
import { answerFor, keyOf } from '../demo/install';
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
    },
  };

  it('gives the recorded answer, or the nearest one for the same page', () => {
    expect(answerFor(rec, 'GET', at('/api/dashboard/summary?range=all_time')).body).toEqual({ month: 'all' });
    expect(answerFor(rec, 'GET', at('/api/dashboard/summary?range=custom&date_from=2026-01-01')).status).toBe(200);
    expect(answerFor(rec, 'GET', at('/api/budgets')).status).toBe(404);
  });

  it('refuses every change, saying it is a demo', () => {
    for (const method of ['POST', 'PUT', 'PATCH', 'DELETE']) {
      const { status, body } = answerFor(rec, method, at('/api/dashboard/summary?range=this_month'));
      expect(status).toBe(403);
      expect((body as { detail: string }).detail).toMatch(/demo/);
    }
  });
});
