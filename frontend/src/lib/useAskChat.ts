import { createContext, useContext } from 'react';
import type { AskFound, AskRow, ChatMessage } from './types';

/** A saved answer, and the rows found for it while this app has been open
 * (a chat opened again has its card, not its rows: they open on the
 * Transactions page). */
export type StoredMessage = ChatMessage & {
  rows?: AskRow[]; confidence?: 'high' | 'medium' | 'low'; confidence_reasons?: string[]; error?: boolean;
};

/** The question being answered, as far as it has got. */
export interface Pending {
  /** The chat it was asked in: its id, or the new chat's key (Chat page, `draft`). */
  threadId: number | null;
  draft: string | null;
  question: string;
  step: 'understanding' | 'understood' | 'found' | 'writing' | 'text';
  chips?: string[];
  found?: AskFound;
  text: string;
  /** How long each step took, as they finish. */
  seconds: { understood?: number; found?: number };
}

/** A question asked in a new chat, answered: its chat now has an id. */
export interface Landed { draft: string; threadId: number }

export interface AskChat {
  pending: Pending | null;
  elapsed: number;
  landed: Landed | null;
  /** The new chat's failed question, until it is asked again (a new chat has nowhere to keep it). */
  draftErrors: Record<string, StoredMessage[]>;
  ask: (question: string, threadId: number | null, draft: string | null) => void;
  model: { loading: boolean; loadSeconds: number; error: string | null };
}

/** The card kept with a finished answer: what was found, without its rows. */
export const AskChatContext = createContext<AskChat | null>(null);

export function useAskChat(): AskChat {
  const value = useContext(AskChatContext);
  if (!value) throw new Error('useAskChat outside AskChatProvider');
  return value;
}
