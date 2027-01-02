import type { AskCard } from './types';

/** The same rows on the Transactions page (lib/useTransactionFilters.ts reads these). */
export function transactionsLink(search: NonNullable<AskCard['search']>): string {
  const params = new URLSearchParams();
  if (search.from && search.to) { params.set('from', search.from); params.set('to', search.to); }
  const categories = search.categories.length ? search.categories : search.exclude_categories;
  for (const c of categories) params.append('category', c);
  if (!search.categories.length && search.exclude_categories.length) params.set('exclude', '1');
  if (search.transaction_type) params.set('type', search.transaction_type);
  if (search.keyword) params.set('q', search.keyword);
  if (search.amount_min != null) params.set('min', String(search.amount_min));
  if (search.amount_max != null) params.set('max', String(search.amount_max));
  if (!params.toString()) params.set('all', '1');
  return `/transactions?${params}`;
}
