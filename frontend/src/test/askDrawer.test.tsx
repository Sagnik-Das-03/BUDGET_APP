// @vitest-environment jsdom
// Ask shows its answer as it is worked out: what it is doing, then the figures
// and rows as soon as they're found, then the words as they're written, and
// at the end the finished answer kept in the chat like before.
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import type { AskResponse, AskStep } from '../lib/types';

globalThis.ResizeObserver ??= class { observe() {} unobserve() {} disconnect() {} } as never;
const server = vi.hoisted(() => ({ step: null as unknown as (s: AskStep) => void, finish: null as unknown as (r: AskResponse) => void, warmed: [] as string[] }));
vi.mock('../lib/api', () => {
  const known: Record<string, unknown> = {
    chatThreads: async () => [],
    chatMessages: async () => [],
    llmModelStatus: async () => ({ task: 'query_parse', available: true, loaded: true }),
    warmupModel: async (task: string) => { server.warmed.push(task); return { task, loaded: true }; },
    askStream: (_q: string, _t: number | null, onStep: (s: AskStep) => void) => new Promise((ok) => {
      server.step = onStep;
      server.finish = ok;
    }),
  };
  return { api: new Proxy(known, { get: (t, k: string) => t[k] ?? (async () => null) }) };
});
const { AskDrawer } = await import('../components/AskDrawer');

afterEach(cleanup);

const row = { date: '2026-12-03', description: 'Zomato dinner', amount: 450, transaction_type: 'Expense', category: 'Food' };
const found = { amount: 450, count: 1, category: null, transaction_type: 'Expense', range: 'all_time', rows: [row],
  confidence: 'high' as const, confidence_reasons: [], plain: 'You spent ₹450 on "zomato" all time.' };

describe('asking a question', () => {
  it('shows each step, the figures before the words, then keeps the answer', async () => {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(<QueryClientProvider client={client}><AskDrawer trigger={<button>Open Ask</button>} /></QueryClientProvider>);
    fireEvent.click(screen.getByText('Open Ask'));
    const box = await screen.findByPlaceholderText(/how much did I spend/);
    fireEvent.change(box, { target: { value: 'zomato total' } });
    fireEvent.keyDown(box, { key: 'Enter' });

    expect(await screen.findByText(/Understanding your question/)).toBeTruthy();
    server.step({ step: 'found', ...found });
    expect(await screen.findByText(found.plain)).toBeTruthy();
    expect(screen.getByText(/Looking it up/)).toBeTruthy();
    server.step({ step: 'writing' });
    server.step({ step: 'text', text: 'Zomato came ' });
    server.step({ step: 'text', text: 'to ₹450.' });
    expect(await screen.findByText('Zomato came to ₹450.')).toBeTruthy();
    expect(screen.getByText(/Writing the answer/)).toBeTruthy();

    server.finish({ ...found, answer: 'Zomato came to ₹450.', thread_id: 7, duration_sec: 2.5, message_id: 11 });
    expect(await screen.findByText(/Answered in 2.5s/)).toBeTruthy();
    expect(screen.queryByText(/Writing the answer/)).toBeNull();
    expect(server.warmed).toEqual([]);  // already loaded: nothing to warm up
  });
});
