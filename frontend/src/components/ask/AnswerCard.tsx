import { useState } from 'react';
import { Link } from 'react-router-dom';
import { Check, Circle, ExternalLink, Loader2, ThumbsDown, ThumbsUp } from 'lucide-react';
import type { AskCard } from '@/lib/types';
import type { Pending, StoredMessage } from '@/lib/useAskChat';
import { transactionsLink } from '@/lib/askLink';
import { fmtMoney } from '@/lib/format';
import { cn } from '@/lib/utils';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { FoundChart } from './FoundChart';
import { FoundRows } from './FoundRows';

const CONFIDENCE_STYLE: Record<'high' | 'medium' | 'low', string> = {
  high: 'text-muted-foreground',
  medium: 'text-amber-700 dark:text-amber-500',
  low: 'text-destructive',
};

function Chips({ chips }: { chips?: string[] }) {
  if (!chips?.length) return null;
  return (
    <ul className="flex flex-wrap gap-1" aria-label="What it looked for">
      {chips.map((c) => <li key={c} className="rounded-full border bg-background px-2 py-0.5 text-xs text-muted-foreground">{c}</li>)}
    </ul>
  );
}

/** The figure, big: what the question asked for. */
function Headline({ card }: { card: AskCard }) {
  let figure: string, under: string | null = null;
  if (card.aggregation === 'count') {
    figure = String(card.count ?? 0);
    under = card.count === 1 ? 'transaction' : 'transactions';
  } else if (card.aggregation === 'breakdown' && !card.lead) {  // kept before leads were
    if (!card.category) return null;
    figure = fmtMoney(card.amount);
    under = `${card.category}, the top category`;
  } else if (card.lead !== undefined && card.aggregation !== 'sum' && card.aggregation !== 'avg') {
    if (!card.lead) return null;  // nothing found
    figure = fmtMoney(card.amount);
    under = card.lead;
  } else {
    figure = fmtMoney(card.amount ?? 0);
    under = card.aggregation === 'avg' ? 'on average' : null;
  }
  return (
    <p className="flex items-baseline gap-2">
      <span className="text-2xl font-semibold tabular-nums">{figure}</span>
      {under && <span className="text-sm text-muted-foreground">{under}</span>}
    </p>
  );
}

function Found({ card, rows }: { card: AskCard; rows?: StoredMessage['rows'] }) {
  return (
    <>
      <Headline card={card} />
      <FoundChart card={card} />
      {!!rows?.length && <FoundRows rows={rows} />}
      {card.search && (
        <Link to={transactionsLink(card.search)} className="mt-2 inline-flex items-center gap-1 text-xs text-muted-foreground underline-offset-2 hover:text-foreground hover:underline">
          <ExternalLink className="size-3" /> Open these in Transactions
        </Link>
      )}
    </>
  );
}

function Question({ text }: { text: string }) {
  return <div className="max-w-[85%] self-end rounded-lg bg-primary px-3.5 py-2 text-sm text-primary-foreground">{text}</div>;
}

/** A finished answer: the figure, the AI's wording, a chart of what was found, its rows. */
export function AnswerCard({ message, onFeedback, feedbackBusy }: {
  message: StoredMessage;
  onFeedback: (helpful: boolean, note?: string) => void;
  feedbackBusy: boolean;
}) {
  const [correcting, setCorrecting] = useState(false);
  const [note, setNote] = useState('');
  const card = message.found;
  const sendNote = () => { onFeedback(false, note.trim() || undefined); setCorrecting(false); };
  return (
    <article className="flex flex-col gap-1.5">
      <Question text={message.question} />
      <div className={cn('flex max-w-[95%] flex-col gap-2 self-start rounded-lg border bg-card px-4 py-3 text-sm shadow-xs',
        message.error && 'border-destructive/40 text-destructive')}>
        {card && <Chips chips={card.chips} />}
        {card && <Found card={card} rows={message.rows} />}
        <p className={cn(card && 'border-t pt-2')}>{message.answer}</p>
        {!message.error && (
          <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted-foreground">
            {message.duration_sec != null && <span>Answered in {message.duration_sec.toFixed(1)} s</span>}
            {message.confidence && (
              <span className={cn('capitalize', CONFIDENCE_STYLE[message.confidence])}
                title={message.confidence_reasons?.length ? message.confidence_reasons.join('; ') : 'No issues found with this answer'}>
                · {message.confidence} confidence
              </span>
            )}
            <span className="ml-auto flex items-center gap-0.5">
              <button type="button" aria-label="Helpful" disabled={feedbackBusy} onClick={() => onFeedback(true)}
                className={cn('rounded p-1 hover:bg-accent', message.feedback === 'up' && 'text-primary')}>
                <ThumbsUp className="size-3.5" />
              </button>
              <button type="button" aria-label="Not helpful" disabled={feedbackBusy} onClick={() => { setCorrecting(true); setNote(''); }}
                className={cn('rounded p-1 hover:bg-accent', message.feedback === 'down' && 'text-destructive')}>
                <ThumbsDown className="size-3.5" />
              </button>
            </span>
          </div>
        )}
        {correcting && (
          <div className="flex gap-1.5">
            <Input className="h-7 text-xs" autoFocus placeholder="What was wrong? (optional, helps it not repeat the mistake)"
              value={note} onChange={(e) => setNote(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter') sendNote(); }} />
            <Button size="sm" variant="outline" className="h-7 px-2 text-xs" onClick={sendNote}>Send</Button>
          </div>
        )}
      </div>
    </article>
  );
}

const STEPS: { key: 'understood' | 'found' | 'writing'; label: string }[] = [
  { key: 'understood', label: 'Understanding your question' },
  { key: 'found', label: 'Looking it up' },
  { key: 'writing', label: 'Writing the answer' },
];
const ORDER = ['understanding', 'understood', 'found', 'writing', 'text'];

/** The question being answered: each step as it goes, with its time, what it
 * is looking for as soon as it knows, the figures when found, then the words. */
export function LiveAnswer({ pending, elapsed }: { pending: Pending; elapsed: number }) {
  const at = ORDER.indexOf(pending.step);
  const stepState = (i: number) => (at > i ? 'done' : at === i ? 'now' : 'later');
  return (
    <article className="flex flex-col gap-1.5">
      <Question text={pending.question} />
      <div className="flex max-w-[95%] flex-col gap-2 self-start rounded-lg border bg-card px-4 py-3 text-sm shadow-xs" aria-live="polite">
        <ol className="flex flex-col gap-1 text-xs" aria-label="Progress">
          {STEPS.map((s, i) => {
            const state = stepState(i);
            const seconds = s.key === 'writing' ? undefined : pending.seconds[s.key];
            return (
              <li key={s.key} className={cn('flex items-center gap-1.5', state === 'later' ? 'text-muted-foreground/60' : state === 'now' ? 'text-foreground' : 'text-muted-foreground')}>
                {state === 'done' ? <Check className="size-3.5 text-primary" /> : state === 'now' ? <Loader2 className="size-3.5 animate-spin" /> : <Circle className="size-3.5" />}
                <span>{s.label}{state === 'now' ? '…' : ''}</span>
                {seconds !== undefined && <span className="tabular-nums">· {seconds.toFixed(1)} s</span>}
              </li>
            );
          })}
        </ol>
        <Chips chips={pending.chips} />
        {pending.found && <Found card={pending.found} rows={pending.found.rows} />}
        {(pending.text || pending.found) && (
          <p className={cn('border-t pt-2', !pending.text && 'text-muted-foreground')}>{pending.text || pending.found?.plain}</p>
        )}
        <p className="text-xs tabular-nums text-muted-foreground">{elapsed} s so far</p>
      </div>
    </article>
  );
}
