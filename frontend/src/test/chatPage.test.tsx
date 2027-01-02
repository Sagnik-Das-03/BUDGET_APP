// @vitest-environment jsdom
// The Ask page: what the model is doing as it goes, the answer as a card with
// its figure and chart, each answer kept in the chat it was asked in whatever
// chat is open by then, and a chat deleted only when confirmed.
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom';
import type { EChartsOption } from 'echarts';
import { useEffect } from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { AskResponse, AskStep, ChatMessage } from '../lib/types';

globalThis.ResizeObserver ??= class { observe() {} unobserve() {} disconnect() {} } as never;
const server = vi.hoisted(() => ({
  threads: [] as { id: number; title: string; updated_at: string }[],
  messages: {} as Record<number, ChatMessage[]>,
  step: null as unknown as (s: AskStep) => void,
  finish: null as unknown as (r: AskResponse) => void,
  asked: [] as [string, number | null][],
  deleteFails: false,
  chart: null as EChartsOption | null,
}));
vi.mock('@/lib/echarts', () => ({ default: ({ option }: { option: EChartsOption }) => { server.chart = option; return null; } }));
vi.mock('@/components/ui/select', () => import('./nativeSelect'));
vi.mock('../lib/api', () => {
  const known: Record<string, unknown> = {
    capabilities: async () => ({ read_only: false, features: { ai: true } }),
    llmStatus: async () => ({ models: { query_parse: 'qwen' } }),
    chatThreads: async () => server.threads,
    chatMessages: async (id: number) => server.messages[id] ?? [],
    llmModelStatus: async () => ({ task: 'query_parse', available: true, loaded: true }),
    deleteChatThread: async (id: number) => {
      if (server.deleteFails) throw new Error('database is locked');
      server.threads = server.threads.filter((t) => t.id !== id);
      return { deleted: true };
    },
    askStream: (q: string, threadId: number | null, onStep: (s: AskStep) => void) => new Promise((ok) => {
      server.asked.push([q, threadId]);
      server.step = onStep;
      server.finish = ok;
    }),
  };
  return { api: new Proxy(known, { get: (t, k: string) => t[k] ?? (async () => null) }) };
});
const { AskChatProvider } = await import('../lib/askChat');
const { Chat } = await import('../pages/Chat');
const { transactionsLink } = await import('../lib/askLink');
const { setNumbersShown } = await import('../lib/numbers');

let where = '';
function Where() {
  const path = useLocation().pathname;
  useEffect(() => { where = path; }, [path]);
  return null;
}

function open(path: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <AskChatProvider enabled>
          <Routes><Route path="/chat" element={<Chat />} /><Route path="/chat/:threadId" element={<Chat />} /></Routes>
          <Where />
        </AskChatProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return client;
}

async function ask(text: string) {
  const box = await screen.findByLabelText('Your question');
  await vi.waitFor(() => expect((screen.getByRole('button', { name: 'Ask' }) as HTMLButtonElement).disabled).toBe(false), { timeout: 2000 }).catch(() => {});
  fireEvent.change(box, { target: { value: text } });
  fireEvent.submit(box.closest('form')!);
}

const row = { date: '2026-12-03', description: 'Zomato dinner', amount: 450, transaction_type: 'Expense', category: 'Food' };
const found = {
  amount: 450, count: 1, category: 'Food', transaction_type: 'Expense', range: 'last_month', rows: [row],
  confidence: 'high' as const, confidence_reasons: [], plain: 'You spent ₹450 on Food last month.', aggregation: 'sum' as const,
  chips: ['Spending', 'Food', 'last month', 'total'],
  chart: { by: 'day' as const, points: [{ key: '2026-12-01', value: 0 }, { key: '2026-12-03', value: 450 }] },
  search: { from: '2026-12-01', to: '2026-12-31', categories: ['Food'], exclude_categories: [], transaction_type: 'Expense', keyword: '' },
};
const doneFor = (thread_id: number, message_id: number) => ({ ...found, answer: 'Food came to ₹450.', thread_id, duration_sec: 9.4, message_id });

beforeEach(() => {
  setNumbersShown(true);
  server.threads = [{ id: 1, title: 'Food', updated_at: '' }, { id: 2, title: 'Rent', updated_at: '' }];
  server.messages = {};
  server.asked = [];
  server.deleteFails = false;
  server.chart = null;
});
afterEach(cleanup);

describe('the Ask page', () => {
  it('shows each step with its time and what it looks for, then the answer as a card', async () => {
    open('/chat/1');
    await ask('food last month');
    expect(await screen.findByText(/Understanding your question…/)).toBeTruthy();
    act(() => server.step({ step: 'understood', chips: found.chips, seconds: 8.2 }));
    expect(await screen.findByText('· 8.2 s')).toBeTruthy();
    expect(within(screen.getByLabelText('What it looked for')).getByText('last month')).toBeTruthy();
    act(() => server.step({ step: 'found', seconds: 0.1, ...found }));
    expect(await screen.findByText(found.plain)).toBeTruthy();
    expect(screen.getAllByText('₹450')[0].className).toContain('text-2xl');  // the figure, big
    expect((server.chart!.series as { data: number[] }[])[0].data).toEqual([0, 450]);
    act(() => server.step({ step: 'text', text: 'Food came to ₹450.' }));
    expect(await screen.findByText('Food came to ₹450.')).toBeTruthy();

    await act(async () => server.finish(doneFor(1, 11)));
    expect(await screen.findByText(/Answered in 9.4 s/)).toBeTruthy();
    expect(screen.queryByLabelText('Progress')).toBeNull();
    const link = screen.getByRole('link', { name: /Open these in Transactions/ }) as HTMLAnchorElement;
    expect(link.getAttribute('href')).toBe('/transactions?from=2026-12-01&to=2026-12-31&category=Food&type=Expense');
    // Next questions that fit: not "last month" again, it was about last month.
    expect(screen.queryByRole('button', { name: 'And last month?' })).toBeNull();
    expect(screen.getByRole('button', { name: 'By category' })).toBeTruthy();
  });

  it('keeps an answer in the chat it was asked in when another chat is opened meanwhile', async () => {
    const client = open('/chat/1');
    await ask('food last month');
    await screen.findByText(/Understanding your question…/);
    fireEvent.click(screen.getAllByRole('link', { name: 'Rent' })[0]);
    await vi.waitFor(() => expect(where).toBe('/chat/2'));
    expect(screen.queryByLabelText('Progress')).toBeNull();  // not shown in the other chat
    expect(screen.getByRole('link', { name: 'another chat' }).getAttribute('href')).toBe('/chat/1');

    await act(async () => server.finish(doneFor(1, 11)));
    expect(where).toBe('/chat/2');  // no jumping back
    expect((client.getQueryData(['chatMessages', 1]) as ChatMessage[]).map((m) => m.id)).toEqual([11]);
    expect(client.getQueryData(['chatMessages', 2]) ?? []).toEqual([]);
  });

  it('gives a new chat its own address once its first answer is in', async () => {
    open('/chat');
    await ask('food last month');
    await screen.findByText(/Understanding your question…/);
    server.threads = [{ id: 7, title: 'food last month', updated_at: '' }, ...server.threads];  // made by the answer
    await act(async () => server.finish(doneFor(7, 12)));
    await vi.waitFor(() => expect(where).toBe('/chat/7'));
    expect(await screen.findByText('Food came to ₹450.')).toBeTruthy();
    expect(server.asked).toEqual([['food last month', null]]);
  });

  it('deletes a chat only when confirmed, and says so when it fails', async () => {
    open('/chat/1');
    fireEvent.click(await screen.findByRole('button', { name: 'Delete chat: Rent' }));
    fireEvent.click(await screen.findByRole('button', { name: 'Keep it' }));
    expect(server.threads.map((t) => t.id)).toEqual([1, 2]);

    server.deleteFails = true;
    fireEvent.click(screen.getByRole('button', { name: 'Delete chat: Rent' }));
    fireEvent.click(await screen.findByRole('button', { name: 'Delete' }));
    expect(await screen.findByText(/Couldn't delete it: database is locked/)).toBeTruthy();

    server.deleteFails = false;
    fireEvent.click(screen.getByRole('button', { name: 'Delete' }));
    await vi.waitFor(() => expect(screen.queryByRole('link', { name: 'Rent' })).toBeNull());
    expect(where).toBe('/chat/1');
  });

  it('opens an answer from before cards were kept as plain text', async () => {
    server.messages[1] = [{ id: 5, question: 'old one', answer: 'You spent ₹10.', duration_sec: 3, feedback: null, created_at: '' }];
    open('/chat/1');
    expect(await screen.findByText('You spent ₹10.')).toBeTruthy();
    expect(screen.queryByLabelText('What it looked for')).toBeNull();
  });
});

describe('the Transactions link of an answer', () => {
  it('carries all but the left-out categories, the search word, or all time', () => {
    const s = found.search;
    expect(transactionsLink({ ...s, categories: [], exclude_categories: ['Rent', 'Bills'], keyword: 'zomato', transaction_type: null }))
      .toBe('/transactions?from=2026-12-01&to=2026-12-31&category=Rent&category=Bills&exclude=1&q=zomato');
    expect(transactionsLink({ from: null, to: null, categories: [], exclude_categories: [], transaction_type: null, keyword: '' }))
      .toBe('/transactions?all=1');
  });

  it('carries the amounts asked about', () => {
    expect(transactionsLink({ ...found.search, categories: [], amount_min: 500, amount_max: null }))
      .toBe('/transactions?from=2026-12-01&to=2026-12-31&type=Expense&min=500');
  });
});

describe('a grouped answer', () => {
  it('heads the card with its top one and draws the shops across', async () => {
    open('/chat/1');
    await ask('which shops last month');
    const shops = {
      ...found, aggregation: 'by_shop' as const, category: null, count: 2, amount: 1450, lead: 'Zomato, the top shop',
      chips: ['Spending', 'All categories', 'last month', 'by shop'],
      chart: { by: 'shop' as const, points: [{ key: 'Zomato', value: 1450 }, { key: 'Swiggy', value: 250 }] },
    };
    act(() => server.step({ step: 'found', seconds: 0.1, ...shops }));
    expect(await screen.findByText('Zomato, the top shop')).toBeTruthy();
    expect(screen.getAllByText('₹1,450')[0].className).toContain('text-2xl');
    expect((server.chart!.yAxis as { data: string[] }).data).toEqual(['Zomato', 'Swiggy']);  // names down the side
    await act(async () => server.finish({ ...shops, answer: 'Zomato, at ₹1,450.', thread_id: 1, duration_sec: 2, message_id: 12 }));
    expect(screen.queryByRole('button', { name: 'Which shops?' })).toBeNull();
    expect(screen.getByRole('button', { name: 'Month by month' })).toBeTruthy();
  });

  it('compares two periods: the change under the figure, the periods side by side', async () => {
    open('/chat/1');
    await ask('this month vs last month');
    const compared = {
      ...found, aggregation: 'compare' as const, amount: 950, lead: 'this month, up 27% on last month',
      chips: ['Spending', 'All categories', 'this month vs last month', 'compared'],
      chart: { by: 'period' as const, points: [{ key: 'last month', value: 750 }, { key: 'this month', value: 950 }] },
    };
    act(() => server.step({ step: 'found', seconds: 0.1, ...compared }));
    expect(await screen.findByText('this month, up 27% on last month')).toBeTruthy();
    expect((server.chart!.xAxis as { data: string[] }).data).toEqual(['last month', 'this month']);  // bars up
    await act(async () => server.finish({ ...compared, answer: 'You spent ₹950, ₹200 more.', thread_id: 1, duration_sec: 2, message_id: 13 }));
    expect(screen.getByText('this month, up 27% on last month')).toBeTruthy();  // still there once answered
    expect(screen.queryByRole('button', { name: 'Compared with the period before' })).toBeNull();
    expect(screen.getByRole('button', { name: 'By category' })).toBeTruthy();
  });

  it('gives the bills due with the next one under the total, and no rows to open', async () => {
    open('/chat/1');
    await ask('what bills are due');
    const bills = {
      ...found, aggregation: 'bills' as const, amount: 1048, count: 2, rows: [], lead: 'Netflix next, 1 Jan (late)',
      chips: ['in the next 7 days', 'bills due'], search: null,
      chart: { by: 'shop' as const, points: [{ key: 'Netflix', value: 649 }, { key: 'Airtel', value: 399 }] },
    };
    act(() => server.step({ step: 'found', seconds: 0.1, ...bills }));
    expect(await screen.findByText('Netflix next, 1 Jan (late)')).toBeTruthy();
    await act(async () => server.finish({ ...bills, answer: '2 bills due, ₹1,048 in all.', thread_id: 1, duration_sec: 2, message_id: 14 }));
    expect(screen.getByText('Netflix next, 1 Jan (late)')).toBeTruthy();
    expect(screen.queryByRole('link', { name: /Open these in Transactions/ })).toBeNull();
    expect(screen.queryByRole('button', { name: 'By category' })).toBeNull();  // no follow-ups that don't fit
  });
});
