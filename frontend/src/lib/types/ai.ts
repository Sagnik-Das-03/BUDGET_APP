/** The AI: insights, Ask, chat, training and search. */
export interface Insight {
  insight: string;
  range: string;
}

export interface AskRow {
  date: string;
  description: string;
  amount: number;
  transaction_type: string;
  category: string;
}

export interface AskResponse {
  answer: string;
  amount: number | null;
  count: number | null;
  category: string | null;
  transaction_type: string | null;
  range: string;
  thread_id: number | null;
  duration_sec: number | null;
  rows: AskRow[];
  message_id: number | null;
  confidence: 'high' | 'medium' | 'low';
  confidence_reasons: string[];
}

/** What was found, before the answer is written: the figures and rows show
 * straight away. `plain` is the answer in one plain sentence. */
export type AskFound = Omit<AskResponse, 'answer' | 'thread_id' | 'duration_sec' | 'message_id'> & {
  plain: string;
  aggregation?: 'sum' | 'count' | 'avg' | 'breakdown' | 'by_month' | 'by_shop' | 'biggest' | 'compare' | 'share' | 'budget' | 'goal' | 'bills';
  /** What the headline figure is ("Zomato, the top shop", "December 2026, up 12% on November 2026"). */
  lead?: string | null;
  /** What the question was read as, in a few words ("Spending", "Food", "last month", "total"). */
  chips?: string[];
  /** The figure spread out: by day or month over the range, by category or shop, or the two periods compared. */
  chart?: { by: 'day' | 'month' | 'category' | 'shop' | 'period'; points: { key: string; value: number }[] } | null;
  /** The exact search, with real dates: opens the same rows on the Transactions page. */
  search?: null | { from: string | null; to: string | null; categories: string[]; exclude_categories: string[];
    transaction_type: string | null; keyword: string; amount_min?: number | null; amount_max?: number | null };
};

/** What is kept with an answer for its card: what was found, without the rows. */
export type AskCard = Omit<AskFound, 'rows'>;

/** One line of /api/llm/ask/stream, in the order they come. `seconds`: how long that step took. */
export type AskStep =
  | { step: 'understanding' }
  | { step: 'understood'; chips: string[]; seconds: number }
  | ({ step: 'found'; seconds: number } & AskFound)
  | { step: 'writing' }
  | { step: 'text'; text: string }
  | ({ step: 'done' } & AskResponse);

export interface ChatThread {
  id: number;
  title: string;
  updated_at: string;
}

export interface ChatMessage {
  id: number;
  question: string;
  answer: string;
  duration_sec: number | null;
  feedback: 'up' | 'down' | null;
  created_at: string;
  /** The answer's card; null for answers from before cards were kept. */
  found?: AskCard | null;
}

/** What another profile did with shared rules: words it lacked were added,
 *  words it knew kept their meaning, a category it lacks was skipped. */
export interface RulesTaken {
  added: number;
  kept: number;
  skipped: { words: string; category: string }[];
}

export interface LlmStatus {
  available: boolean;
  reason: string | null;
  models: Record<string, string>;
}

export interface TrainingWord {
  text: string;
  key: string;
  /** The category it was written for. */
  group: string;
  meant: string;
  /** What the model said when asked again, if something else. */
  other?: string | null;
  state: 'written' | 'checking' | 'known' | 'learned' | 'unsure' | 'answered';
  answer: string | null;
}

export interface TrainingState {
  running: boolean;
  /** The server's clock, in seconds, like answer_by. */
  now: number;
  elsewhere?: boolean;
  round?: number;
  rounds?: number;
  step?: 'write' | 'check' | 'weigh' | 'ask' | null;
  words?: TrainingWord[];
  log?: { at: number; text: string; good: boolean | null }[];
  answer_by?: number | null;
  error?: string | null;
}

export interface AiRule {
  id: number;
  phrase: string;
  category: string;
  color: string;
  weight: number;
  used: boolean;
  said: boolean | null;
  uses: number;
  /** For and against. */
  model: [number, number];
  transactions: [number, number];
}

export interface Training {
  state: TrainingState;
  categories: string[];
  rules: AiRule[];
  rounds: { id: number; at: string; words: number; before: number; after: number; seconds: number }[];
}

export interface SearchParseResult {
  date_from: string | null;
  date_to: string | null;
  amount_min: number | null;
  amount_max: number | null;
  used_model: boolean;
  /** Spelling slips: "zomto" was read as "zomato". */
  read_as: Record<string, string>;
  category: string[];
  category_exclude: boolean;
  account: string[];
  account_exclude: boolean;
  type: string;
  search: string;
}
