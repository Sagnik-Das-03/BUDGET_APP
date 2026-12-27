import { keepPreviousData, useMutation, useQueries, useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect, useMemo, useRef, useState } from 'react';
import { CloudOff, Lock, Plus, Search, Sparkles, Trash2, Unlock, X } from 'lucide-react';
import { useSearchParams } from 'react-router-dom';
import { api } from '../lib/api';
import { monthSpan, yearBounds } from '../lib/dates';
import { useLocalStorage } from '../lib/useLocalStorage';
import { useConfirmDialog } from '../lib/useConfirmDialog';
import { useUndo } from '../lib/undo';
import type { FrequentEntry, RecurringIncomeSuggestion, SavedView, Transaction, ViewFilters } from '../lib/types';
import { fmtMoneyExact } from '../lib/format';
import {
  ANY, CURRENT_MONTH, CURRENT_YEAR, buildQueryParams, computeTotals, draftFromTransaction, emptyRow, toUpdate,
  type EditDraft, type NewRow,
} from '../lib/transactionRows';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Card } from '@/components/ui/card';
import { Checkbox } from '@/components/ui/checkbox';
import { Switch } from '@/components/ui/switch';
import { Label } from '@/components/ui/label';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { SortButton } from '@/components/transactions/SortButton';
import { RecurringIncomeNotice } from '@/components/transactions/RecurringIncomeNotice';
import { SavedViewsBar } from '@/components/transactions/SavedViewsBar';
import { CompareViewsTable } from '@/components/transactions/CompareViewsTable';
import { TotalsBar } from '@/components/transactions/TotalsBar';
import { NewRowsTable } from '@/components/transactions/NewRowsTable';
import { EditTransactionRow, TransactionRow } from '@/components/transactions/TransactionRow';
import { Pagination } from '@/components/transactions/Pagination';
import { SplitDialog } from '@/components/transactions/SplitDialog';
import { MultiSelectFilter } from '@/components/MultiSelectFilter';
import { AmountFilter, type AmountRange } from '@/components/AmountFilter';
import { WhenFilter, describeWhen } from '@/components/WhenFilter';
import type { Period } from '@/components/SpendingMap';
import { SaveViewPopover } from '@/components/SaveViewPopover';
import { ModelBadge } from '@/components/ModelBadge';
import { TransferDialog } from '@/components/TransferDialog';
import { AI_OFF_NOTE, useCapabilities } from '@/lib/useCapabilities';


export function Transactions() {
  const { readOnly, has, aiFor } = useCapabilities();
  const ai = aiFor('query_parse');  // AI search and Quick add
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
  // Not part of a saved view: it's about the Sheet right now, not a kind of transaction.
  const [notSynced, setNotSynced] = useState(false);
  // One day, or from one to another, instead of a year and month.
  const [dates, setDates] = useState({ from: '', to: '' });
  const filters = useMemo(() => ({
    ...buildQueryParams({ year, month, category, categoryExclude, account, accountExclude, type, search, amountMin: amount.min, amountMax: amount.max }),
    date_from: dates.from || undefined, date_to: dates.to || undefined,
    not_synced: notSynced || undefined,
  }), [year, month, category, categoryExclude, account, accountExclude, type, search, amount, dates, notSynced]);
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

  // Splitting one row into parts with their own categories; Unsplit puts it back.
  const [splitting, setSplitting] = useState<Transaction | null>(null);
  const unsplit = useMutation({
    mutationFn: (t: Transaction) => api.unsplitTransaction(t.transaction_id),
    onSuccess: (out, t) => {
      refresh();
      offerUndo(`"${t.description}" is one row again`, () => api.splitTransaction(out.transaction_id, out.parts).then(refresh));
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
      // The parts of one split read 1, 2, 3 whichever way the dates go.
      if (a.split_of && a.split_of === b.split_of) return (a.split_part ?? 0) - (b.split_part ?? 0);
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
    setNotSynced(false);
  }

  const narrowed = !!(category.length || account.length || type || search || amount.min || amount.max);
  const changed = narrowed || notSynced || year !== CURRENT_YEAR || month !== CURRENT_MONTH || !!dates.from || !!dates.to;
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
        ...emptyRow(), date: parsed.date, description: parsed.description, amount: String(parsed.amount),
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

  // Favourites: one click fills a row the way it's usually entered, dated today.
  const frequent = useQuery({ queryKey: ['frequent'], queryFn: api.frequent, enabled: !readOnly && showAddForm });
  function addFavourite(f: FrequentEntry) {
    const filled: NewRow = {
      ...emptyRow(), description: f.description, amount: String(f.amount), transaction_type: f.transaction_type,
      category: f.category, account: f.account, categoryTouched: true, amountTouched: true,
    };
    setNewRows((rows) => {
      const emptyIdx = rows.findIndex((r) => !r.description.trim() && !parseFloat(r.amount));
      return emptyIdx >= 0 ? rows.map((r, i) => (i === emptyIdx ? filled : r)) : [...rows, filled];
    });
  }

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
        <RecurringIncomeNotice
          items={recurringIncome.data} open={recurringOpen} onOpenChange={setRecurringOpen}
          onAdd={addRecurringIncomeRow} onDiscard={(a) => dismissRecurringIncome.mutate(a)}
          discarding={dismissRecurringIncome.isPending}
        />
      )}

      <div className="mb-4 flex flex-col gap-2">
        <div className="relative">
          <Search className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden />
          <Input
            type="search" aria-label="Search transactions" value={search}
            placeholder={ai === 'ready' ? 'Search: zomato txns > 500, then Enter for "last month" and more' : 'Search: zomato, >500, 450…'}
            title="Looks in the description, notes, category and account. Amounts work too: 450, >500, over 1k, <200 or 500-1000. -salary leaves those out, zomato|swiggy finds either."
            onChange={(e) => { setSearch(e.target.value); aiSearch.reset(); setAiSearchDuration(null); }}
            onKeyDown={(e) => { if (e.key === 'Enter' && ai === 'ready') runAiSearch(); }}
            className={ai === 'ready' ? 'h-10 pr-28 pl-9' : 'h-10 pl-9'}
          />
          {ai === 'ready' && (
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
            label="Bank account"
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
          <Button
            variant="outline" size="sm" aria-pressed={notSynced}
            title="Transactions not in the Google Sheet as they are here: waiting to be sent, failed, or in conflict"
            className={notSynced ? 'bg-accent font-medium text-accent-foreground dark:bg-accent' : 'font-medium'}
            onClick={() => {
              // Whenever they were made: opens on all time, narrow it from there.
              if (!notSynced) showAllTime();
              setNotSynced(!notSynced);
            }}
          >
            <CloudOff className="size-3.5" /> Not synced
          </Button>
          {changed && (
            <Button variant="ghost" size="sm" onClick={resetFilters}>
              <X className="size-4" /> Reset
            </Button>
          )}
          {!readOnly && narrowed && <SaveViewPopover onSave={saveCurrentView} />}
        </div>
      </div>

      {savedViews.length > 0 && (
        <SavedViewsBar
          views={savedViews} compareIds={compareIds} onToggleCompare={toggleCompare}
          onApply={applyView} onDelete={readOnly ? undefined : deleteView}
        />
      )}

      {compareViews.length >= 2 && (
        <CompareViewsTable
          views={compareViews} results={compareQueries}
          categoryByName={categoryByName} investmentGroupId={investmentGroupId}
        />
      )}

      <TotalsBar totals={filteredTotals} />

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
          {ai === 'off' && (
            <p className="border-b px-6 py-2.5 text-xs text-muted-foreground">Typing it in a sentence (Quick add): {AI_OFF_NOTE}</p>
          )}
          {ai === 'ready' && (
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
          {(frequent.data ?? []).length > 0 && (
            <div className="flex flex-wrap items-center gap-1.5 border-b px-6 py-2.5" role="group" aria-label="Favourites">
              <span className="mr-1 text-xs text-muted-foreground">Often:</span>
              {frequent.data!.map((f) => (
                <button
                  key={`${f.description}|${f.transaction_type}|${f.category}|${f.account}`} type="button" onClick={() => addFavourite(f)}
                  title={`${f.category}, ${f.account}: entered ${f.times} times lately. Fills a row dated today.`}
                  className="rounded-full border px-2.5 py-0.5 text-xs hover:bg-accent"
                >
                  {f.description} <span className="text-muted-foreground tabular-nums">{fmtMoneyExact(f.amount)}</span>
                </button>
              ))}
            </div>
          )}
          <NewRowsTable
            rows={newRows} categories={categories.data ?? []} defaultAccountName={defaultAccountName}
            onChange={updateRow} onDescriptionChange={onDescriptionChange}
            onAcceptSuggestion={acceptSuggestion} onRemove={removeRow}
          />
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
              </TableHead><TableHead>Description</TableHead><TableHead className="hidden md:table-cell">Category</TableHead>
              {/* On a phone these go under the description (TransactionRow): room for the amount. */}
              <TableHead className="hidden md:table-cell">Bank account</TableHead><TableHead className="hidden md:table-cell">Type</TableHead>
              <TableHead className="text-right" aria-sort={!amountSortDir ? 'none' : amountSortDir === 'asc' ? 'ascending' : 'descending'}>
                <SortButton
                  label="Amount" dir={amountSortDir}
                  onClick={() => { setPage(1); setAmountSortDir(amountSortDir === 'desc' ? 'asc' : 'desc'); }}
                />
              </TableHead>
              {!readOnly && <><TableHead className="hidden md:table-cell">Sync</TableHead><TableHead></TableHead></>}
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
                <EditTransactionRow
                  key={t.transaction_id} t={t} draft={editDraft} onChange={setEditDraft}
                  categories={categories.data ?? []} valid={!!editValid}
                  saving={updateTxn.isPending} error={updateTxn.isError ? (updateTxn.error as Error) : null}
                  onSave={saveEdit} onCancel={cancelEdit}
                />
              ) : (
                <TransactionRow
                  key={t.transaction_id} t={t} readOnly={readOnly}
                  selected={selected.has(t.transaction_id)} onSelect={(v) => toggleRow(t.transaction_id, v)}
                  locked={editsLocked} onEdit={() => startEdit(t)} onDelete={() => deleteTxn.mutate(t)}
                  canPair={canPair} onPair={() => setPairing(t)}
                  onUnpair={() => unpair.mutate(t.transaction_id)} unpairing={unpair.isPending}
                  onSplit={() => setSplitting(t)} onUnsplit={() => unsplit.mutate(t)} unsplitting={unsplit.isPending}
                />
              )
            ))}
          </TableBody>
        </Table>
      </Card>

      {!!transactions.data?.length && (
        <Pagination
          total={transactions.data.length} page={currentPage} pageSize={pageSize}
          onPage={setPage} onPageSize={(n) => { setPageSize(n); setPage(1); }}
        />
      )}

      {confirmDialog}
      {canPair && <TransferDialog txn={pairing} onClose={() => setPairing(null)} />}
      {!readOnly && <SplitDialog txn={splitting} onClose={() => setSplitting(null)} />}
    </>
  );
}
