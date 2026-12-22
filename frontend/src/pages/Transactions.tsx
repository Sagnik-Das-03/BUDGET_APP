import { keepPreviousData, useMutation, useQueries, useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect, useMemo, useRef, useState } from 'react';
import {
  ArrowDown, ArrowLeftRight, ArrowUp, ArrowUpDown, ChevronDown, ChevronLeft, ChevronRight, Lock, Pencil, Plus, Search, Sparkles,
  Trash2, Unlock, X,
} from 'lucide-react';
import { useSearchParams } from 'react-router-dom';
import { api } from '../lib/api';
import { monthSpan, yearBounds } from '../lib/dates';
import { fmtMoney, fmtMoneyExact } from '../lib/format';
import { useLocalStorage } from '../lib/useLocalStorage';
import { useConfirmDialog } from '../lib/useConfirmDialog';
import { useUndo } from '../lib/undo';
import type { Category, RecurringIncomeSuggestion, SavedView, Transaction, ViewFilters } from '../lib/types';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Card } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import { Checkbox } from '@/components/ui/checkbox';
import { Switch } from '@/components/ui/switch';
import { Label } from '@/components/ui/label';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from '@/components/ui/collapsible';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { MultiSelectFilter } from '@/components/MultiSelectFilter';
import { AmountFilter, type AmountRange } from '@/components/AmountFilter';
import { WhenFilter, describeWhen } from '@/components/WhenFilter';
import type { Period } from '@/components/SpendingMap';
import { SaveViewPopover } from '@/components/SaveViewPopover';
import { ModelBadge } from '@/components/ModelBadge';
import { TransferDialog } from '@/components/TransferDialog';
import { useCapabilities } from '@/lib/useCapabilities';


const SYNC_VARIANT: Record<string, 'default' | 'secondary' | 'destructive' | 'outline'> = {
  synced: 'default', pending: 'secondary', conflict: 'destructive', error: 'destructive',
};

const ANY = '__any__';
const PAGE_SIZE_OPTIONS = [25, 50, 100];

let nextRowId = 1;
interface NewRow {
  id: number;
  date: string;
  description: string;
  amount: string;
  transaction_type: string;
  category: string;
  account: string;
  suggestion?: string;
  suggestionDurationSec?: number;
  categoryTouched?: boolean;
  amountTouched?: boolean;
  /** Quick add didn't know the words, so the model is asked meanwhile. */
  categoryThinking?: boolean;
}
function emptyRow(): NewRow {
  return {
    id: nextRowId++, date: new Date().toISOString().slice(0, 10), description: '', amount: '',
    transaction_type: 'Expense', category: '', account: '',  // blank = the default account (server decides)
  };
}

interface EditDraft {
  date: string;
  description: string;
  amount: string;
  transaction_type: string;
  category: string;
  account: string;
}
function toUpdate(draft: EditDraft) {
  return {
    date: draft.date, description: draft.description, amount: parseFloat(draft.amount),
    transaction_type: draft.transaction_type, category: draft.category, account: draft.account || null,
  };
}

function draftFromTransaction(t: Transaction): EditDraft {
  return {
    date: t.date, description: t.description, amount: String(t.amount),
    transaction_type: t.transaction_type, category: t.category, account: t.account,
  };
}

function buildQueryParams(f: ViewFilters) {
  return {
    year: f.year || undefined, month: f.month || undefined,
    category: f.category.length ? f.category : undefined, category_exclude: f.categoryExclude,
    account: f.account.length ? f.account : undefined, account_exclude: f.accountExclude,
    type: f.type || undefined, search: f.search || undefined,
    amount_min: f.amountMin || undefined, amount_max: f.amountMax || undefined,
  };
}

// Same split as the dashboard: a category in the Investments group (SIP, FD,
// RD, ...) is Investments; any other category whose group isn't spending
// (Savings, or a custom set-aside group) is Savings. Categories in a spending
// group, or not loaded yet, count as expenses.
function computeTotals(rows: Transaction[], cats: Map<string, Category>, investmentGroupId: number | undefined) {
  let income = 0;
  let expenses = 0;
  let savings = 0;
  let investments = 0;
  let movedIn = 0;
  let movedOut = 0;
  for (const t of rows) {
    const c = cats.get(t.category);
    if (c?.is_transfer) {  // money moved between your own profiles: its own line
      if (t.transaction_type === 'Income') movedIn += t.amount; else movedOut += t.amount;
      continue;
    }
    if (t.transaction_type === 'Income') income += t.amount;
    else if (c && !c.counts_as_expense && c.group_id === investmentGroupId) investments += t.amount;
    else if (c && !c.counts_as_expense) savings += t.amount;
    else expenses += t.amount;
  }
  return { count: rows.length, income, expenses, savings, investments, movedIn, movedOut, net: income - expenses - savings - investments};
}

const _now = new Date();
// Plain, non-zero-padded strings - matching what the Year input / month
// <Select> already produce (see MONTHS.map's value={String(i + 1)} below),
// not lib/dates.ts's thisMonthValue() "YYYY-MM" format.
const CURRENT_YEAR = String(_now.getFullYear());
const CURRENT_MONTH = String(_now.getMonth() + 1);

function SortButton({ label, dir, onClick }: { label: string; dir: 'asc' | 'desc' | null; onClick: () => void }) {
  const Arrow = dir === 'asc' ? ArrowUp : dir === 'desc' ? ArrowDown : ArrowUpDown;
  return (
    <button type="button" title={`Sort by ${label.toLowerCase()}`} className="inline-flex items-center gap-1 hover:text-foreground" onClick={onClick}>
      {label} <Arrow className={dir ? 'size-3' : 'size-3 opacity-40'} aria-hidden />
    </button>
  );
}

export function Transactions() {
  const { readOnly, has } = useCapabilities();
  const queryClient = useQueryClient();
  const { confirm, dialog: confirmDialog } = useConfirmDialog();
  // Defaults to the current month (not all-time) - with potentially years of
  // history, loading everything by default is slow and rarely what you want
  // to see first. "Clear" (below) still resets to all-time, same as before.
  const [year, setYear] = useState(CURRENT_YEAR);
  const [month, setMonth] = useState(CURRENT_MONTH);
  const [category, setCategory] = useState<string[]>([]);
  const [categoryExclude, setCategoryExclude] = useState(false);
  const [account, setAccount] = useState<string[]>([]);
  const [accountExclude, setAccountExclude] = useState(false);
  const [type, setType] = useState('');
  const [search, setSearch] = useState('');
  const [amount, setAmount] = useState<AmountRange>({ min: '', max: '' });
  // One day, or from one to another, instead of a year and month.
  const [dates, setDates] = useState({ from: '', to: '' });
  const filters = useMemo(() => ({
    ...buildQueryParams({ year, month, category, categoryExclude, account, accountExclude, type, search, amountMin: amount.min, amountMax: amount.max }),
    date_from: dates.from || undefined, date_to: dates.to || undefined,
  }), [year, month, category, categoryExclude, account, accountExclude, type, search, amount, dates]);
  // A moment later, not on every key.
  const [appliedFilters, setAppliedFilters] = useState(filters);
  useEffect(() => {
    const timer = setTimeout(() => setAppliedFilters(filters), 250);
    return () => clearTimeout(timer);
  }, [filters]);
  useEffect(() => {
    setSelected(new Set());
    setPage(1);
  }, [appliedFilters]);
  const [showAddForm, setShowAddForm] = useState(false);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [newRows, setNewRows] = useState<NewRow[]>([emptyRow()]);
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useLocalStorage('budget_tracker.transactionsPageSize', 50);
  const [dateSortDir, setDateSortDir] = useLocalStorage<'asc' | 'desc'>('budget_tracker.transactionsDateSort', 'desc');
  // Not remembered: the page opens by date.
  const [amountSortDir, setAmountSortDir] = useState<'asc' | 'desc' | null>(null);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editDraft, setEditDraft] = useState<EditDraft | null>(null);
  const [quickAddText, setQuickAddText] = useState('');
  // Not gated on !readOnly - applying/comparing a saved view is read-only
  // too (only creating/deleting one is desktop-only, gated further below).
  const savedViewsQuery = useQuery({ queryKey: ['savedViews'], queryFn: () => api.listSavedViews() });
  const savedViews = savedViewsQuery.data ?? [];
  const [compareIds, setCompareIds] = useState<Set<number>>(new Set());

  // One-time migration: saved views used to live only in this browser's
  // localStorage, so a different browser/device (or the backend, e.g. Ask
  // referencing a view by name) never saw them. If the backend has none yet
  // but the old localStorage key does, copy them over once and stop touching
  // that key again - it's left in place (not cleared) purely as a harmless
  // backup, since deleting a user's data as a side effect of a migration is
  // not a risk worth taking for a few bytes of localStorage.
  const migratedLegacyViews = useRef(false);
  useEffect(() => {
    if (readOnly || migratedLegacyViews.current || !savedViewsQuery.isSuccess || savedViewsQuery.data.length > 0) return;
    migratedLegacyViews.current = true;
    try {
      const raw = localStorage.getItem('budget_tracker.savedViews');
      const legacy: { name: string; filters: ViewFilters }[] = raw ? JSON.parse(raw) : [];
      if (legacy.length) {
        Promise.all(legacy.map((v) => api.createSavedView(v.name, v.filters))).then(() =>
          queryClient.invalidateQueries({ queryKey: ['savedViews'] }),
        );
      }
    } catch {
      // malformed/missing legacy data - nothing to migrate
    }
  }, [savedViewsQuery.isSuccess, savedViewsQuery.data, queryClient]);
  // Per-device, not a server setting - a lightweight "don't let me fat-finger
  // an edit" guard, not an access-control mechanism (the API itself is
  // unaffected either way).
  const [editsLocked, setEditsLocked] = useLocalStorage('budget_tracker.transactionsEditsLocked', false);

  const categories = useQuery({ queryKey: ['categories'], queryFn: api.listCategories });
  const accounts = useQuery({ queryKey: ['accounts'], queryFn: api.listAccounts });
  // Shown as the placeholder of a blank Account field - that's where the row goes.
  const defaultAccountName = accounts.data?.find((a) => a.is_default)?.name;
  const transactions = useQuery({
    queryKey: ['transactions', appliedFilters],
    queryFn: () => api.listTransactions(appliedFilters),
    placeholderData: keepPreviousData,
  });

  // A fixed-amount income (salary, say) recurring 3+ months that hasn't
  // shown up yet THIS month - naturally stops appearing once you've
  // actually added it, no separate "dismiss" state needed. Read-only hosts
  // (Android) never show it since they have no add-transaction form at all.
  const recurringIncome = useQuery({
    queryKey: ['recurringIncome'],
    queryFn: () => api.recurringIncome(),
    enabled: !readOnly,
  });
  const [recurringOpen, setRecurringOpen] = useLocalStorage('transactions.recurringIncomeOpen', true);

  // Pairing two sides of one transfer; "Not a transfer" undoes both.
  const canPair = has('transfers') && !readOnly;
  const [pairing, setPairing] = useState<Transaction | null>(null);
  const unpair = useMutation({
    mutationFn: (id: string) => api.unmarkTransfer(id),
    onSuccess: (other, id) => {
      queryClient.invalidateQueries();
      offerUndo(`Not a transfer with ${other.other_profile} any more`, () => api.markTransfer({
        transaction_id: id, other_profile: other.other_profile,
        // A side the pairing had added went to the Trash: a fresh one is added.
        ...(other.made ? { create: true } : { other_transaction_id: other.other_transaction_id }),
      }).then(() => queryClient.invalidateQueries()));
    },
  });

  // Every change here can be taken back for a few seconds from the note at
  // the bottom; deleted rows also wait in the Trash.
  const offerUndo = useUndo();
  const refresh = () => queryClient.invalidateQueries();
  const deleteTxn = useMutation({
    mutationFn: (t: Transaction) => api.deleteTransaction(t.transaction_id),
    onSuccess: (_r, t) => {
      refresh();
      offerUndo(`Deleted "${t.description}"`, () => api.restoreTransaction(t.transaction_id).then(refresh));
    },
  });

  const bulkDelete = useMutation({
    mutationFn: (ids: string[]) => api.bulkDeleteTransactions(ids),
    onSuccess: (_r, ids) => {
      setSelected(new Set());
      refresh();
      offerUndo(`Deleted ${ids.length} transaction${ids.length === 1 ? '' : 's'}`, () => api.bulkRestoreTransactions(ids).then(refresh));
    },
  });

  const [editing, setEditing] = useState<Transaction | null>(null);  // as it was, for Undo
  const updateTxn = useMutation({
    mutationFn: ({ id, draft }: { id: string; draft: EditDraft }) => api.updateTransaction(id, toUpdate(draft)),
    onSuccess: (_r, { id }) => {
      const before = editing;
      setEditingId(null);
      setEditDraft(null);
      refresh();
      if (before) offerUndo(`Changed "${before.description}"`, () => api.updateTransaction(id, toUpdate(draftFromTransaction(before))).then(refresh));
    },
  });

  function startEdit(t: Transaction) {
    setEditing(t);
    setEditingId(t.transaction_id);
    setEditDraft(draftFromTransaction(t));
  }
  function cancelEdit() {
    setEditingId(null);
    setEditDraft(null);
  }
  function saveEdit() {
    if (!editingId || !editDraft) return;
    updateTxn.mutate({ id: editingId, draft: editDraft });
  }
  const editValid = !!editDraft && editDraft.description.trim() && editDraft.category && parseFloat(editDraft.amount) > 0;

  function toggleRow(id: string, checked: boolean) {
    setSelected((prev) => {
      const next = new Set(prev);
      if (checked) next.add(id); else next.delete(id);
      return next;
    });
  }

  // "Select all" only touches the current page - selections on other pages
  // (from paging through and checking a few there too) are left alone.
  function toggleAll(checked: boolean) {
    setSelected((prev) => {
      const next = new Set(prev);
      for (const t of pagedRows) {
        if (checked) next.add(t.transaction_id); else next.delete(t.transaction_id);
      }
      return next;
    });
  }

  const categoryByName = useMemo(
    () => new Map((categories.data ?? []).map((c) => [c.name, c] as const)),
    [categories.data],
  );
  const categoryGroups = useQuery({ queryKey: ['categoryGroups'], queryFn: api.listCategoryGroups });
  const investmentGroupId = categoryGroups.data?.find((g) => g.key === 'investment')?.id;
  const filteredTotals = useMemo(
    () => computeTotals(transactions.data ?? [], categoryByName, investmentGroupId),
    [transactions.data, categoryByName, investmentGroupId],
  );

  const sortedTransactions = useMemo(() => {
    const rows = [...(transactions.data ?? [])];
    rows.sort((a, b) => {
      if (amountSortDir && a.amount !== b.amount) return amountSortDir === 'asc' ? a.amount - b.amount : b.amount - a.amount;
      const cmp = a.date.localeCompare(b.date) || a.transaction_id.localeCompare(b.transaction_id);
      return dateSortDir === 'asc' ? cmp : -cmp;
    });
    return rows;
  }, [transactions.data, dateSortDir, amountSortDir]);

  const totalPages = Math.max(1, Math.ceil((sortedTransactions.length) / pageSize));
  const currentPage = Math.min(page, totalPages);
  const pagedRows = sortedTransactions.slice((currentPage - 1) * pageSize, currentPage * pageSize);
  const allVisibleSelected = !!pagedRows.length && pagedRows.every((t) => selected.has(t.transaction_id));

  const validRows = newRows.filter((r) => r.description.trim() && r.category && parseFloat(r.amount) > 0);

  function updateRow(id: number, patch: Partial<NewRow>) {
    setNewRows((rows) => rows.map((r) => (r.id === id ? { ...r, ...patch } : r)));
  }
  const dismissRecurringIncome = useMutation({
    mutationFn: (amount: number) => api.dismissRecurringIncome(amount),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['recurringIncome'] }),
  });
  function addRecurringIncomeRow(s: RecurringIncomeSuggestion) {
    setShowAddForm(true);
    const row: NewRow = {
      ...emptyRow(), description: s.description, amount: String(s.amount),
      transaction_type: 'Income', category: s.category, account: s.account,
      categoryTouched: true, amountTouched: true,
    };
    // A blank first row (nobody's typed into it yet) is replaced rather
    // than appended to, so clicking the suggestion right after opening the
    // page doesn't leave a pointless empty row sitting above it.
    setNewRows((rows) => (rows.length === 1 && !rows[0].description && !rows[0].amount ? [row] : [...rows, row]));
  }
  function addRow() {
    setNewRows((rows) => [...rows, emptyRow()]);
  }
  function removeRow(id: number) {
    setNewRows((rows) => (rows.length > 1 ? rows.filter((r) => r.id !== id) : rows));
  }

  const suggestTimers = useRef<Map<number, ReturnType<typeof setTimeout>>>(new Map());

  function onDescriptionChange(rowId: number, value: string) {
    updateRow(rowId, { description: value, suggestion: undefined, suggestionDurationSec: undefined });
    const existing = suggestTimers.current.get(rowId);
    if (existing) clearTimeout(existing);
    if (value.trim().length < 2) return;
    suggestTimers.current.set(rowId, setTimeout(async () => {
      try {
        const rowDate = newRows.find((r) => r.id === rowId)?.date;
        const autocompleteStart = Date.now();
        const [{ suggestion }, { category: suggestedCategory, amount: suggestedAmount }] = await Promise.all([
          api.autocomplete(value, rowDate),
          api.categorize(value),
        ]);
        const suggestionDurationSec = (Date.now() - autocompleteStart) / 1000;
        if (suggestion) updateRow(rowId, { suggestion, suggestionDurationSec });
        // Never override a category/amount the user already touched -
        // suggestedAmount only ever comes from a recurring-transaction rule
        // where every past occurrence charged the exact same amount (e.g.
        // rent, a subscription), never from the LLM, so it's safe to
        // prefill rather than just hint at.
        setNewRows((rows) => rows.map((r) => {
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
    updateRow(rowId, { description: suggestion, suggestion: undefined });
  }

  const bulkCreateTxn = useMutation({
    mutationFn: () => api.bulkCreateTransactions(validRows.map((r) => ({
      date: r.date, description: r.description, amount: parseFloat(r.amount),
      transaction_type: r.transaction_type, category: r.category, account: r.account || null,
    }))),
    onSuccess: () => {
      setShowAddForm(false);
      setNewRows([emptyRow()]);
      queryClient.invalidateQueries({ queryKey: ['transactions'] });
      queryClient.invalidateQueries({ queryKey: ['recurringIncome'] });
    },
  });

  function currentFiltersSnapshot(): ViewFilters {
    return { year, month, category, categoryExclude, account, accountExclude, type, search, amountMin: amount.min, amountMax: amount.max };
  }

  /** Shows this time: as a year or a month where it is one, so that the fields say so. */
  function showPeriod({ date_from, date_to }: Period) {
    const whole = yearBounds(date_from.slice(0, 4));
    const inMonth = monthSpan(date_from.slice(0, 7));
    const isYear = date_from === whole.date_from && date_to === whole.date_to;
    const isMonth = date_from === inMonth.date_from && date_to === inMonth.date_to;
    setYear(isYear || isMonth ? date_from.slice(0, 4) : '');
    setMonth(isMonth ? String(Number(date_from.slice(5, 7))) : '');
    setDates(isYear || isMonth ? { from: '', to: '' } : { from: date_from, to: date_to });
  }

  // The Dashboard opens a day, week, month or year here, or one category of it.
  const [params, setParams] = useSearchParams();
  useEffect(() => {
    const [from, to] = [params.get('from'), params.get('to')];
    const only = params.get('category');
    if (!only && !(from && to)) return;
    if (only) { setCategory([only]); setCategoryExclude(false); setAccount([]); setAccountExclude(false); setType(''); setSearch(''); setAmount({ min: '', max: '' }); }
    if (from && to) showPeriod({ date_from: from, date_to: to }); else showAllTime();
    setParams({}, { replace: true });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [params]);

  function showAllTime() {
    setYear(''); setMonth(''); setDates({ from: '', to: '' });
  }

  /** Back to how the page opens: everything of this month. */
  function resetFilters() {
    setYear(CURRENT_YEAR); setMonth(CURRENT_MONTH); setDates({ from: '', to: '' });
    setAiSearchDuration(null);
    setCategory([]); setCategoryExclude(false);
    setAccount([]); setAccountExclude(false);
    setType(''); setSearch(''); setAmount({ min: '', max: '' });
  }

  const narrowed = !!(category.length || account.length || type || search || amount.min || amount.max);
  const changed = narrowed || year !== CURRENT_YEAR || month !== CURRENT_MONTH || !!dates.from || !!dates.to;
  const when = { year, month, ...dates };

const saveView = useMutation({
    // Saved views are category/type/search presets, not a snapshot frozen to
    // whenever they were created - year/month are deliberately left out so
    // applyView() always fills in the CURRENT month below, every time the
    // view is used, not just the month it happened to be saved in.
    mutationFn: (name: string) => api.createSavedView(name, { ...currentFiltersSnapshot(), year: '', month: '' }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['savedViews'] }),
  });
  function saveCurrentView(name: string) {
    saveView.mutate(name);
  }

  function applyView(view: SavedView) {
    // Always the CURRENT month, regardless of whatever year/month is stored
    // on the view (older views saved before this change may still have one
    // baked in) - a saved view is a reusable category/type filter, not a
    // pin to a specific month.
    setYear(CURRENT_YEAR); setMonth(CURRENT_MONTH); setDates({ from: '', to: '' });
    setCategory(view.filters.category); setCategoryExclude(view.filters.categoryExclude);
    setAccount(view.filters.account); setAccountExclude(view.filters.accountExclude);
    setType(view.filters.type); setSearch(view.filters.search);
    setAmount({ min: view.filters.amountMin ?? '', max: view.filters.amountMax ?? '' });
  }

  const deleteViewMutation = useMutation({
    mutationFn: (id: number) => api.deleteSavedView(id),
    onSuccess: (_res, id) => {
      queryClient.invalidateQueries({ queryKey: ['savedViews'] });
      setCompareIds((prev) => {
        const next = new Set(prev);
        next.delete(id);
        return next;
      });
    },
  });
  function deleteView(id: number) {
    deleteViewMutation.mutate(id);
  }

  function toggleCompare(id: number, checked: boolean) {
    setCompareIds((prev) => {
      const next = new Set(prev);
      if (checked) next.add(id); else next.delete(id);
      return next;
    });
  }

  const compareViews = savedViews.filter((v) => compareIds.has(v.id));
  const compareQueries = useQueries({
    queries: compareViews.map((v) => ({
      queryKey: ['savedViewTransactions', v.id, v.filters],
      queryFn: () => api.listTransactions(buildQueryParams(v.filters)),
      enabled: compareViews.length >= 2,
    })),
  });

  const quickAddStartRef = useRef(0);
  const [quickAddDuration, setQuickAddDuration] = useState<number | null>(null);
  const quickAdd = useMutation({
    mutationFn: (text: string) => api.quickAdd(text),
    onSuccess: (parsed) => {
      setQuickAddDuration((Date.now() - quickAddStartRef.current) / 1000);
      setQuickAddText('');
      setShowAddForm(true);
      const filled: NewRow = {
        id: nextRowId++, date: parsed.date, description: parsed.description, amount: String(parsed.amount),
        transaction_type: parsed.transaction_type, category: parsed.category, account: parsed.account,
        categoryTouched: !!parsed.category, categoryThinking: !parsed.category,
      };
      if (!parsed.category) {
        api.quickAddCategory(parsed.description).catch(() => ({ category: '' })).then(({ category: found }) =>
          setNewRows((rows) => rows.map((r) => (r.id === filled.id
            ? { ...r, categoryThinking: false, category: r.category || r.categoryTouched ? r.category : found } : r))));
      }
      setNewRows((rows) => {
        const emptyIdx = rows.findIndex((r) => !r.description.trim() && !parseFloat(r.amount));
        if (emptyIdx >= 0) {
          const copy = [...rows];
          copy[emptyIdx] = filled;
          return copy;
        }
        return [...rows, filled];
      });
    },
  });

  function runQuickAdd() {
    const text = quickAddText.trim();
    if (!text || quickAdd.isPending) return;
    quickAddStartRef.current = Date.now();
    setQuickAddDuration(null);
    quickAdd.mutate(text);
  }

  const aiSearchStartRef = useRef(0);
  const [aiSearchDuration, setAiSearchDuration] = useState<number | null>(null);
  const aiSearch = useMutation({
    mutationFn: (text: string) => api.searchParse(text),
    onSuccess: (parsed) => {
      setAiSearchDuration((Date.now() - aiSearchStartRef.current) / 1000);
      if (parsed.date_from && parsed.date_to) showPeriod({ date_from: parsed.date_from, date_to: parsed.date_to });
      else { showAllTime(); setDates({ from: parsed.date_from ?? '', to: parsed.date_to ?? '' }); }
      setAmount({ min: String(parsed.amount_min ?? ''), max: String(parsed.amount_max ?? '') });
      setCategory(parsed.category); setCategoryExclude(parsed.category_exclude);
      setAccount(parsed.account); setAccountExclude(parsed.account_exclude);
      setType(parsed.type); setSearch(parsed.search);
    },
  });

  function runAiSearch() {
    const text = search.trim();
    if (!text || aiSearch.isPending) return;
    aiSearchStartRef.current = Date.now();
    setAiSearchDuration(null);
    aiSearch.mutate(text);
  }

  return (
    <>
      <div className="mb-1 flex flex-wrap items-center justify-between gap-2">
        <h1 className="text-2xl font-bold tracking-tight">Transactions</h1>
        <div className="flex flex-wrap items-center gap-2">
          {!readOnly && (
            <label className="mr-2 flex items-center gap-2 text-sm">
              {editsLocked ? <Lock className="size-4 text-muted-foreground" /> : <Unlock className="size-4 text-muted-foreground" />}
              <Label className="text-sm text-muted-foreground">{editsLocked ? 'Edits locked' : 'Edits enabled'}</Label>
              <Switch checked={!editsLocked} onCheckedChange={(v) => setEditsLocked(!v)} aria-label="Enable editing transactions" />
            </label>
          )}
          {!readOnly && (
            <Button size="sm" disabled={editsLocked} aria-expanded={showAddForm} onClick={() => setShowAddForm(!showAddForm)}>
              <Plus className="size-4" /> Add
            </Button>
          )}
        </div>
      </div>
      <p className="mb-5 mt-1 text-sm text-muted-foreground">
        {readOnly
          ? 'Every transaction across every month and year, in one place - editing happens in the main app.'
          : 'Every transaction across every month and year, in one place.'}
      </p>

      {!readOnly && !!recurringIncome.data?.length && (
        <Collapsible open={recurringOpen} onOpenChange={setRecurringOpen} className="mb-5">
          <CollapsibleTrigger asChild>
            <button
              type="button"
              className="flex w-full items-center gap-2 rounded-lg border border-emerald-200 bg-emerald-50 px-3.5 py-2.5 text-left text-sm text-emerald-900 hover:bg-emerald-100 dark:border-emerald-900/50 dark:bg-emerald-950/40 dark:text-emerald-200 dark:hover:bg-emerald-950/60"
            >
              <Sparkles className="size-4 shrink-0" />
              <span className="font-medium">
                {recurringIncome.data.length} recurring income{recurringIncome.data.length > 1 ? 's' : ''} not recorded yet this month
              </span>
              <ChevronDown className={`ml-auto size-4 shrink-0 transition-transform ${recurringOpen ? 'rotate-180' : ''}`} />
            </button>
          </CollapsibleTrigger>
          <CollapsibleContent className="mt-2 flex flex-col gap-2">
            {recurringIncome.data.map((s) => (
              <div
                key={`${s.amount}-${s.description}`}
                className="flex flex-wrap items-center gap-2.5 rounded-lg border border-emerald-200 bg-emerald-50 px-3.5 py-2.5 text-sm text-emerald-900 dark:border-emerald-900/50 dark:bg-emerald-950/40 dark:text-emerald-200"
              >
                <span>
                  <strong>{fmtMoney(s.amount)}</strong> ({s.description}) — {s.occurrences} months in a row.
                </span>
                <Button size="sm" variant="outline" className="ml-auto" onClick={() => addRecurringIncomeRow(s)}>
                  Add it
                </Button>
                <Button
                  size="sm" variant="ghost"
                  disabled={dismissRecurringIncome.isPending}
                  onClick={() => dismissRecurringIncome.mutate(s.amount)}
                >
                  Discard
                </Button>
              </div>
            ))}
          </CollapsibleContent>
        </Collapsible>
      )}

      <div className="mb-4 flex flex-col gap-2">
        <div className="relative">
          <Search className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden />
          <Input
            type="search" aria-label="Search transactions" value={search}
            placeholder={has('ai') ? 'Search: zomato txns > 500, then Enter for "last month" and more' : 'Search: zomato, >500, 450…'}
            title="Looks in the description, notes, category and account. Amounts work too: 450, >500, over 1k, <200 or 500-1000. -salary leaves those out, zomato|swiggy finds either."
            onChange={(e) => { setSearch(e.target.value); aiSearch.reset(); setAiSearchDuration(null); }}
            onKeyDown={(e) => { if (e.key === 'Enter' && has('ai')) runAiSearch(); }}
            className={has('ai') ? 'h-10 pr-28 pl-9' : 'h-10 pl-9'}
          />
          {has('ai') && (
            <Button
              variant="ghost" size="sm" className="absolute top-1 right-1 text-primary hover:text-primary"
              disabled={aiSearch.isPending || !search.trim()} onClick={runAiSearch}
              title={'Turns a sentence like "food over 500 since June" into filters, on this computer. Enter does the same.'}
            >
              <Sparkles className="size-3.5" /> {aiSearch.isPending ? 'Thinking…' : 'Ask AI'}
            </Button>
          )}
        </div>
        {aiSearch.isError && <p className="text-sm text-destructive">{(aiSearch.error as Error).message}</p>}
        {!aiSearch.isPending && aiSearchDuration !== null && (
          <p className="flex items-center gap-1.5 text-xs text-muted-foreground">
            {aiSearch.data?.used_model
              ? <>Filters set by AI in {aiSearchDuration.toFixed(1)}s <ModelBadge task="query_parse" /></>
              : 'Filters set from your words'}
            {Object.entries(aiSearch.data?.read_as ?? {}).map(([typed, meant]) => ` · read “${typed}” as “${meant}”`).join('')}
          </p>
        )}
        <div className="flex flex-wrap items-center gap-2">
          <WhenFilter
            when={when}
            onPeriod={(p) => (p ? showPeriod(p) : showAllTime())}
            onDates={(from, to) => {
              setDates({ from, to });
              // Without days it's this month again, rather than everything.
              setYear(from || to ? '' : CURRENT_YEAR); setMonth(from || to ? '' : CURRENT_MONTH);
            }}
          />
          <MultiSelectFilter
            label="Category"
            options={categories.data?.map((c) => ({ value: c.name, label: c.name })) ?? []}
            selected={category}
            onSelectedChange={setCategory}
            exclude={categoryExclude}
            onExcludeChange={setCategoryExclude}
          />
          <MultiSelectFilter
            label="Account"
            options={accounts.data?.map((a) => ({ value: a.name, label: a.name })) ?? []}
            selected={account}
            onSelectedChange={setAccount}
            exclude={accountExclude}
            onExcludeChange={setAccountExclude}
          />
          <Select value={type || ANY} onValueChange={(v) => setType(v === ANY ? '' : v)}>
            <SelectTrigger
              size="sm" aria-label="Type"
              className={type ? 'gap-1.5 bg-accent font-medium text-accent-foreground dark:bg-accent' : 'gap-1.5 font-medium'}
            >
              <SelectValue>{type || 'Type'}</SelectValue>
            </SelectTrigger>
            <SelectContent>
              <SelectItem value={ANY}>Income and expenses</SelectItem>
              <SelectItem value="Income">Income</SelectItem>
              <SelectItem value="Expense">Expense</SelectItem>
            </SelectContent>
          </Select>
          <AmountFilter amount={amount} onChange={setAmount} />
          {changed && (
            <Button variant="ghost" size="sm" onClick={resetFilters}>
              <X className="size-4" /> Reset
            </Button>
          )}
          {!readOnly && narrowed && <SaveViewPopover onSave={saveCurrentView} />}
        </div>
      </div>

      {savedViews.length > 0 && (
        <div className="mb-4 flex flex-wrap items-center gap-2">
          <span className="text-xs text-muted-foreground">Saved views (check 2+ to compare):</span>
          {savedViews.map((v) => (
            <div key={v.id} className="flex items-center gap-1.5 rounded-full border py-1 pl-2 pr-1 text-xs">
              <Checkbox
                checked={compareIds.has(v.id)}
                onCheckedChange={(c) => toggleCompare(v.id, c === true)}
                aria-label={`Include ${v.name} in comparison`}
                className="size-3.5"
              />
              <button type="button" className="hover:underline" onClick={() => applyView(v)}>{v.name}</button>
              {!readOnly && (
                <button type="button" aria-label={`Delete ${v.name}`} className="text-muted-foreground hover:text-destructive" onClick={() => deleteView(v.id)}>
                  <X className="size-3" />
                </button>
              )}
            </div>
          ))}
        </div>
      )}

      {compareViews.length >= 2 && (
        <Card className="mb-4 py-0">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Metric</TableHead>
                {compareViews.map((v) => <TableHead key={v.id} className="text-right">{v.name}</TableHead>)}
              </TableRow>
            </TableHeader>
            <TableBody>
              {(['count', 'income', 'expenses', 'savings', 'investments', 'net'] as const).map((metric) => (
                <TableRow key={metric}>
                  <TableCell className="capitalize">{metric}</TableCell>
                  {compareViews.map((v, i) => {
                    const totals = computeTotals(compareQueries[i]?.data ?? [], categoryByName, investmentGroupId);
                    return (
                      <TableCell key={v.id} className="text-right tabular-nums">
                        {compareQueries[i]?.isLoading ? '…' : metric === 'count' ? totals.count : fmtMoney(totals[metric])}
                      </TableCell>
                    );
                  })}
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </Card>
      )}

      <div className="mb-4 flex flex-wrap items-center gap-x-5 gap-y-1 text-sm text-muted-foreground">
        <span>{filteredTotals.count} transaction{filteredTotals.count === 1 ? '' : 's'}</span>
        <span>Income <span className="font-semibold text-emerald-600 dark:text-emerald-400">{fmtMoney(filteredTotals.income)}</span></span>
        <span>Expenses <span className="font-semibold text-destructive">{fmtMoney(filteredTotals.expenses)}</span></span>
        <span>Savings <span className="font-semibold text-sky-600 dark:text-sky-400">{fmtMoney(filteredTotals.savings)}</span></span>
        <span>Investments <span className="font-semibold text-violet-600 dark:text-violet-400">{fmtMoney(filteredTotals.investments)}</span></span>
        {!!filteredTotals.movedIn && <span>Moved in <span className="font-semibold">{fmtMoney(filteredTotals.movedIn)}</span></span>}
        {!!filteredTotals.movedOut && <span>Moved out <span className="font-semibold">{fmtMoney(filteredTotals.movedOut)}</span></span>}
        <span>Net <span className={`font-semibold ${filteredTotals.net >= 0 ? 'text-emerald-600 dark:text-emerald-400' : 'text-destructive'}`}>{fmtMoney(filteredTotals.net)}</span></span>
      </div>

      {!readOnly && selected.size > 0 && (
        <div className="mb-4 flex items-center gap-2.5 rounded-lg border border-destructive/40 bg-destructive/5 px-3.5 py-2.5">
          <span className="text-sm font-medium">{selected.size} selected</span>
          <Button
            variant="destructive"
            size="sm"
            disabled={editsLocked || bulkDelete.isPending}
            onClick={async () => {
              if (await confirm(`Delete ${selected.size} selected transaction${selected.size === 1 ? '' : 's'}? They go to the Trash.`)) {
                bulkDelete.mutate(Array.from(selected));
              }
            }}
          >
            <Trash2 className="size-4" />
            {bulkDelete.isPending ? 'Deleting…' : 'Delete Selected'}
          </Button>
          <Button variant="ghost" size="sm" onClick={() => setSelected(new Set())}>Clear selection</Button>
        </div>
      )}

      {!readOnly && showAddForm && (
        <Card className="mb-4 gap-0 py-0">
          {has('ai') && (
            <div className="flex flex-wrap items-center gap-2 border-b px-6 py-3">
              <div className="relative min-w-0 flex-1 basis-64">
                <Sparkles className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-primary" aria-hidden />
                <Input
                  autoFocus aria-label="Quick add" placeholder="Type it in a sentence: Zomato 250 today" value={quickAddText}
                  onChange={(e) => setQuickAddText(e.target.value)}
                  onKeyDown={(e) => { if (e.key === 'Enter') runQuickAdd(); }}
                  className="pl-9"
                />
              </div>
              <Button variant="outline" disabled={quickAdd.isPending || !quickAddText.trim()} onClick={runQuickAdd}>
                {quickAdd.isPending ? 'Filling in…' : 'Fill in'}
              </Button>
              {newRows.some((r) => r.categoryThinking) && <ModelBadge task="query_parse" />}
              {quickAdd.isError && <span className="w-full text-sm text-destructive">{(quickAdd.error as Error).message}</span>}
              {!quickAdd.isPending && quickAddDuration !== null && (
                <span className="w-full text-xs text-muted-foreground">{newRows.some((r) => r.categoryThinking)
                    ? 'Filled in below. These words are new, so AI is choosing the category. Pick one yourself if you like.'
                    : 'Filled in below. Check it, then save.'}</span>
              )}
            </div>
          )}
          <div className="max-h-[420px] overflow-y-auto">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead className="pl-6">Date</TableHead>
                  <TableHead>Description</TableHead>
                  <TableHead>Amount</TableHead>
                  <TableHead>Type</TableHead>
                  <TableHead>Category</TableHead>
                  <TableHead>Account</TableHead>
                  <TableHead className="pr-6"></TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {newRows.map((row) => (
                  <TableRow key={row.id}>
                    <TableCell className="pl-6">
                      <Input type="date" value={row.date} onChange={(e) => updateRow(row.id, { date: e.target.value })} className="w-40" />
                    </TableCell>
                    <TableCell>
                      <Input type="text" placeholder="Description" value={row.description}
                        onChange={(e) => onDescriptionChange(row.id, e.target.value)}
                        onKeyDown={(e) => {
                          if (e.key === 'Tab' && row.suggestion) {
                            e.preventDefault();
                            acceptSuggestion(row.id, row.suggestion);
                          }
                        }}
                        className="min-w-[160px]" />
                      {row.suggestion && (
                        <button
                          type="button"
                          className="mt-1 block text-xs text-muted-foreground hover:text-foreground"
                          onClick={() => acceptSuggestion(row.id, row.suggestion!)}
                        >
                          → {row.suggestion} <span className="opacity-60">(Tab)</span>
                          {row.suggestionDurationSec !== undefined && (
                            <span className="opacity-60"> · {row.suggestionDurationSec.toFixed(1)}s</span>
                          )}
                        </button>
                      )}
                    </TableCell>
                    <TableCell>
                      <Input type="number" placeholder="Amount" step="0.01" value={row.amount}
                        onChange={(e) => updateRow(row.id, { amount: e.target.value, amountTouched: true })} className="w-28" />
                    </TableCell>
                    <TableCell>
                      <Select value={row.transaction_type} onValueChange={(v) => updateRow(row.id, { transaction_type: v })}>
                        <SelectTrigger size="sm" className="w-[110px]"><SelectValue /></SelectTrigger>
                        <SelectContent>
                          <SelectItem value="Expense">Expense</SelectItem>
                          <SelectItem value="Income">Income</SelectItem>
                        </SelectContent>
                      </Select>
                    </TableCell>
                    <TableCell>
                      <Select value={row.category || ANY} onValueChange={(v) => updateRow(row.id, { category: v === ANY ? '' : v, categoryTouched: true })}>
                        <SelectTrigger size="sm" className="w-[150px]"><SelectValue placeholder="Category…" /></SelectTrigger>
                        <SelectContent>
                          <SelectItem value={ANY}>{row.categoryThinking ? 'AI is choosing…' : 'Category…'}</SelectItem>
                          {categories.data?.filter((c) => !c.is_transfer).map((c) => <SelectItem key={c.id} value={c.name}>{c.name}</SelectItem>)}
                        </SelectContent>
                      </Select>
                    </TableCell>
                    <TableCell>
                      <Input type="text" placeholder={defaultAccountName ?? 'Account'} value={row.account}
                        onChange={(e) => updateRow(row.id, { account: e.target.value })} className="w-28" />
                    </TableCell>
                    <TableCell className="pr-6">
                      <Button variant="ghost" size="sm" disabled={newRows.length === 1} onClick={() => removeRow(row.id)}>
                        <X className="size-4" />
                      </Button>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
          <div className="flex flex-wrap items-center gap-2 border-t px-6 py-3">
            <Button variant="outline" size="sm" onClick={addRow}>
              <Plus className="size-4" /> Add row
            </Button>
            <Button size="sm" disabled={validRows.length === 0 || bulkCreateTxn.isPending} onClick={() => bulkCreateTxn.mutate()}>
              {bulkCreateTxn.isPending
                ? 'Saving…'
                : `Save ${validRows.length} Transaction${validRows.length === 1 ? '' : 's'}`}
            </Button>
            <Button size="sm" variant="outline" onClick={() => { setShowAddForm(false); setNewRows([emptyRow()]); setQuickAddText(''); setQuickAddDuration(null); }}>Cancel</Button>
            <span className="ml-auto flex items-center gap-1.5 text-xs text-muted-foreground">
              Autocomplete <ModelBadge task="autocomplete" />
            </span>
            {bulkCreateTxn.isError && <span className="text-sm text-destructive">{(bulkCreateTxn.error as Error).message}</span>}
          </div>
        </Card>
      )}

      <Card className="py-0">
        <Table>
          <TableHeader>
            <TableRow>
              {!readOnly && (
                <TableHead className="w-8 pl-6">
                  <Checkbox
                    checked={allVisibleSelected}
                    onCheckedChange={(v) => toggleAll(v === true)}
                    aria-label="Select all visible transactions"
                  />
                </TableHead>
              )}
              <TableHead className={readOnly ? 'pl-6' : undefined} aria-sort={amountSortDir ? 'none' : dateSortDir === 'asc' ? 'ascending' : 'descending'}>
                <SortButton
                  label="Date" dir={amountSortDir ? null : dateSortDir}
                  onClick={() => {
                    setPage(1);
                    if (amountSortDir) setAmountSortDir(null);
                    else setDateSortDir(dateSortDir === 'asc' ? 'desc' : 'asc');
                  }}
                />
              </TableHead><TableHead>Description</TableHead><TableHead>Category</TableHead>
              <TableHead>Account</TableHead><TableHead>Type</TableHead>
              <TableHead className="text-right" aria-sort={!amountSortDir ? 'none' : amountSortDir === 'asc' ? 'ascending' : 'descending'}>
                <SortButton
                  label="Amount" dir={amountSortDir}
                  onClick={() => { setPage(1); setAmountSortDir(amountSortDir === 'desc' ? 'asc' : 'desc'); }}
                />
              </TableHead>
              {!readOnly && <><TableHead>Sync</TableHead><TableHead></TableHead></>}
            </TableRow>
          </TableHeader>
          <TableBody>
            {!pagedRows.length ? (
              <TableRow><TableCell colSpan={readOnly ? 6 : 9}>
                <div className="flex flex-col items-center gap-3 py-8 text-sm text-muted-foreground">
                  {transactions.isPending ? 'Loading…' : describeWhen(when) === 'All time' ? 'No transactions match these filters.' : `Nothing found in this time: ${describeWhen(when)}.`}
                  {!transactions.isPending && describeWhen(when) !== 'All time' && <Button variant="outline" size="sm" onClick={showAllTime}>Look in all time</Button>}
                </div>
              </TableCell></TableRow>
            ) : pagedRows.map((t) => (
              !readOnly && editingId === t.transaction_id && editDraft ? (
                <TableRow key={t.transaction_id} data-state="selected">
                  <TableCell className="pl-6" />
                  <TableCell>
                    <Input type="date" value={editDraft.date}
                      onChange={(e) => setEditDraft({ ...editDraft, date: e.target.value })} className="w-40" />
                  </TableCell>
                  <TableCell>
                    <Input type="text" value={editDraft.description}
                      onChange={(e) => setEditDraft({ ...editDraft, description: e.target.value })}
                      className="min-w-[160px]" />
                  </TableCell>
                  <TableCell>
                    <Select value={editDraft.category || ANY} onValueChange={(v) => setEditDraft({ ...editDraft, category: v === ANY ? '' : v })}>
                      <SelectTrigger size="sm" className="w-[150px]"><SelectValue placeholder="Category…" /></SelectTrigger>
                      <SelectContent>
                        <SelectItem value={ANY}>Category…</SelectItem>
                        {categories.data?.filter((c) => !c.is_transfer || c.name === editDraft.category).map((c) => <SelectItem key={c.id} value={c.name}>{c.name}</SelectItem>)}
                      </SelectContent>
                    </Select>
                  </TableCell>
                  <TableCell>
                    <Input type="text" value={editDraft.account}
                      onChange={(e) => setEditDraft({ ...editDraft, account: e.target.value })} className="w-28" />
                  </TableCell>
                  <TableCell>
                    <Select value={editDraft.transaction_type} onValueChange={(v) => setEditDraft({ ...editDraft, transaction_type: v })}>
                      <SelectTrigger size="sm" className="w-[110px]"><SelectValue /></SelectTrigger>
                      <SelectContent>
                        <SelectItem value="Expense">Expense</SelectItem>
                        <SelectItem value="Income">Income</SelectItem>
                      </SelectContent>
                    </Select>
                  </TableCell>
                  <TableCell>
                    <Input type="number" step="0.01" value={editDraft.amount}
                      onChange={(e) => setEditDraft({ ...editDraft, amount: e.target.value })} className="w-28 text-right" />
                  </TableCell>
                  <TableCell><Badge variant={SYNC_VARIANT[t.sync_status] ?? 'secondary'}>{t.sync_status}</Badge></TableCell>
                  <TableCell className="whitespace-nowrap">
                    <Button size="sm" disabled={!editValid || updateTxn.isPending} onClick={saveEdit}>
                      {updateTxn.isPending ? 'Saving…' : 'Save'}
                    </Button>
                    <Button variant="outline" size="sm" className="ml-1.5" onClick={cancelEdit}>Cancel</Button>
                    {updateTxn.isError && <div className="mt-1 text-xs text-destructive">{(updateTxn.error as Error).message}</div>}
                  </TableCell>
                </TableRow>
              ) : (
                <TableRow key={t.transaction_id} data-state={selected.has(t.transaction_id) ? 'selected' : undefined}>
                  {!readOnly && (
                    <TableCell className="pl-6">
                      <Checkbox
                        checked={selected.has(t.transaction_id)}
                        onCheckedChange={(v) => toggleRow(t.transaction_id, v === true)}
                        aria-label={`Select ${t.description}`}
                      />
                    </TableCell>
                  )}
                  <TableCell className={`whitespace-nowrap ${readOnly ? 'pl-6' : ''}`}>{t.date}</TableCell>
                  <TableCell className="max-w-[380px] whitespace-normal break-words">{t.description}</TableCell>
                  <TableCell>
                    {t.category}
                    {t.transfer_profile && (
                      <div className="text-xs text-muted-foreground">
                        {t.transaction_type === 'Expense' ? 'to' : 'from'} {t.transfer_profile}
                      </div>
                    )}
                  </TableCell>
                  <TableCell>{t.account}</TableCell>
                  <TableCell>{t.transaction_type}</TableCell>
                  <TableCell className="text-right tabular-nums">{fmtMoneyExact(t.amount)}</TableCell>
                  {!readOnly && (
                    <>
                      <TableCell><Badge variant={SYNC_VARIANT[t.sync_status] ?? 'secondary'}>{t.sync_status}</Badge></TableCell>
                      <TableCell className="whitespace-nowrap">
                        <Button variant="outline" size="sm" disabled={editsLocked} onClick={() => startEdit(t)}>
                          <Pencil className="size-4" />
                        </Button>
                        {canPair && (t.transfer_profile ? (
                          <Button variant="outline" size="sm" className="ml-1.5" disabled={editsLocked || unpair.isPending}
                            title={`Not a transfer: puts both sides back as they were, here and in ${t.transfer_profile}`}
                            onClick={() => unpair.mutate(t.transaction_id)}>Not a transfer</Button>
                        ) : (
                          <Button variant="outline" size="sm" className="ml-1.5" disabled={editsLocked}
                            title="Mark as transfer" aria-label={`Mark ${t.description} as a transfer`} onClick={() => setPairing(t)}>
                            <ArrowLeftRight className="size-4" />
                          </Button>
                        ))}
                        <Button variant="destructive" size="sm" className="ml-1.5" disabled={editsLocked} onClick={() => deleteTxn.mutate(t)}>Delete</Button>
                      </TableCell>
                    </>
                  )}
                </TableRow>
              )
            ))}
          </TableBody>
        </Table>
      </Card>

      {!!transactions.data?.length && (
        <div className="mt-3 flex flex-wrap items-center justify-between gap-2 text-sm text-muted-foreground">
          <div className="flex items-center gap-2.5">
            <span>
              Showing {(currentPage - 1) * pageSize + 1}–{Math.min(currentPage * pageSize, transactions.data.length)} of {transactions.data.length}
            </span>
            <Select value={String(pageSize)} onValueChange={(v) => { setPageSize(Number(v)); setPage(1); }}>
              <SelectTrigger size="sm" className="w-[110px]"><SelectValue /></SelectTrigger>
              <SelectContent>
                {PAGE_SIZE_OPTIONS.map((n) => <SelectItem key={n} value={String(n)}>{n} / page</SelectItem>)}
              </SelectContent>
            </Select>
          </div>
          <div className="flex items-center gap-2">
            <Button variant="outline" size="sm" disabled={currentPage <= 1} onClick={() => setPage((p) => Math.max(1, p - 1))}>
              <ChevronLeft className="size-4" /> Previous
            </Button>
            <span>Page {currentPage} of {totalPages}</span>
            <Button variant="outline" size="sm" disabled={currentPage >= totalPages} onClick={() => setPage((p) => Math.min(totalPages, p + 1))}>
              Next <ChevronRight className="size-4" />
            </Button>
          </div>
        </div>
      )}

      {confirmDialog}
      {canPair && <TransferDialog txn={pairing} onClose={() => setPairing(null)} />}
    </>
  );
}
