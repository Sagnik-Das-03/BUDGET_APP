import type { CSSProperties, ReactNode } from 'react';
import {
  DndContext, type DragEndEvent, closestCenter,
} from '@dnd-kit/core';
import { SortableContext, arrayMove, rectSortingStrategy, useSortable } from '@dnd-kit/sortable';
import { CSS } from '@dnd-kit/utilities';
import { GripVertical } from 'lucide-react';
import { useLocalStorage } from '../lib/useLocalStorage';
import { useTileSensors } from '../lib/useTileSensors';
import { cn } from '@/lib/utils';

export interface SortableGridItem {
  id: string;
  node: ReactNode;
  /** Extra classes on this item's own grid cell - e.g. "md:col-span-2" to span full width. */
  className?: string;
  /** Inline style on this item's own flex/grid cell (the actual flex child
   * dnd-kit animates) - e.g. a per-item flex-basis for drag-to-resize. Merged
   * with (and overridable by) the drag transform this component sets itself. */
  style?: CSSProperties;
}

function SortableTile({
  id, handle, className, style, children,
}: { id: string; handle: boolean; className?: string; style?: CSSProperties; children: ReactNode }) {
  // A whole tile that drags holds its own buttons (an info tip), so it can't
  // be a button itself: a group, still reached and moved with the keyboard.
  const { attributes, listeners, setNodeRef, transform, transition, isDragging } = useSortable(
    { id, attributes: handle ? undefined : { role: 'group', roleDescription: 'tile you can move' } });
  const mergedStyle = { ...style, transform: CSS.Transform.toString(transform), transition };

  // Whole-tile dragging suits inert content (a KPI-style tile with just
  // text) - a dedicated grip handle is for tiles with their own interactive
  // content (chart type toggles, click-to-drill, dropdowns), where spreading
  // the drag listeners over the whole card would swallow those clicks.
  if (!handle) {
    return (
      <div
        ref={setNodeRef} style={mergedStyle} className={cn(isDragging && 'z-10 opacity-40', className)}
        {...attributes} {...listeners}
      >
        {children}
      </div>
    );
  }

  return (
    <div ref={setNodeRef} style={mergedStyle} className={cn('group relative', isDragging && 'z-10 opacity-40 shadow-lg', className)}>
      <button
        type="button"
        className="absolute right-2.5 top-2.5 z-10 cursor-grab rounded p-1 text-muted-foreground/0 transition-colors group-hover:text-muted-foreground/60 hover:bg-accent active:cursor-grabbing"
        aria-label="Drag to reorder"
        {...attributes}
        {...listeners}
      >
        <GripVertical className="size-4" />
      </button>
      {children}
    </div>
  );
}

interface SortableGridProps {
  /** localStorage key this grid's order is saved under - keep it unique per grid. */
  storageKey: string;
  items: SortableGridItem[];
  className?: string;
  /** True for tiles with their own interactive content (charts, dropdowns) -
   * renders a dedicated grip handle instead of making the whole tile a drag source. */
  handle?: boolean;
}

// Generic drag-to-reorder grid, order persisted to localStorage (so it's
// remembered on this device, same as KpiRow's tile order). Any item not
// present in the saved order (a tile added after the user last reordered)
// goes right after the one it follows by default.
export function SortableGrid({ storageKey, items, className, handle = false }: SortableGridProps) {
  const [order, setOrder] = useLocalStorage<string[]>(storageKey, items.map((i) => i.id));
  const sensors = useTileSensors();

  const orderedIds = order.filter((id) => items.some((i) => i.id === id));
  items.forEach((item, i) => {
    if (!orderedIds.includes(item.id)) orderedIds.splice(i ? orderedIds.indexOf(items[i - 1].id) + 1 : 0, 0, item.id);
  });
  const ordered = orderedIds.map((id) => items.find((i) => i.id === id)!).filter(Boolean);

  function handleDragEnd(event: DragEndEvent) {
    const { active, over } = event;
    if (!over || active.id === over.id) return;
    const oldIndex = orderedIds.indexOf(String(active.id));
    const newIndex = orderedIds.indexOf(String(over.id));
    setOrder(arrayMove(orderedIds, oldIndex, newIndex));
  }

  return (
    <DndContext sensors={sensors} collisionDetection={closestCenter} onDragEnd={handleDragEnd}>
      <SortableContext items={orderedIds} strategy={rectSortingStrategy}>
        <div className={className}>
          {ordered.map((item) => (
            <SortableTile key={item.id} id={item.id} handle={handle} className={item.className} style={item.style}>
              {item.node}
            </SortableTile>
          ))}
        </div>
      </SortableContext>
    </DndContext>
  );
}
