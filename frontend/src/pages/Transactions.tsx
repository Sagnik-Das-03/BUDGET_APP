import { keepPreviousData, useMutation, useQueries, useQuery, useQueryClient } from '@tanstack/react-query';
import { Fragment, useEffect, useMemo, useRef, useState } from 'react';
import { CloudOff, Lock, PenLine, Plus, Search, Sparkles, Trash2, Unlock, X } from 'lucide-react';
import { api } from '../lib/api';
import { useLocalStorage } from '../lib/useLocalStorage';
import { useConfirmDialog } from '../lib/useConfirmDialog';
import { useUndo } from '../lib/undoContext';
import type { Transaction, ViewFilters } from '../lib/types';
import {
  ANY, buildQueryParams, computeTotals, draftFromTransaction, toUpdate, type EditDraft,
} from '../lib/transactionRows';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Card } from '@/components/ui/card';
import { Checkbox } from '@/components/ui/checkbox';
import { Switch } from '@/components/ui/switch';
import { Label } from '@/components/ui/label';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';
import { dayLabel } from '@/lib/dates';
import { namedForThisMonth } from '@/lib/billsCalendar';
import { useToday } from '@/lib/useNow';
import { cn } from '@/lib/utils';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { SortButton } from '@/components/transactions/SortButton';
import { RecurringIncomeNotice } from '@/components/transactions/RecurringIncomeNotice';
import { SavedViewsBar } from '@/components/transactions/SavedViewsBar';
import { CompareViewsTable } from '@/components/transactions/CompareViewsTable';
import { TotalsBar } from '@/components/transactions/TotalsBar';
import { EditTransactionRow, TransactionRow } from '@/components/transactions/TransactionRow';
import { Pagination } from '@/components/transactions/Pagination';
import { SplitDialog } from '@/components/transactions/SplitDialog';
import { RenameDialog } from '@/components/transactions/RenameDialog';
import { AskChangeDialog } from '../components/AskChangeDialog';
import { MultiSelectFilter } from '@/components/MultiSelectFilter';
import { AmountFilter } from '@/components/AmountFilter';
import { WhenFilter } from '@/components/WhenFilter';
import { describeWhen } from '@/lib/filterLabels';
import { SaveViewPopover } from '@/components/SaveViewPopover';
import { ModelBadge } from '@/components/ModelBadge';
import { TransferDialog } from '@/components/TransferDialog';
import { useCapabilities } from '@/lib/useCapabilities';
import { useTransactionFilters } from '../lib/useTransactionFilters';
import { useNewRows } from '../lib/useNewRows';
import { AddTransactionsCard } from '@/components/transactions/AddTransactionsCard';


export function Transactions() {
  const { readOnly, has, aiFor } = useCapabilities();
  const ai = aiFor('query_parse');  // AI search and Quick add
  const queryClient = useQueryClient();
  const { confirm, dialog: confirmDialog } = useConfirmDialog();
  const f = useTransactionFilters();
  const [showAddForm, setShowAddForm] = useState(false);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [renaming, setRenaming] = useState(false);
  const newRows = useNewRows();
  const [page, setPage] = useState(1);
  // New filters: back to page 1, nothing selected (set while rendering, not after).
  const [filtersShown, setFiltersShown] = useState(f.applied);
  if (filtersShown !== f.applied) {
    setFiltersShown(f.applied);
    setSelected(new Set());
    setPage(1);
  }
  const [pageSize, setPageSize] = useLocalStorage('budget_tracker.transactionsPageSize', 50);
  const [dateSortDir, setDateSortDir] = useLocalStorage<'asc' | 'desc'>('budget_tracker.transactionsDateSort', 'desc');
  // Not remembered: the page opens by date.
  const [amountSortDir, setAmountSortDir] = useState<'asc' | 'desc' | null>(null);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editDraft, setEditDraft] = useState<EditDraft | null>(null);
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
  }, [readOnly, savedViewsQuery.isSuccess, savedViewsQuery.data, queryClient]);
  // Per-device, not a server setting - a lightweight "don't let me fat-finger
  // an edit" guard, not an access-control mechanism (the API itself is
  // unaffected either way).
  const [editsLocked, setEditsLocked] = useLocalStorage('budget_tracker.transactionsEditsLocked', false);

  const categories = useQuery({ queryKey: ['categories'], queryFn: api.listCategories });
  const accounts = useQuery({ queryKey: ['accounts'], queryFn: api.listAccounts });
  // Shown as the placeholder of a blank Account field - that's where the row goes.
  const defaultAccountName = accounts.data?.find((a) => a.is_default)?.name;
  const transactions = useQuery({
    queryKey: ['transactions', f.applied],
    queryFn: () => api.listTransactions(f.applied),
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
  const today = useToday();
  const incomeDue = useMemo(() => recurringIncome.data?.map((s) => namedForThisMonth(s, today)), [recurringIncome.data, today]);
  const [recurringOpen, setRecurringOpen] = useLocalStorage('transactions.recurringIncomeOpen', true);

  // Pairing two sides of one transfer; "Not a transfer" undoes both.
  const canPair = has('transfers') && !readOnly;
  // The phone: edits go to the desktop to be asked about (AskChangeDialog).
  const canAsk = readOnly && has('phone_queue');
  const [asking, setAsking] = useState<Transaction | null>(null);
  const users = useQuery({ queryKey: ['users'], queryFn: () => api.listUsers(), enabled: canAsk });
  const openProfile = users.data?.find((u) => u.is_active)?.username ?? '';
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
  // Without a Google Sheet nothing syncs: no Sync column, no "Not synced" filter.
  const syncStatus = useQuery({ queryKey: ['syncStatus'], queryFn: api.syncStatus, enabled: !readOnly });
  const showSync = syncStatus.data?.state !== 'not_configured';
  // In date order the rows sit under their day; in amount order each row says its own.
  const byDay = !amountSortDir;
  // Date, description, category, bank account, amount; then the checkbox, Sync and the buttons.
  const columns = 5 + (readOnly ? 0 : 2 + (showSync ? 1 : 0));
  const allVisibleSelected = !!pagedRows.length && pagedRows.every((t) => selected.has(t.transaction_id));

  const dismissRecurringIncome = useMutation({
    mutationFn: (amount: number) => api.dismissRecurringIncome(amount),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['recurringIncome'] }),
  });
  function resetFilters() {
    f.reset();
    setAiSearchDuration(null);
  }

  const saveView = useMutation({
    // Saved views are category/type/search presets, not a snapshot frozen to
    // whenever they were created - year/month are deliberately left out so
    // applyView() always fills in the CURRENT month below, every time the
    // view is used, not just the month it happened to be saved in.
    mutationFn: (name: string) => api.createSavedView(name, f.snapshot()),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['savedViews'] }),
  });
  function saveCurrentView(name: string) {
    saveView.mutate(name);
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

  const aiSearchStartRef = useRef(0);
  const [aiSearchDuration, setAiSearchDuration] = useState<number | null>(null);
  const aiSearch = useMutation({
    mutationFn: (text: string) => api.searchParse(text),
    onSuccess: (parsed) => {
      setAiSearchDuration((Date.now() - aiSearchStartRef.current) / 1000);
      f.applyParsed(parsed);
    },
  });

  function runAiSearch() {
    const text = f.search.trim();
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

      {!readOnly && !!incomeDue?.length && (
        <RecurringIncomeNotice
          items={incomeDue} open={recurringOpen} onOpenChange={setRecurringOpen}
          onAdd={(s) => { setShowAddForm(true); newRows.addRecurringIncome(s); }} onDiscard={(a) => dismissRecurringIncome.mutate(a)}
          discarding={dismissRecurringIncome.isPending}
        />
      )}

      <div className="mb-4 flex flex-col gap-2">
        <div className="relative">
          <Search className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden />
          <Input
            type="search" aria-label="Search transactions" value={f.search}
            placeholder={ai === 'ready' ? 'Search: zomato txns > 500, then Enter for "last month" and more' : 'Search: zomato, >500, 450…'}
            title="Looks in the description, notes, category and account. Amounts work too: 450, >500, over 1k, <200 or 500-1000. -salary leaves those out, zomato|swiggy finds either."
            onChange={(e) => { f.setSearch(e.target.value); aiSearch.reset(); setAiSearchDuration(null); }}
            onKeyDown={(e) => { if (e.key === 'Enter' && ai === 'ready') runAiSearch(); }}
            className={ai === 'ready' ? 'h-10 pr-28 pl-9' : 'h-10 pl-9'}
          />
          {ai === 'ready' && (
            <Button
              variant="ghost" size="sm" className="absolute top-1 right-1 text-primary hover:text-primary"
              disabled={aiSearch.isPending || !f.search.trim()} onClick={runAiSearch}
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
            when={f.when}
            onPeriod={(p) => (p ? f.showPeriod(p) : f.showAllTime())}
            onDates={f.showDates}
          />
          <MultiSelectFilter
            label="Category"
            options={categories.data?.map((c) => ({ value: c.name, label: c.name })) ?? []}
            selected={f.category}
            onSelectedChange={f.setCategory}
            exclude={f.categoryExclude}
            onExcludeChange={f.setCategoryExclude}
          />
          <MultiSelectFilter
            label="Bank account"
            options={accounts.data?.map((a) => ({ value: a.name, label: a.name })) ?? []}
            selected={f.account}
            onSelectedChange={f.setAccount}
            exclude={f.accountExclude}
            onExcludeChange={f.setAccountExclude}
          />
          <Select value={f.type || ANY} onValueChange={(v) => f.setType(v === ANY ? '' : v)}>
            <SelectTrigger
              size="sm" aria-label="Type"
              className={f.type ? 'gap-1.5 bg-accent font-medium text-accent-foreground dark:bg-accent' : 'gap-1.5 font-medium'}
            >
              <SelectValue>{f.type || 'Type'}</SelectValue>
            </SelectTrigger>
            <SelectContent>
              <SelectItem value={ANY}>Income and expenses</SelectItem>
              <SelectItem value="Income">Income</SelectItem>
              <SelectItem value="Expense">Expense</SelectItem>
            </SelectContent>
          </Select>
          <AmountFilter amount={f.amount} onChange={f.setAmount} />
          {(showSync || f.notSynced) && <Button
            variant="outline" size="sm" aria-pressed={f.notSynced}
            title="Transactions not in the Google Sheet as they are here: waiting to be sent, failed, or in conflict"
            className={f.notSynced ? 'bg-accent font-medium text-accent-foreground dark:bg-accent' : 'font-medium'}
            onClick={f.toggleNotSynced}
          >
            <CloudOff className="size-3.5" /> Not synced
          </Button>}
          {f.changed && (
            <Button variant="ghost" size="sm" onClick={resetFilters}>
              <X className="size-4" /> Reset
            </Button>
          )}
          {!readOnly && f.narrowed && <SaveViewPopover onSave={saveCurrentView} />}
        </div>
      </div>

      {savedViews.length > 0 && (
        <SavedViewsBar
          views={savedViews} compareIds={compareIds} onToggleCompare={toggleCompare}
          onApply={f.applyView} onDelete={readOnly ? undefined : deleteView}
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
          <Button variant="outline" size="sm" disabled={editsLocked} onClick={() => setRenaming(true)}>
            <PenLine className="size-4" /> Rename
          </Button>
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
            {bulkDelete.isPending ? 'Deleting…' : 'Delete selected'}
          </Button>
          <Button variant="ghost" size="sm" onClick={() => setSelected(new Set())}>Clear selection</Button>
        </div>
      )}

      {!readOnly && showAddForm && (
        <AddTransactionsCard
          rows={newRows} categories={categories.data ?? []} defaultAccountName={defaultAccountName}
          ai={ai} onClose={() => setShowAddForm(false)}
        />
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
              {/* Under day headings the date column only holds the sort: narrow, and not on a phone. */}
              <TableHead className={cn(readOnly && 'pl-6', byDay && 'hidden w-20 md:table-cell')} aria-sort={amountSortDir ? 'none' : dateSortDir === 'asc' ? 'ascending' : 'descending'}>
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
              <TableHead className="hidden md:table-cell">Bank account</TableHead>
              <TableHead className="text-right" aria-sort={!amountSortDir ? 'none' : amountSortDir === 'asc' ? 'ascending' : 'descending'}>
                <SortButton
                  label="Amount" dir={amountSortDir}
                  onClick={() => { setPage(1); setAmountSortDir(amountSortDir === 'desc' ? 'asc' : 'desc'); }}
                />
              </TableHead>
              {!readOnly && <>{showSync && <TableHead className="hidden md:table-cell">Sync</TableHead>}<TableHead><span className="sr-only">Actions</span></TableHead></>}
            </TableRow>
          </TableHeader>
          <TableBody>
            {!pagedRows.length ? (
              <TableRow><TableCell colSpan={columns}>
                <div className="flex flex-col items-center gap-3 py-8 text-sm text-muted-foreground">
                  {transactions.isPending ? 'Loading…' : describeWhen(f.when) === 'All time' ? 'No transactions match these filters.' : `Nothing found in this time: ${describeWhen(f.when)}.`}
                  {!transactions.isPending && describeWhen(f.when) !== 'All time' && <Button variant="outline" size="sm" onClick={f.showAllTime}>Look in all time</Button>}
                </div>
              </TableCell></TableRow>
            ) : pagedRows.map((t, i) => (
              <Fragment key={t.transaction_id}>
              {byDay && t.date !== pagedRows[i - 1]?.date && (
                <TableRow data-day-heading className="hover:bg-transparent">
                  <TableCell colSpan={columns} className="bg-muted/40 py-1.5 pl-6 text-xs font-medium text-muted-foreground">
                    {dayLabel(t.date)}
                  </TableCell>
                </TableRow>
              )}
              {!readOnly && editingId === t.transaction_id && editDraft ? (
                <EditTransactionRow
                  key={t.transaction_id} t={t} draft={editDraft} onChange={setEditDraft}
                  categories={categories.data ?? []} valid={!!editValid}
                  saving={updateTxn.isPending} error={updateTxn.isError ? (updateTxn.error as Error) : null}
                  onSave={saveEdit} onCancel={cancelEdit} showSync={showSync}
                />
              ) : (
                <TransactionRow
                  key={t.transaction_id} t={t} readOnly={readOnly}
                  selected={selected.has(t.transaction_id)} onSelect={(v) => toggleRow(t.transaction_id, v)}
                  locked={editsLocked} onEdit={() => startEdit(t)} onDelete={() => deleteTxn.mutate(t)}
                  canPair={canPair} onPair={() => setPairing(t)}
                  onUnpair={() => unpair.mutate(t.transaction_id)} unpairing={unpair.isPending}
                  onSplit={() => setSplitting(t)} onUnsplit={() => unsplit.mutate(t)} unsplitting={unsplit.isPending}
                  onAsk={canAsk && openProfile ? () => setAsking(t) : undefined}
                  showSync={showSync} underDay={byDay}
                />
              )}
              </Fragment>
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
      {!readOnly && (
        <RenameDialog
          open={renaming} rows={(transactions.data ?? []).filter((t) => selected.has(t.transaction_id))}
          onClose={() => setRenaming(false)} onDone={() => { setRenaming(false); setSelected(new Set()); }}
        />
      )}
      {canAsk && <AskChangeDialog txn={asking} profile={openProfile} onClose={() => setAsking(null)} />}
    </>
  );
}
