import type { TransferFlow } from '../lib/types';

/** Money moved between profiles, one row per sender and receiver, the
 *  largest first: the easiest to read, and the one that fits a phone. */
export function TransferPairs({ flows, colorOf, money }: {
  flows: TransferFlow[]; colorOf: (name: string) => string; money: (v: number) => string;
}) {
  const rows = [...flows].sort((a, b) => b.total - a.total);
  const top = rows[0]?.total || 1;
  const dot = (name: string) => <span className="inline-block size-2.5 shrink-0 rounded-full" style={{ background: colorOf(name) }} aria-hidden />;
  return (
    <ul className="flex flex-col gap-3 text-sm">
      {rows.map((f) => (
        <li key={`${f.from}>${f.to}`} title={f.items.map((i) => `${i.date}  ${i.description}  ${money(i.amount)}`).join('\n')}>
          <div className="flex items-center justify-between gap-3">
            <span className="flex min-w-0 items-center gap-1.5">
              {dot(f.from)}<span className="truncate">{f.from}</span>
              <span className="text-muted-foreground" aria-label="sent to">→</span>
              {dot(f.to)}<span className="truncate">{f.to}</span>
            </span>
            <span className="shrink-0 tabular-nums">
              {money(f.total)} <span className="text-xs text-muted-foreground">· {f.count} transfer{f.count === 1 ? '' : 's'}</span>
            </span>
          </div>
          <div className="mt-1.5 h-2 overflow-hidden rounded-full bg-muted">
            <div className="h-full rounded-full" style={{
              width: `${(f.total / top) * 100}%`,
              background: `linear-gradient(to right, ${colorOf(f.from)}, ${colorOf(f.to)})`,
            }} />
          </div>
        </li>
      ))}
    </ul>
  );
}
