import { useQuery } from '@tanstack/react-query';
import { useMemo, useState } from 'react';
import { ArrowDown, ArrowUp, ChevronLeft, ChevronRight, ScrollText, Search } from 'lucide-react';
import { api } from '../lib/api';
import { findLogs, localZoneName, logTime, type LogSort, type LogSortKey, type LogZone } from '../lib/syncLogs';
import { useLocalStorage } from '../lib/useLocalStorage';
import { useResizableWidth } from '../lib/useResizableWidth';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { ToggleGroup, ToggleGroupItem } from '@/components/ui/toggle-group';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { Sheet, SheetContent, SheetHeader, SheetTitle, SheetDescription, SheetTrigger } from '@/components/ui/sheet';
import { ResizeHandle } from '@/components/ui/resize-handle';

const LEVEL_VARIANT: Record<string, 'secondary' | 'destructive' | 'outline'> = {
  info: 'secondary', warn: 'outline', error: 'destructive',
};

const PAGE_SIZE_OPTIONS = [25, 50, 100];

// LogsTable only mounts while the drawer is open (Radix's Dialog.Content -
// which Sheet is built on - isn't rendered in the DOM at all when closed),
// so the 15s polling interval starts/stops with it automatically rather
// than running in the background when nobody's looking at it.
export function LogsDrawer({ trigger }: { trigger: React.ReactNode }) {
  const { width, onDragStart } = useResizableWidth('budget_tracker.logsDrawerWidth', 576);

  return (
    <Sheet>
      <SheetTrigger asChild>{trigger}</SheetTrigger>
      <SheetContent side="right" className="flex flex-col" style={{ width, maxWidth: '95vw' }}>
        <ResizeHandle onMouseDown={onDragStart} />
        <SheetHeader>
          <SheetTitle className="flex items-center gap-2">
            <ScrollText className="size-4" /> Sync logs
          </SheetTitle>
          <SheetDescription>Recent sync activity. Click a column to sort by it.</SheetDescription>
        </SheetHeader>
        <LogsTable />
      </SheetContent>
    </Sheet>
  );
}

function LogsTable() {
  const logs = useQuery({ queryKey: ['syncLogs'], queryFn: () => api.syncLogs(), refetchInterval: 15000 });
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useLocalStorage('budget_tracker.logsPageSize', 50);
  const [zone, setZone] = useLocalStorage<LogZone>('budget_tracker.logsZone', 'local');
  const [sort, setSort] = useLocalStorage<LogSort>('budget_tracker.logsSort', { key: 'time', dir: 'desc' });
  const [search, setSearch] = useState('');
  const here = useMemo(() => localZoneName(), []);

  const rows = useMemo(() => findLogs(logs.data ?? [], search, sort), [logs.data, search, sort]);
  const totalPages = Math.max(1, Math.ceil(rows.length / pageSize));
  const currentPage = Math.min(page, totalPages);
  const pagedRows = rows.slice((currentPage - 1) * pageSize, currentPage * pageSize);

  const sortBy = (key: LogSortKey) => {
    setSort(sort.key === key ? { key, dir: sort.dir === 'asc' ? 'desc' : 'asc' } : { key, dir: key === 'message' ? 'asc' : 'desc' });
    setPage(1);
  };
  const header = (key: LogSortKey, label: string) => (
    <TableHead aria-sort={sort.key === key ? (sort.dir === 'asc' ? 'ascending' : 'descending') : 'none'}>
      <button type="button" className="inline-flex items-center gap-1 hover:text-foreground" onClick={() => sortBy(key)}>
        {label}
        {sort.key === key && (sort.dir === 'asc' ? <ArrowUp className="size-3" /> : <ArrowDown className="size-3" />)}
      </button>
    </TableHead>
  );

  return (
    <>
      <div className="flex flex-wrap items-center gap-2 px-4">
        <div className="relative min-w-40 flex-1">
          <Search className="pointer-events-none absolute left-2.5 top-1/2 size-3.5 -translate-y-1/2 text-muted-foreground" />
          <Input value={search} onChange={(e) => { setSearch(e.target.value); setPage(1); }} placeholder="Search the logs"
            aria-label="Search the logs" className="h-8 pl-8 text-sm" />
        </div>
        <ToggleGroup type="single" variant="outline" size="sm" value={zone} aria-label="Times in"
          onValueChange={(v) => { if (v) setZone(v as LogZone); }}>
          <ToggleGroupItem value="local" className="px-2.5 text-xs">{here}</ToggleGroupItem>
          <ToggleGroupItem value="utc" className="px-2.5 text-xs">UTC</ToggleGroupItem>
        </ToggleGroup>
      </div>
      <div className="min-h-0 flex-1 overflow-y-auto px-4">
        <Table>
          <TableHeader>
            <TableRow>{header('time', 'Time')}{header('level', 'Level')}{header('message', 'Message')}</TableRow>
          </TableHeader>
          <TableBody>
            {!pagedRows.length ? (
              <TableRow><TableCell colSpan={3}>
                <div className="py-8 text-center text-sm text-muted-foreground">
                  {logs.data?.length ? 'No log matches that search.' : 'No sync activity yet.'}
                </div>
              </TableCell></TableRow>
            ) : pagedRows.map((r, i) => (
              <TableRow key={`${r.timestamp}-${i}`}>
                <TableCell className="whitespace-nowrap">{logTime(r.timestamp, zone)}</TableCell>
                <TableCell><Badge variant={LEVEL_VARIANT[r.level] ?? 'secondary'}>{r.level}</Badge></TableCell>
                <TableCell className="break-words">{r.message}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </div>

      {!!rows.length && (
        <div className="flex flex-wrap items-center justify-between gap-2 border-t px-4 py-3 text-xs text-muted-foreground">
          <div className="flex items-center gap-2">
            <span>
              {(currentPage - 1) * pageSize + 1}–{Math.min(currentPage * pageSize, rows.length)} of {rows.length}
            </span>
            <Select value={String(pageSize)} onValueChange={(v) => { setPageSize(Number(v)); setPage(1); }}>
              <SelectTrigger size="sm" className="w-[100px] text-xs"><SelectValue /></SelectTrigger>
              <SelectContent>
                {PAGE_SIZE_OPTIONS.map((n) => <SelectItem key={n} value={String(n)}>{n} / page</SelectItem>)}
              </SelectContent>
            </Select>
          </div>
          <div className="flex items-center gap-1.5">
            <Button variant="outline" size="sm" className="h-7 px-2" disabled={currentPage <= 1} onClick={() => setPage((p) => Math.max(1, p - 1))}>
              <ChevronLeft className="size-3.5" />
            </Button>
            <span>Page {currentPage} of {totalPages}</span>
            <Button variant="outline" size="sm" className="h-7 px-2" disabled={currentPage >= totalPages} onClick={() => setPage((p) => Math.min(totalPages, p + 1))}>
              <ChevronRight className="size-3.5" />
            </Button>
          </div>
        </div>
      )}
    </>
  );
}
