import { ArrowDown, ArrowUp, ArrowUpDown } from 'lucide-react';

export function SortButton({ label, dir, onClick }: { label: string; dir: 'asc' | 'desc' | null; onClick: () => void }) {
  const Arrow = dir === 'asc' ? ArrowUp : dir === 'desc' ? ArrowDown : ArrowUpDown;
  return (
    <button type="button" title={`Sort by ${label.toLowerCase()}`} className="inline-flex items-center gap-1 hover:text-foreground" onClick={onClick}>
      {label} <Arrow className={dir ? 'size-3' : 'size-3 opacity-40'} aria-hidden />
    </button>
  );
}
