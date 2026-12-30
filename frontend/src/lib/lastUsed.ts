/** "just now", "5 min ago", "3 h ago", or the date. */
export function lastUsed(seconds: number, now = Date.now()): string {
  const minutes = Math.floor((now - seconds * 1000) / 60000);
  if (minutes < 5) return 'just now';
  if (minutes < 60) return `${minutes} min ago`;
  if (minutes < 24 * 60) return `${Math.floor(minutes / 60)} h ago`;
  return new Date(seconds * 1000).toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' });
}
