import { useEffect, useMemo, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { monthSpan, yearBounds } from './dates';
import { CURRENT_MONTH, CURRENT_YEAR, buildQueryParams } from './transactionRows';
import type { SavedView, SearchParseResult, ViewFilters } from './types';
import type { AmountRange } from '@/components/AmountFilter';
import type { Period } from '@/components/SpendingMap';

/** What the Transactions page shows: the filters, and the query they make. */
export function useTransactionFilters() {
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
  const [applied, setApplied] = useState(filters);
  useEffect(() => {
    const timer = setTimeout(() => setApplied(filters), 250);
    return () => clearTimeout(timer);
  }, [filters]);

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

  function showAllTime() {
    setYear(''); setMonth(''); setDates({ from: '', to: '' });
  }

  /** From and to days; without them it's this month again, rather than everything. */
  function showDates(from: string, to: string) {
    setDates({ from, to });
    setYear(from || to ? '' : CURRENT_YEAR); setMonth(from || to ? '' : CURRENT_MONTH);
  }

  /** Whenever they were made: opens on all time, narrow it from there. */
  function toggleNotSynced() {
    if (!notSynced) showAllTime();
    setNotSynced(!notSynced);
  }

  function clearNarrowing() {
    setCategory([]); setCategoryExclude(false);
    setAccount([]); setAccountExclude(false);
    setType(''); setSearch(''); setAmount({ min: '', max: '' });
  }

  // The Dashboard opens a day, week, month or year here, or one category of
  // it; an Ask answer opens its own rows: its categories (or all but them,
  // exclude=1), type, search word and amounts (min, max) too, or all time (all=1).
  const [params, setParams] = useSearchParams();
  const [from, to] = [params.get('from'), params.get('to')];
  const categories = params.getAll('category');
  const [kind, words] = [params.get('type'), params.get('q')];
  const [least, most] = [params.get('min'), params.get('max')];
  const linkNarrows = categories.length > 0 || !!kind || !!words || !!least || !!most;
  const opened = linkNarrows || (from && to) || params.get('all') ? params.toString() : '';
  const [taken, setTaken] = useState('');
  if (opened && opened !== taken) {
    setTaken(opened);
    if (linkNarrows) {
      clearNarrowing();
      if (categories.length) { setCategory(categories); setCategoryExclude(params.get('exclude') === '1'); }
      if (kind) setType(kind);
      if (words) setSearch(words);
      if (least || most) setAmount({ min: least ?? '', max: most ?? '' });
    }
    if (from && to) showPeriod({ date_from: from, date_to: to }); else showAllTime();
  }
  useEffect(() => {
    if (opened) setParams({}, { replace: true });
  }, [opened, setParams]);

  /** Back to how the page opens: everything of this month. */
  function reset() {
    setYear(CURRENT_YEAR); setMonth(CURRENT_MONTH); setDates({ from: '', to: '' });
    clearNarrowing();
    setNotSynced(false);
  }

  /** What a saved view keeps: the kind of transaction, not the time. */
  function snapshot(): ViewFilters {
    return { year: '', month: '', category, categoryExclude, account, accountExclude, type, search, amountMin: amount.min, amountMax: amount.max };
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

  /** The filters AI search read from a sentence. */
  function applyParsed(parsed: SearchParseResult) {
    if (parsed.date_from && parsed.date_to) showPeriod({ date_from: parsed.date_from, date_to: parsed.date_to });
    else { showAllTime(); setDates({ from: parsed.date_from ?? '', to: parsed.date_to ?? '' }); }
    setAmount({ min: String(parsed.amount_min ?? ''), max: String(parsed.amount_max ?? '') });
    setCategory(parsed.category); setCategoryExclude(parsed.category_exclude);
    setAccount(parsed.account); setAccountExclude(parsed.account_exclude);
    setType(parsed.type); setSearch(parsed.search);
  }

  const narrowed = !!(category.length || account.length || type || search || amount.min || amount.max);
  const changed = narrowed || notSynced || year !== CURRENT_YEAR || month !== CURRENT_MONTH || !!dates.from || !!dates.to;

  return {
    category, setCategory, categoryExclude, setCategoryExclude,
    account, setAccount, accountExclude, setAccountExclude,
    type, setType, search, setSearch, amount, setAmount, notSynced,
    when: { year, month, ...dates },
    applied, narrowed, changed,
    showPeriod, showAllTime, showDates, toggleNotSynced, reset, snapshot, applyView, applyParsed,
  };
}
