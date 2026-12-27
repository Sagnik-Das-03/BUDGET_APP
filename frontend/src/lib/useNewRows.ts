import { useRef, useState } from 'react';
import { api } from './api';
import { emptyRow, type NewRow } from './transactionRows';
import type { FrequentEntry, RecurringIncomeSuggestion } from './types';

const blank = (r: NewRow) => !r.description.trim() && !parseFloat(r.amount);

/** The rows being typed in on the Transactions page, before they are saved. */
export function useNewRows() {
  const [rows, setRows] = useState<NewRow[]>([emptyRow()]);
  const valid = rows.filter((r) => r.description.trim() && r.category && parseFloat(r.amount) > 0);

  function update(id: number, patch: Partial<NewRow>) {
    setRows((all) => all.map((r) => (r.id === id ? { ...r, ...patch } : r)));
  }
  function add() {
    setRows((all) => [...all, emptyRow()]);
  }
  function remove(id: number) {
    setRows((all) => (all.length > 1 ? all.filter((r) => r.id !== id) : all));
  }
  function reset() {
    setRows([emptyRow()]);
  }
  /** Into the first blank row, or a new one. */
  function put(row: NewRow) {
    setRows((all) => {
      const at = all.findIndex(blank);
      return at >= 0 ? all.map((r, i) => (i === at ? row : r)) : [...all, row];
    });
  }

  function addRecurringIncome(s: RecurringIncomeSuggestion) {
    const row: NewRow = {
      ...emptyRow(), description: s.description, amount: String(s.amount),
      transaction_type: 'Income', category: s.category, account: s.account,
      categoryTouched: true, amountTouched: true,
    };
    // A blank first row (nobody's typed into it yet) is replaced rather
    // than appended to, so clicking the suggestion right after opening the
    // page doesn't leave a pointless empty row sitting above it.
    setRows((all) => (all.length === 1 && !all[0].description && !all[0].amount ? [row] : [...all, row]));
  }

  /** Favourites: one click fills a row the way it's usually entered, dated today. */
  function addFavourite(f: FrequentEntry) {
    put({
      ...emptyRow(), description: f.description, amount: String(f.amount), transaction_type: f.transaction_type,
      category: f.category, account: f.account, categoryTouched: true, amountTouched: true,
    });
  }

  const suggestTimers = useRef<Map<number, ReturnType<typeof setTimeout>>>(new Map());

  function describe(rowId: number, value: string) {
    update(rowId, { description: value, suggestion: undefined, suggestionDurationSec: undefined });
    const existing = suggestTimers.current.get(rowId);
    if (existing) clearTimeout(existing);
    if (value.trim().length < 2) return;
    suggestTimers.current.set(rowId, setTimeout(async () => {
      try {
        const rowDate = rows.find((r) => r.id === rowId)?.date;
        const autocompleteStart = Date.now();
        const [{ suggestion }, { category: suggestedCategory, amount: suggestedAmount }] = await Promise.all([
          api.autocomplete(value, rowDate),
          api.categorize(value),
        ]);
        const suggestionDurationSec = (Date.now() - autocompleteStart) / 1000;
        if (suggestion) update(rowId, { suggestion, suggestionDurationSec });
        // Never override a category/amount the user already touched -
        // suggestedAmount only ever comes from a recurring-transaction rule
        // where every past occurrence charged the exact same amount (e.g.
        // rent, a subscription), never from the LLM, so it's safe to
        // prefill rather than just hint at.
        setRows((all) => all.map((r) => {
          if (r.id !== rowId) return r;
          const next = { ...r };
          if (!r.categoryTouched && !r.category && suggestedCategory) next.category = suggestedCategory;
          if (!r.amountTouched && !r.amount && suggestedAmount != null) next.amount = String(suggestedAmount);
          return next;
        }));
      } catch {
        // Local AI features are optional - fail silently if unavailable.
      }
    }, 400));
  }

  function acceptSuggestion(rowId: number, suggestion: string) {
    update(rowId, { description: suggestion, suggestion: undefined });
  }

  /** The category the model chose for a row Quick add filled, unless one was picked meanwhile. */
  function categoryFound(rowId: number, found: string) {
    setRows((all) => all.map((r) => (r.id === rowId
      ? { ...r, categoryThinking: false, category: r.category || r.categoryTouched ? r.category : found } : r)));
  }

  return { rows, valid, update, add, remove, reset, put, addRecurringIncome, addFavourite, describe, acceptSuggestion, categoryFound };
}

export type NewRows = ReturnType<typeof useNewRows>;
