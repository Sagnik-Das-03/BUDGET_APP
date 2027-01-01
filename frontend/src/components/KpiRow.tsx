import {
  DndContext, type DragEndEvent, closestCenter,
} from '@dnd-kit/core';
import {
  SortableContext, arrayMove, rectSortingStrategy, useSortable,
} from '@dnd-kit/sortable';
import { CSS } from '@dnd-kit/utilities';
import { useNavigate } from 'react-router-dom';
import { EyeOff, Info, Settings, X } from 'lucide-react';
import { MASK } from '../lib/mask';
import { useLocalStorage } from '../lib/useLocalStorage';
import { useTileSensors } from '../lib/useTileSensors';
import { Card } from '@/components/ui/card';
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip';
import { cn } from '@/lib/utils';

export interface KpiTileData {
  id: string;
  label: string;
  value: string;
  /** Plain-English explanation of what this KPI means and how it's computed - shown in a hover tooltip. */
  description?: string;
  /** 'met' or 'behind' colours the value; the same goes for `sub`. */
  className?: string;
  sub?: { text: string; className?: string };
  /** Where the tile's gear icon goes to edit it (custom KPIs) - no gear when unset. */
  editHref?: string;
}

const TONE: Record<string, string> = { met: 'text-emerald-700 dark:text-emerald-400', behind: 'text-destructive' };

// The first row reads larger: the grid has 2, 3, 4 or 6 columns by screen width,
// so which places make the first row follows the same breakpoints.
const FIRST_ROW = ['text-xl', 'text-xl', 'sm:text-xl', 'lg:text-xl', 'xl:text-xl', 'xl:text-xl'];

function SortableTile({
  tile, revealed, onHide, place,
}: {
  tile: KpiTileData;
  revealed: boolean;
  place: number;
  onHide: (id: string) => void;
}) {
  // It holds its own info button, so it can't be a button itself: a group,
  // still reached and moved with the keyboard.
  const { attributes, listeners, setNodeRef, transform, transition, isDragging } = useSortable(
    { id: tile.id, attributes: { role: 'group', roleDescription: 'tile you can move' } });
  const navigate = useNavigate();
  const style = {
    transform: CSS.Transform.toString(transform),
    transition,
  };
  return (
    <div
      ref={setNodeRef}
      style={style}
      className={cn('group relative min-w-0 cursor-grab rounded-md select-none active:cursor-grabbing', isDragging && 'z-10 bg-card opacity-60 shadow-lg')}
      {...attributes}
      {...listeners}
    >
      <div className="flex items-center gap-1 text-xs text-muted-foreground">
        <span className="truncate">{tile.label}</span>
        {tile.description && (
          <Tooltip>
            <TooltipTrigger
              onPointerDown={(e) => e.stopPropagation()}
              className="shrink-0 text-muted-foreground/50 hover:text-muted-foreground"
              aria-label={`What is ${tile.label}?`}
            >
              <Info className="size-3" />
            </TooltipTrigger>
            <TooltipContent>{tile.description}</TooltipContent>
          </Tooltip>
        )}
        {tile.editHref && (
          <button
            type="button"
            onPointerDown={(e) => e.stopPropagation()}
            onClick={(e) => { e.stopPropagation(); navigate(tile.editHref!); }}
            className="shrink-0 text-muted-foreground/50 transition-colors hover:text-foreground"
            title={`Edit ${tile.label}`}
            aria-label={`Edit ${tile.label}`}
          >
            <Settings className="size-3" />
          </button>
        )}
        <button
          type="button"
          onPointerDown={(e) => e.stopPropagation()}
          onClick={(e) => { e.stopPropagation(); onHide(tile.id); }}
          className="ml-auto shrink-0 text-muted-foreground/0 transition-colors group-hover:text-muted-foreground/60 hover:text-destructive! focus-visible:text-muted-foreground [@media(hover:none)]:hidden"
          title={`Hide ${tile.label}`}
          aria-label={`Hide ${tile.label} tile`}
        >
          <EyeOff className="size-3" />
        </button>
      </div>
      <div className={cn('truncate text-base font-semibold tabular-nums', FIRST_ROW[place], revealed && TONE[tile.className ?? ''])}>{revealed ? tile.value : MASK}</div>
      {tile.sub && (
        <div
          className={cn('truncate text-xs', TONE[tile.sub.className ?? ''] ?? 'text-muted-foreground')}
          title={revealed ? tile.sub.text : undefined}
        >
          {revealed ? tile.sub.text : MASK}
        </div>
      )}
    </div>
  );
}

/** Every figure in one compact block, in the order you drag them to. */
export function KpiRow({ tiles, revealed }: { tiles: KpiTileData[]; revealed: boolean }) {
  const [order, setOrder] = useLocalStorage<string[]>('dashboard.kpiOrder', tiles.map((t) => t.id));
  const [hidden, setHidden] = useLocalStorage<string[]>('dashboard.kpiHidden', []);
  const sensors = useTileSensors();

  const orderedIds = order.filter((id) => tiles.some((t) => t.id === id));
  tiles.forEach((t) => { if (!orderedIds.includes(t.id)) orderedIds.push(t.id); });
  const visibleIds = orderedIds.filter((id) => !hidden.includes(id));
  const ordered = visibleIds.map((id) => tiles.find((t) => t.id === id)!).filter(Boolean);
  const hiddenTiles = tiles.filter((t) => hidden.includes(t.id));

  function hideTile(id: string) {
    if (!hidden.includes(id)) setHidden([...hidden, id]);
  }
  function unhideTile(id: string) {
    setHidden(hidden.filter((x) => x !== id));
  }

  function handleDragEnd(event: DragEndEvent) {
    const { active, over } = event;
    if (!over || active.id === over.id) return;
    const oldIndex = visibleIds.indexOf(String(active.id));
    const newIndex = visibleIds.indexOf(String(over.id));
    setOrder([...arrayMove(visibleIds, oldIndex, newIndex), ...hidden]);
  }

  return (
    <Card className="mb-5 gap-4 px-5 py-4" role="region" aria-label="All figures">
      <DndContext sensors={sensors} collisionDetection={closestCenter} onDragEnd={handleDragEnd}>
        <SortableContext items={visibleIds} strategy={rectSortingStrategy}>
          <div className="grid grid-cols-2 gap-x-5 gap-y-4 sm:grid-cols-3 lg:grid-cols-4 xl:grid-cols-6">
            {ordered.map((tile, place) => (
              <SortableTile key={tile.id} tile={tile} revealed={revealed} onHide={hideTile} place={place} />
            ))}
          </div>
        </SortableContext>
      </DndContext>
      {hiddenTiles.length > 0 && (
        <div className="flex flex-wrap items-center gap-1.5 border-t pt-3 text-xs text-muted-foreground">
          <span>Hidden:</span>
          {hiddenTiles.map((t) => (
            <button
              key={t.id}
              type="button"
              onClick={() => unhideTile(t.id)}
              className="inline-flex items-center gap-1 rounded-full border px-2 py-0.5 hover:bg-accent"
            >
              {t.label} <X className="size-3" />
            </button>
          ))}
        </div>
      )}
    </Card>
  );
}
