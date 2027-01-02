import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect, useRef, useState, type ReactNode } from 'react';
import { api } from './api';
import type { AskCard, AskFound, AskResponse, AskStep } from './types';
import { AskChatContext, type AskChat, type Landed, type Pending, type StoredMessage } from './useAskChat';
import { useElapsedSeconds } from './useElapsedSeconds';

function cardOf(res: AskResponse): AskCard | null {
  const f = res as AskResponse & Partial<AskFound>;
  if (!f.plain) return null;  // not understood: nothing was looked up
  return {
    amount: f.amount, count: f.count, category: f.category, transaction_type: f.transaction_type, range: f.range,
    confidence: f.confidence, confidence_reasons: f.confidence_reasons,
    plain: f.plain, aggregation: f.aggregation, lead: f.lead, chips: f.chips, chart: f.chart, search: f.search,
  };
}

function advance(p: Pending, step: AskStep): Pending {
  switch (step.step) {
    case 'understood': return { ...p, step: 'understood', chips: step.chips, seconds: { ...p.seconds, understood: step.seconds } };
    case 'found': return { ...p, step: 'found', found: step, chips: step.chips ?? p.chips, seconds: { ...p.seconds, found: step.seconds } };
    case 'text': return { ...p, step: 'text', text: p.text + step.text };
    case 'writing': return { ...p, step: 'writing' };
    default: return p;
  }
}

/** Ask's state, for the whole app (App.tsx, outside the pages): a question
 * keeps going when the page is left, and its answer goes to the chat it was
 * asked in, whichever chat is open by then. */
export function AskChatProvider({ children, enabled }: { children: ReactNode; enabled: boolean }) {
  const queryClient = useQueryClient();

  // The model that reads questions, loaded once the app opens rather than on
  // the first question; the one that words answers after it, without holding
  // questions back (the figures don't need it).
  const status = useQuery({ queryKey: ['llmModelStatus', 'query_parse'], queryFn: () => api.llmModelStatus('query_parse'), enabled });
  const warmup = useMutation({
    mutationFn: () => api.warmupModel('query_parse'),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['llmModelStatus', 'query_parse'] });
      api.warmupModel('summarize').catch(() => undefined);  // the plain sentence stands in
    },
  });
  const warmed = useRef(false);
  useEffect(() => {
    if (status.data?.available && !status.data.loaded && !warmed.current) {
      warmed.current = true;
      warmup.mutate();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [status.data]);
  const loading = warmup.isPending || (!!status.data?.available && !status.data.loaded && !warmup.isError);
  const loadSeconds = useElapsedSeconds(warmup.isPending);

  const [pending, setPending] = useState<Pending | null>(null);
  const [landed, setLanded] = useState<Landed | null>(null);
  const [draftErrors, setDraftErrors] = useState<Record<string, StoredMessage[]>>({});
  const elapsed = useElapsedSeconds(pending !== null);

  function keep(threadId: number, message: StoredMessage) {
    queryClient.setQueryData(['chatMessages', threadId], (old: StoredMessage[] | undefined) => [...(old ?? []), message]);
  }

  async function ask(question: string, threadId: number | null, draft: string | null) {
    if (pending) return;
    setPending({ threadId, draft, question, step: 'understanding', text: '', seconds: {} });
    try {
      const res = await api.askStream(question, threadId, (step) => setPending((p) => p && advance(p, step)));
      const message: StoredMessage = {
        id: res.message_id ?? Date.now(), question, answer: res.answer, duration_sec: res.duration_sec,
        feedback: null, created_at: new Date().toISOString(), rows: res.rows,
        confidence: res.confidence, confidence_reasons: res.confidence_reasons,
        found: cardOf(res),
      };
      if (res.thread_id) {
        if (threadId === null) queryClient.setQueryData(['chatMessages', res.thread_id], [message]);
        else keep(res.thread_id, message);
        if (draft) {
          setLanded({ draft, threadId: res.thread_id });
          setDraftErrors((all) => { const rest = { ...all }; delete rest[draft]; return rest; });
        }
      }
      queryClient.invalidateQueries({ queryKey: ['chatThreads'] });
    } catch (e) {
      const failed: StoredMessage = {
        id: Date.now(), question, answer: `Couldn't answer: ${(e as Error).message}`, duration_sec: null,
        feedback: null, created_at: new Date().toISOString(), error: true,
      };
      if (threadId !== null) keep(threadId, failed);
      else if (draft) setDraftErrors((all) => ({ ...all, [draft]: [...(all[draft] ?? []), failed] }));
    } finally {
      setPending(null);
    }
  }

  const value: AskChat = {
    pending, elapsed, landed, draftErrors, ask,
    model: { loading, loadSeconds, error: warmup.isError ? (warmup.error as Error).message : null },
  };
  return <AskChatContext.Provider value={value}>{children}</AskChatContext.Provider>;
}
