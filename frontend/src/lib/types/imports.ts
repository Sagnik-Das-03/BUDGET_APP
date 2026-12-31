/** Importing a bank file: the preview, the draft, the result. */
export interface ImportRowPreview {
  row_key: string;
  date: string;
  description: string;
  /** The bank's narration shortened for lists; "" when it can't be (app/core/descriptions.py). */
  short_description?: string;
  amount: number;
  transaction_type: 'Income' | 'Expense';
  category_guess: string;
  is_duplicate: boolean;
  duplicate_of: string | null;
  /** Why this row starts unticked though it's no duplicate, e.g. "UPI Lite top-up"; "" otherwise. */
  leave_out?: string;
}

export interface ImportPreviewResult {
  rows: ImportRowPreview[];
  skipped_rows: number;
  detected_columns: Record<string, number>;
  /** Which kind of statement (a bank's PDF, or a CSV's headings), to remember its account. */
  kind: string;
  /** The account the last statement of this kind went into. */
  account: string | null;
}

export interface ImportRowIn {
  date: string;
  description: string;
  amount: number;
  transaction_type: 'Income' | 'Expense';
  category: string;
  account: string;
}

export interface ImportCommitResult {
  created_count: number;
  transaction_ids: string[];
}

/** One row of the import being reviewed, as kept in the profile. */
export interface ImportDraftRow {
  row: ImportRowPreview;
  selected: boolean;
  category: string;
  /** The AI may still change its category. */
  guessing: boolean;
}

/** The profile's import being reviewed (backend/app/imports/drafts.py). */
export interface ImportDraft {
  id: number;
  file_name: string;
  kind: string;
  account: string | null;
  /** Where the last statement of this kind went. */
  remembered: string | null;
  skipped_rows: number;
  total_rows: number;
  created_at: string;
  /** Rows still waiting for the AI's category. */
  guessing: number;
  rows: ImportDraftRow[];
  /** Transactions the last page added, which Undo takes back. */
  can_undo: number;
}
