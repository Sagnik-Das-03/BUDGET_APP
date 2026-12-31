/** Google Sheets sync, backups, and settings of a profile. */
import type { Feature } from './account';

/** The daily backup to a drive (backend/app/backup.py). */
export interface BackupStatus {
  folder: string | null;
  drive_found: boolean;
  last_at: string | null;
  last_error: string;
  /** Since the last good backup; null: never. */
  days_since: number | null;
  /** Day folders on the drive, newest first. */
  kept: string[];
  keep: number;
  /** USB drives plugged in now (admin only). */
  drives?: string[];
  /** Newest first: each backup, failure, and a day skipped because the drive wasn't connected. */
  log: { at: string; result: 'ok' | 'skipped' | 'failed'; message: string }[];
  /** Backups are locked with this public key ("age1…"); the private key is never kept. */
  public_key: string | null;
  /** The private key was pasted back once: until then backups wait. */
  key_checked: boolean;
  key_made_at: string | null;
  /** Day folders on the drive from before the key: anyone with the drive can read them. */
  unlocked_days: number;
}

export interface SyncStatus {
  state: 'not_configured' | 'off' | 'idle' | 'syncing' | 'error' | 'rate_limited';
  off: boolean; // switched off for this profile: it finishes a round already running
  started_at: string | null;
  transactions_synced_at: string | null; // the rest of a cycle only redraws the Sheet's report tabs
  last_synced_at: string | null; // when the last whole cycle ended
  steps: SyncStep[]; // of the cycle running now, or the last one
  google_wait_seconds: number; // >0 while held back by Google's calls-per-minute limit
  waiting: number; // changes not sent yet
  conflicts: number;
  last_summary: Record<string, unknown> | null;
  last_error: string | null;
}

export interface SyncStep {
  key: 'pull' | 'push' | 'tidy' | 'months' | 'reports' | 'tab_order';
  state: 'waiting' | 'running' | 'done' | 'skipped' | 'failed';
  error?: string;
  done?: number; // report tabs, or rows when there are many to send
  total?: number;
  paused?: boolean;
  created?: number; // pull
  updated?: number;
  pushed?: number; // push
}

export interface SyncLogEntry {
  timestamp: string;
  level: 'info' | 'warn' | 'error';
  message: string;
}

export interface ConflictRow {
  transaction_id: string;
  app_value: {
    date: string; description: string; amount: number; transaction_type: string;
    category: string; account: string; notes: string | null;
  };
  sheet_value: {
    date: string; description: string; amount: number; transaction_type: string;
    category: string; account: string; notes: string | null; deleted?: boolean;
  } | null;
}

export interface Currency {
  code: string;
  symbol: string;
  /** The locale whose digit grouping it uses: 1,00,000 or 100,000. */
  grouping: string;
}

export interface CurrencySetting extends Currency {
  options: { code: string; name: string; symbol: string }[];
}

export interface ChartPalette {
  income: string;
  expenses: string;
  net: string;
  goal: string;
  sip: string;
  cash_savings: string;
}

export interface SyncConfig {
  credentials_configured: boolean;
  has_own_credentials: boolean;
  credentials_client_email: string | null;
  // The key the linked phone reads this profile's Sheet with.
  reader_client_email: string | null;
  /** The account's own keys (whose email), used by every profile of it in place of their own. */
  account_keys: { writer: string | null; reader: string | null };
  // The account this profile belongs to, if any.
  account: string | null;
  // The Sheet that lists the profiles for the phone: its own two keys.
  google_spreadsheet_id: string;
  sync_interval_seconds: number;
  sync_interval_default: number;
  sync_interval_min: number;
  sheet_sort_descending: boolean;
  period_tab_sort_descending: boolean;
  // true only on the phone's server: hides every editing control.
  read_only: boolean;
  // backend/app/core/features.yaml, already resolved for the host we're talking to.
  features: Record<Feature, boolean>;
}
