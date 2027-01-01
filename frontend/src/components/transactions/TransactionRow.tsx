import { useRef } from 'react';
import { ArrowLeftRight, Ellipsis, Pencil, Scissors, Trash2, Undo2 } from 'lucide-react';
import { fmtMoneyExact } from '@/lib/format';
import { dayLabel } from '@/lib/dates';
import { ANY, SYNC_VARIANT, type EditDraft } from '@/lib/transactionRows';
import type { Category, Transaction } from '@/lib/types';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Checkbox } from '@/components/ui/checkbox';
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuSeparator, DropdownMenuTrigger } from '@/components/ui/dropdown-menu';
import { Input } from '@/components/ui/input';
import { TableCell, TableRow } from '@/components/ui/table';
import { ShortDescription } from '../ShortDescription';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { cn } from '@/lib/utils';

/** Money in is green with a "+"; money out is plain, as most of the rows are. */
export function Amount({ t }: { t: Transaction }) {
  return t.transaction_type === 'Income'
    ? <span className="text-emerald-700 dark:text-emerald-400">+{fmtMoneyExact(t.amount)}</span>
    : <>{fmtMoneyExact(t.amount)}</>;
}

/** One row of the table as it is shown. The buttons only appear where editing is possible:
 * Edit, and the rest (split, transfer, delete) in a menu, so the table isn't a column of buttons. */
export function TransactionRow({
  t, readOnly, selected, onSelect, locked, onEdit, onDelete, canPair, onPair, onUnpair, unpairing, onSplit, onUnsplit, unsplitting, onAsk,
  showSync = true, underDay = false,
}: {
  t: Transaction;
  readOnly: boolean;
  selected: boolean;
  onSelect: (checked: boolean) => void;
  locked: boolean;
  onEdit: () => void;
  onDelete: () => void;
  canPair: boolean;
  onPair: () => void;
  onUnpair: () => void;
  unpairing: boolean;
  onSplit: () => void;
  onUnsplit: () => void;
  unsplitting: boolean;
  /** On the phone: ask the desktop to change or delete it. Not for splits or transfers. */
  onAsk?: () => void;
  /** Without a Google Sheet nothing syncs: no Sync column. */
  showSync?: boolean;
  /** Under its day's heading: the date is there already. */
  underDay?: boolean;
}) {
  const isPart = !!t.split_of;
  // A dialog opened from the menu gives focus back to what had it as it
  // opened (lib/useReturnFocus.ts): the row's More button, not the menu item
  // that is gone by then. The closing menu then leaves focus where it is.
  const more = useRef<HTMLButtonElement>(null);
  const dialogFromMenu = useRef(false);
  const afterMenu = (open: () => void) => () => {
    dialogFromMenu.current = true;
    setTimeout(() => { more.current?.focus(); open(); }, 0);
  };
  return (
    <TableRow data-state={selected ? 'selected' : undefined}>
      {!readOnly && (
        <TableCell className="pl-6">
          <Checkbox checked={selected} onCheckedChange={(v) => onSelect(v === true)} aria-label={`Select ${t.description}`} />
        </TableCell>
      )}
      <TableCell className={cn('whitespace-nowrap text-muted-foreground', readOnly && 'pl-6', underDay && 'hidden md:table-cell')} title={t.date}>
        {underDay ? <span className="sr-only">{dayLabel(t.date)}</span> : dayLabel(t.date)}
      </TableCell>
      <TableCell className="max-w-[380px] whitespace-normal break-words">
        <ShortDescription full={t.description} short={t.short_description} />
        {/* A phone has no Category, Bank account and Type columns: room for the amount. The category stays. */}
        <div className="text-xs text-muted-foreground md:hidden">{t.category}</div>
      </TableCell>
      <TableCell className="hidden md:table-cell">
        {t.category}
        {t.transfer_profile && (
          <div className="text-xs text-muted-foreground">
            {t.transaction_type === 'Expense' ? 'to' : 'from'} {t.transfer_profile}
          </div>
        )}
        {isPart && (
          <div className="text-xs text-muted-foreground">
            part {t.split_part} of {t.split_parts} · {fmtMoneyExact(t.split_total)}
          </div>
        )}
      </TableCell>
      <TableCell className="hidden md:table-cell">{t.account}</TableCell>
      <TableCell className="text-right whitespace-nowrap tabular-nums">
        <Amount t={t} />
        {readOnly && onAsk && !isPart && !t.transfer_profile && (
          <Button variant="ghost" size="sm" className="ml-1" onClick={onAsk} aria-label={`Change ${t.description}`} title="Ask the desktop to change or delete it">
            <Pencil className="size-4" />
          </Button>
        )}
      </TableCell>
      {!readOnly && (
        <>
          {showSync && (
            <TableCell className="hidden md:table-cell">
              {t.sync_status !== 'synced' && <Badge variant={SYNC_VARIANT[t.sync_status] ?? 'secondary'}>{t.sync_status}</Badge>}
            </TableCell>
          )}
          <TableCell className="whitespace-nowrap pr-4 text-right">
            <Button variant="ghost" size="sm" disabled={locked} onClick={onEdit} aria-label={`Edit ${t.description}`} title="Edit">
              <Pencil className="size-4" />
            </Button>
            <DropdownMenu modal={false} onOpenChange={(open) => { if (open) dialogFromMenu.current = false; }}>
              <DropdownMenuTrigger asChild>
                <Button ref={more} variant="ghost" size="sm" className="ml-0.5" disabled={locked} aria-label={`More for ${t.description}`} title="More">
                  <Ellipsis className="size-4" />
                </Button>
              </DropdownMenuTrigger>
              <DropdownMenuContent align="end" onCloseAutoFocus={(e) => { if (dialogFromMenu.current) e.preventDefault(); }}>
                {isPart ? (
                  <DropdownMenuItem disabled={unsplitting} onSelect={onUnsplit}
                    title="One row again, with its first category; the other parts go to the Trash">
                    <Undo2 /> Unsplit
                  </DropdownMenuItem>
                ) : !t.transfer_profile && (
                  <DropdownMenuItem onSelect={afterMenu(onSplit)} title="Split into parts with their own categories">
                    <Scissors /> Split
                  </DropdownMenuItem>
                )}
                {canPair && !isPart && (t.transfer_profile ? (
                  <DropdownMenuItem disabled={unpairing} onSelect={onUnpair}
                    title={`Puts both sides back as they were, here and in ${t.transfer_profile}`}>
                    <ArrowLeftRight /> Not a transfer
                  </DropdownMenuItem>
                ) : (
                  <DropdownMenuItem onSelect={afterMenu(onPair)}><ArrowLeftRight /> Mark as transfer</DropdownMenuItem>
                ))}
                <DropdownMenuSeparator />
                <DropdownMenuItem variant="destructive" onSelect={onDelete}><Trash2 /> Delete</DropdownMenuItem>
              </DropdownMenuContent>
            </DropdownMenu>
          </TableCell>
        </>
      )}
    </TableRow>
  );
}

/** The same row while it is being changed. */
export function EditTransactionRow({ t, draft, onChange, categories, valid, saving, error, onSave, onCancel, showSync = true }: {
  t: Transaction;
  showSync?: boolean;
  draft: EditDraft;
  onChange: (draft: EditDraft) => void;
  categories: Category[];
  valid: boolean;
  saving: boolean;
  error: Error | null;
  onSave: () => void;
  onCancel: () => void;
}) {
  const account = (
    <Input type="text" value={draft.account} aria-label="Bank account"
      onChange={(e) => onChange({ ...draft, account: e.target.value })} className="w-28" />
  );
  // One side of a transfer: its category and type stay ("Not a transfer" first);
  // a new date or amount changes on the other side too (transfers.follow).
  const transfer = t.transfer_profile;
  const type = (
    <Select disabled={!!transfer} value={draft.transaction_type} onValueChange={(v) => onChange({ ...draft, transaction_type: v })}>
      <SelectTrigger size="sm" className="w-[110px]" aria-label="Type"><SelectValue /></SelectTrigger>
      <SelectContent>
        <SelectItem value="Expense">Expense</SelectItem>
        <SelectItem value="Income">Income</SelectItem>
      </SelectContent>
    </Select>
  );
  const category = (
    <Select disabled={!!transfer} value={draft.category || ANY} onValueChange={(v) => onChange({ ...draft, category: v === ANY ? '' : v })}>
      <SelectTrigger size="sm" className="w-[150px]" aria-label="Category"><SelectValue placeholder="Category…" /></SelectTrigger>
      <SelectContent>
        <SelectItem value={ANY}>Category…</SelectItem>
        {categories.filter((c) => !c.is_transfer || c.name === draft.category).map((c) => <SelectItem key={c.id} value={c.name}>{c.name}</SelectItem>)}
      </SelectContent>
    </Select>
  );
  return (
    <TableRow data-state="selected">
      <TableCell className="pl-6" />
      <TableCell>
        <Input type="date" aria-label="Date" value={draft.date}
          onChange={(e) => onChange({ ...draft, date: e.target.value })} className="w-40" />
      </TableCell>
      <TableCell>
        <Input type="text" aria-label="Description" value={draft.description}
          onChange={(e) => onChange({ ...draft, description: e.target.value })}
          className="min-w-[160px]" />
        {transfer && <p className="mt-1 text-xs text-muted-foreground">A new date or amount changes in {transfer} too.</p>}
        {/* A phone has no Category, Bank account and Type columns: the same fields here. */}
        <div className="mt-1.5 space-y-1.5 md:hidden">{category}{account}{type}</div>
      </TableCell>
      <TableCell className="hidden md:table-cell">{category}</TableCell>
      <TableCell className="hidden md:table-cell">{account}</TableCell>
      <TableCell>
        <Input type="number" aria-label="Amount" step="0.01" value={draft.amount}
          onChange={(e) => onChange({ ...draft, amount: e.target.value })} className="ml-auto w-28 text-right" />
        {/* Money in or out: with the amount, as the table has no Type column. */}
        <div className="mt-1.5 hidden justify-end md:flex">{type}</div>
      </TableCell>
      {showSync && <TableCell className="hidden md:table-cell"><Badge variant={SYNC_VARIANT[t.sync_status] ?? 'secondary'}>{t.sync_status}</Badge></TableCell>}
      <TableCell className="whitespace-nowrap">
        <Button size="sm" disabled={!valid || saving} onClick={onSave}>
          {saving ? 'Saving…' : 'Save'}
        </Button>
        <Button variant="outline" size="sm" className="ml-1.5" onClick={onCancel}>Cancel</Button>
        {error && <div className="mt-1 text-xs text-destructive">{error.message}</div>}
      </TableCell>
    </TableRow>
  );
}
