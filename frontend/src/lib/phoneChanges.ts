import type { ChangeFields } from './types';

export const CHANGE_LABELS: Record<keyof ChangeFields, string> = { date: 'Date', description: 'Description', amount: 'Amount', category: 'Category' };

/** The fields an edit changes, in the order they show. */
export function changedFields(before: ChangeFields, after: ChangeFields): (keyof ChangeFields)[] {
  return (Object.keys(CHANGE_LABELS) as (keyof ChangeFields)[]).filter((k) => before[k] !== after[k]);
}
