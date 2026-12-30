/** Settings, one group of cards at a time. `onPhone`: has something to show
 *  on the phone's read-only copy. */
export const SETTINGS_TABS = [
  { id: 'sync', label: 'Sync', onPhone: false },
  { id: 'budgets', label: 'Budgets & goal', onPhone: true },
  { id: 'categories', label: 'Categories & KPIs', onPhone: true },
  { id: 'appearance', label: 'Appearance', onPhone: false },
  { id: 'accounts', label: 'Bank accounts', onPhone: true },
  { id: 'data', label: 'Data', onPhone: false },
  { id: 'device', label: 'This device', onPhone: true },
];
