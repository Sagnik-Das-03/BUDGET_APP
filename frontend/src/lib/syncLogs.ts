import type { SyncLogEntry } from './types/sync';

export type LogZone = 'local' | 'utc';
export type LogSortKey = 'time' | 'level' | 'message';
export interface LogSort { key: LogSortKey; dir: 'asc' | 'desc' }

const LEVEL_RANK: Record<string, number> = { info: 0, warn: 1, error: 2 };

// The zone is always written next to the time ("IST", "UTC"), so a time is
// never read in the wrong one.
export function logTime(timestamp: string, zone: LogZone, locale?: string): string {
  return new Intl.DateTimeFormat(locale, {
    day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit', second: '2-digit',
    timeZoneName: 'short', ...(zone === 'utc' ? { timeZone: 'UTC' } : {}),
  }).format(new Date(timestamp));
}

// This browser's zone, as the toggle names it ("IST" or "GMT+5:30").
export function localZoneName(locale?: string): string {
  const part = new Intl.DateTimeFormat(locale, { timeZoneName: 'short' })
    .formatToParts(new Date()).find((p) => p.type === 'timeZoneName');
  // Already UTC here: "Local", so the two buttons never say the same.
  return !part?.value || part.value === 'UTC' ? 'Local' : part.value;
}

export function findLogs(rows: SyncLogEntry[], search: string, sort: LogSort): SyncLogEntry[] {
  const words = search.trim().toLowerCase().split(/\s+/).filter(Boolean);
  const found = words.length
    ? rows.filter((r) => { const text = `${r.level} ${r.message}`.toLowerCase(); return words.every((w) => text.includes(w)); })
    : rows.slice();
  const sign = sort.dir === 'asc' ? 1 : -1;
  const time = (r: SyncLogEntry) => new Date(r.timestamp).getTime();
  return found.sort((a, b) => {
    const by = sort.key === 'time' ? time(a) - time(b)
      : sort.key === 'level' ? (LEVEL_RANK[a.level] ?? 0) - (LEVEL_RANK[b.level] ?? 0)
        : a.message.localeCompare(b.message);
    return sign * by || time(b) - time(a);  // ties: newest first
  });
}
