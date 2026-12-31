/** The phone: its queue, inbox and links. */
import type { Currency } from './sync';

interface QueuedTransaction {
  id: string;
  profile: string;
  date: string;
  description: string;
  amount: number;
  transaction_type: 'Income' | 'Expense';
  category: string;
  account: string | null;
  notes: string | null;
  /** Money moved from `profile` to this one: accepting it makes both sides. */
  to_profile?: string;
}

/** What a phone edit can change (backend/app/phone_link/changes.py). */
export interface ChangeFields { date: string; description: string; amount: number; category: string }

/** An edit or a delete asked for on the phone; the desktop always asks first. */
export interface PhoneChange {
  kind: 'edit' | 'delete';
  transaction_id: string;
  /** The row as the phone saw it. */
  before: ChangeFields;
  /** What it should be (edits only). */
  after?: ChangeFields;
}

/** The desktop's side of the phone queue (backend/app/phone_link/desktop.py). */
/** One linked phone, and the logged-in account's place on it. */
export interface LinkedPhone {
  id: string;
  name: string;
  nearby: boolean;
  error: string;
  on_phone: boolean;
  not_on_phone: string[];
}

export interface PhoneInbox {
  /** The first linked phone's name, or '' when none is linked. */
  phone: string;
  /** Every linked phone, oldest first. */
  phones: LinkedPhone[];
  looking: boolean;
  nearby: boolean;
  error: string;
  linking: { name: string; code: string } | null;
  /** Whether the logged-in account's profiles are on the linked phone. */
  on_phone: boolean;
  /** Its profiles the phone doesn't have yet (they go at the next link). */
  not_on_phone: string[];
  /** After an unlink: whether the phone heard it (if not, it keeps its profiles until unlinked there). */
  phone_told?: boolean;
  items: (QueuedTransaction & {
    received_at: number; profile_exists: boolean;
    /** One already in that profile that is probably the same purchase. */
    duplicate: { date: string; description: string } | null;
    /** Its profile's; null once that profile is gone. */
    currency: Currency | null;
    /** An edit or a delete instead of a new transaction (it then has none of the fields above). */
    change?: PhoneChange;
    /** The row here when it was changed since the phone saw it. */
    now?: ChangeFields | null;
    /** Why it can't be made (gone, a split, a transfer); '' when it can. */
    problem?: string;
  })[];
  categories: Record<string, string[]>;
}

export interface NearbyPhone { address: string; name: string }

export type QueueState = 'waiting' | 'sent' | 'delivered' | 'filed' | 'added' | 'declined';

/** The phone's side (backend/app/phone_link/queue.py). */
/** Account settings > Phone: the inbox Sheet the phone adds to (app/phone_link/inbox_sheet.py). */
export interface InboxSheet {
  google: 'key' | 'signin';
  sheet: string | null;
  url: string | null;
  auto: boolean;
  checked_at: number | null;
  error: string;
}

export interface PhoneQueue {
  link: { desktop: string; nearby: boolean; seconds_left: number };
  /** The desktop set up an inbox Sheet: Send goes over the internet. */
  inbox?: boolean;
  profiles: { name: string; currency: Currency; categories: { name: string; is_income: boolean }[]; accounts: string[] }[];
  items: (QueuedTransaction & { state: QueueState; created_at: number; change?: PhoneChange })[];
  /** Repeating payments due by today and not paid yet (backend/app/phone_link/entry.py). */
  due: { profile: string; key: string; description: string; amount: number; category: string;
    transaction_type: 'Income' | 'Expense'; day: number }[];
}
