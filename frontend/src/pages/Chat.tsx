import { useEffect, useRef, useState } from 'react';
import { Link, useLocation, useNavigate, useParams } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Loader2, MessageSquare, Plus, Send, Trash2 } from 'lucide-react';
import { api } from '@/lib/api';
import { useAskChat, type StoredMessage } from '@/lib/useAskChat';
import { AI_OFF_NOTE, useCapabilities } from '@/lib/useCapabilities';
import { cn } from '@/lib/utils';
import type { ChatThread } from '@/lib/types';
import { AnswerCard, LiveAnswer } from '@/components/ask/AnswerCard';
import { ModelBadge } from '@/components/ModelBadge';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import {
  AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription,
  AlertDialogFooter, AlertDialogHeader, AlertDialogTitle,
} from '@/components/ui/alert-dialog';

const EXAMPLES = [
  'How much did I spend on food last month?',
  'Where did my money go this year, by category?',
  'How many times did I order from Zomato this month?',
  'Which shops did I spend the most at in the last 3 months?',
  'My 5 biggest purchases this year',
  'Did I spend more this month than last month?',
  'What % of my spending went on food this year?',
  'Am I within my budgets this month?',
  'What bills are due this week?',
];

/** A few next questions that the last answer makes natural. */
function followUps(last: StoredMessage | undefined): string[] {
  const card = last?.found;
  if (!card || card.aggregation === 'bills' || card.aggregation === 'goal') return [];  // about everything, not a search
  const out: string[] = [];
  if (card.range !== 'last_month') out.push('And last month?');
  if (card.aggregation !== 'compare' && card.search?.from && card.search.to) out.push('Compared with the period before');
  if (card.aggregation !== 'breakdown') out.push('By category');
  if (card.aggregation !== 'by_month' && card.chart?.by !== 'day') out.push('Month by month');
  if (card.aggregation !== 'by_shop') out.push('Which shops?');
  if (card.aggregation !== 'count') out.push('How many transactions?');
  return out.slice(0, 3);
}

function ChatList({ threads, activeId, busyId, onDelete }: {
  threads: ChatThread[]; activeId: number | null; busyId: number | null; onDelete: (t: ChatThread) => void;
}) {
  return (
    <nav aria-label="Chats" className="flex flex-col gap-0.5">
      <Link to="/chat" className={cn('flex items-center gap-2 rounded-md px-2.5 py-2 text-sm hover:bg-accent', activeId === null && 'bg-accent font-medium')}>
        <Plus className="size-4" /> New chat
      </Link>
      {threads.map((t) => (
        <div key={t.id} className={cn('group flex items-center rounded-md hover:bg-accent', t.id === activeId && 'bg-accent font-medium')}>
          <Link to={`/chat/${t.id}`} className="flex min-w-0 flex-1 items-center gap-2 px-2.5 py-2 text-sm" aria-current={t.id === activeId ? 'page' : undefined}>
            {t.id === busyId ? <Loader2 className="size-4 shrink-0 animate-spin text-muted-foreground" /> : <MessageSquare className="size-4 shrink-0 text-muted-foreground" />}
            <span className="truncate">{t.title}</span>
          </Link>
          <button type="button" aria-label={`Delete chat: ${t.title}`} onClick={() => onDelete(t)}
            className="mr-1 rounded p-1.5 text-muted-foreground opacity-60 hover:bg-destructive/15 hover:text-destructive group-hover:opacity-100 focus-visible:opacity-100">
            <Trash2 className="size-3.5" />
          </button>
        </div>
      ))}
    </nav>
  );
}

/** Ask about your money in plain words: chats on the left, the open one on the right. */
export function Chat() {
  const { threadId } = useParams();
  const activeId = threadId ? Number(threadId) : null;
  const draft = useLocation().key;  // a new chat: each visit to /chat is its own
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const { aiFor } = useCapabilities();
  const { pending, elapsed, landed, draftErrors, ask, model } = useAskChat();
  const [question, setQuestion] = useState('');
  const [deleting, setDeleting] = useState<ChatThread | null>(null);
  const end = useRef<HTMLDivElement>(null);

  const threads = useQuery({ queryKey: ['chatThreads'], queryFn: () => api.chatThreads() });
  const messages = useQuery({
    queryKey: ['chatMessages', activeId], queryFn: () => api.chatMessages(activeId as number), enabled: activeId !== null,
  });
  const shown: StoredMessage[] = activeId === null ? draftErrors[draft] ?? [] : (messages.data as StoredMessage[] | undefined) ?? [];
  const here = pending && (activeId !== null ? pending.threadId === activeId : pending.draft === draft) ? pending : null;

  // A question asked in this new chat was answered: the chat has its own address now.
  useEffect(() => {
    if (landed && activeId === null && landed.draft === draft) navigate(`/chat/${landed.threadId}`, { replace: true });
  }, [landed, activeId, draft, navigate]);
  // Deleted (here or on another device): back to a new chat. Only by a list
  // fetched since: a chat just made isn't in the one from before it.
  useEffect(() => {
    if (activeId !== null && threads.data && !threads.isFetching && landed?.threadId !== activeId
        && !threads.data.some((t) => t.id === activeId)) navigate('/chat', { replace: true });
  }, [threads.data, threads.isFetching, activeId, landed, navigate]);
  useEffect(() => { end.current?.scrollIntoView?.({ block: 'end' }); }, [shown.length, here?.step, here?.text]);

  const feedback = useMutation({
    mutationFn: ({ messageId, helpful, note }: { messageId: number; helpful: boolean; note?: string }) => api.sendChatFeedback(messageId, helpful, note),
    onSuccess: (_r, { messageId, helpful }) => queryClient.setQueryData(['chatMessages', activeId], (list: StoredMessage[] | undefined) =>
      (list ?? []).map((m) => (m.id === messageId ? { ...m, feedback: helpful ? 'up' as const : 'down' as const } : m))),
  });
  const remove = useMutation({
    mutationFn: (id: number) => api.deleteChatThread(id),
    onSuccess: (_r, id) => {
      setDeleting(null);
      queryClient.removeQueries({ queryKey: ['chatMessages', id] });
      queryClient.invalidateQueries({ queryKey: ['chatThreads'] });
      if (id === activeId) navigate('/chat', { replace: true });
    },
  });

  const ready = aiFor('query_parse') === 'ready';
  const elsewhere = pending && !here;
  const canAsk = ready && !pending && !model.loading;
  function submit(q: string) {
    const text = q.trim();
    if (!text || !canAsk) return;
    ask(text, activeId, activeId === null ? draft : null);
    setQuestion('');
  }
  const list = threads.data ?? [];
  const suggestions = here ? [] : followUps(shown.at(-1));

  return (
    <div className="flex min-h-[calc(100dvh-7rem)] flex-col">
      <div className="mb-4 flex flex-wrap items-center gap-2">
        <h1 className="text-2xl font-semibold tracking-tight">Ask</h1>
        <ModelBadge task="query_parse" />
      </div>
      <div className="flex flex-1 flex-col gap-4 md:grid md:grid-cols-[15rem_1fr] md:gap-6">
        <aside aria-label="Chats" className="hidden md:block">
          <div className="sticky top-4 max-h-[calc(100dvh-9rem)] overflow-y-auto rounded-lg border bg-card p-1.5">
            <ChatList threads={list} activeId={activeId} busyId={pending?.threadId ?? null} onDelete={setDeleting} />
          </div>
        </aside>
        <div className="flex gap-2 md:hidden">
          <Select value={activeId === null ? 'new' : String(activeId)} onValueChange={(v) => navigate(v === 'new' ? '/chat' : `/chat/${v}`)}>
            <SelectTrigger className="flex-1" aria-label="Chat"><SelectValue /></SelectTrigger>
            <SelectContent>
              <SelectItem value="new">New chat</SelectItem>
              {list.map((t) => <SelectItem key={t.id} value={String(t.id)}>{t.title}</SelectItem>)}
            </SelectContent>
          </Select>
          {activeId !== null && (
            <Button variant="outline" size="icon" aria-label="Delete this chat" onClick={() => setDeleting(list.find((t) => t.id === activeId) ?? null)}>
              <Trash2 className="size-4" />
            </Button>
          )}
        </div>

        <section className="flex min-w-0 flex-col" aria-label="Conversation">
          <div className="flex flex-1 flex-col gap-5 pb-4">
            {!ready && <p className="rounded-lg border bg-card p-4 text-sm text-muted-foreground">{AI_OFF_NOTE}</p>}
            {ready && model.loading && (
              <p className="flex items-center gap-2 text-sm text-muted-foreground">
                <Loader2 className="size-4 animate-spin" /> Loading the AI model… {model.loadSeconds} s
              </p>
            )}
            {model.error && <p className="text-sm text-destructive">Couldn't load the AI model: {model.error}</p>}
            {ready && !shown.length && !here && activeId === null && (
              <div className="rounded-lg border bg-card p-5">
                <p className="text-sm text-muted-foreground">
                  Ask about your money in plain words. The AI works out what to look for; the app adds up
                  your transactions itself, so the figures are exact.
                </p>
                <div className="mt-3 flex flex-wrap gap-2">
                  {EXAMPLES.map((ex) => (
                    <button key={ex} type="button" disabled={!canAsk} onClick={() => submit(ex)}
                      className="rounded-full border px-3 py-1.5 text-xs text-muted-foreground hover:bg-accent hover:text-foreground disabled:opacity-50">
                      {ex}
                    </button>
                  ))}
                </div>
              </div>
            )}
            {activeId !== null && messages.isPending && <p className="text-sm text-muted-foreground">Loading the chat…</p>}
            {shown.map((m) => (
              <AnswerCard key={m.id} message={m} feedbackBusy={feedback.isPending}
                onFeedback={(helpful, note) => feedback.mutate({ messageId: m.id, helpful, note })} />
            ))}
            {here && <LiveAnswer pending={here} elapsed={elapsed} />}
            {suggestions.length > 0 && (
              <div className="flex flex-wrap gap-2" aria-label="Ask next">
                {suggestions.map((s) => (
                  <button key={s} type="button" disabled={!canAsk} onClick={() => submit(s)}
                    className="rounded-full border px-3 py-1 text-xs text-muted-foreground hover:bg-accent hover:text-foreground disabled:opacity-50">
                    {s}
                  </button>
                ))}
              </div>
            )}
            <div ref={end} />
          </div>

          <div className="sticky bottom-0 -mx-1 border-t bg-background/95 px-1 py-3 backdrop-blur">
            {elsewhere && (
              <p className="mb-2 text-xs text-muted-foreground">
                Answering “{pending.question}” in {pending.threadId ? <Link className="underline" to={`/chat/${pending.threadId}`}>another chat</Link> : 'a new chat'}… you can ask here once it's done.
              </p>
            )}
            <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); submit(question); }}>
              <Input aria-label="Your question" value={question} onChange={(e) => setQuestion(e.target.value)} disabled={!ready}
                placeholder={model.loading ? 'Waiting for the AI model to load…' : 'e.g. how much did I spend on food last month?'} />
              <Button type="submit" disabled={!canAsk || !question.trim()} aria-label="Ask">
                {pending ? <Loader2 className="size-4 animate-spin" /> : <Send className="size-4" />}
              </Button>
            </form>
          </div>
        </section>
      </div>

      <AlertDialog open={deleting !== null} onOpenChange={(open) => { if (!open) { setDeleting(null); remove.reset(); } }}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Delete this chat?</AlertDialogTitle>
            <AlertDialogDescription>
              “{deleting?.title}” and its answers are deleted. Your transactions aren't touched.
            </AlertDialogDescription>
          </AlertDialogHeader>
          {remove.isError && <p className="text-sm text-destructive">Couldn't delete it: {(remove.error as Error).message}</p>}
          <AlertDialogFooter>
            <AlertDialogCancel>Keep it</AlertDialogCancel>
            <AlertDialogAction disabled={remove.isPending}
              onClick={(e) => { e.preventDefault(); if (deleting) remove.mutate(deleting.id); }}>
              {remove.isPending ? 'Deleting…' : 'Delete'}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  );
}
