import { useState } from 'react';
import type { TransferFlow } from '../lib/types';

type Point = { x: number; y: number };

/** Money moved between profiles as arrows: each profile once, on a ring, as a
 *  circle sized by all it moved; one arrow per sender and receiver, as thick as
 *  the money, in the receiver's colour. Drawn by hand in SVG so circles stay
 *  round and each arrowhead stops at the edge of the circle it points at. */
export function TransferArrows({ flows, names, colorOf, money, tip, theme }: {
  flows: TransferFlow[];
  /** In the cards' order; only those that moved money. */
  names: string[];
  colorOf: (name: string) => string;
  money: (v: number) => string;
  /** HTML for the hover box, already escaped. */
  tip: { flow: (f: TransferFlow) => string; node: (name: string) => string };
  theme: { text: string; muted: string; tooltipBg: string; tooltipBorder: string };
}) {
  const [hover, setHover] = useState<{ key: string; html: string; at: Point; width: number } | null>(null);
  const narrow = window.innerWidth < 640;
  const W = narrow ? 380 : 720, H = narrow ? 380 : 340;
  const ring = { x: W / 2, y: H / 2, rx: narrow ? 105 : 240, ry: narrow ? 120 : 112 };

  const sum = (n: string) => flows.reduce((s, f) => s + (f.from === n || f.to === n ? f.total : 0), 0);
  const most = Math.max(...names.map(sum), 1);
  const biggest = Math.max(...flows.map((f) => f.total), 1);
  const nodes = new Map(names.map((n, i) => {
    const angle = -Math.PI / 2 + (2 * Math.PI * i) / names.length;
    const x = ring.x + ring.rx * Math.cos(angle), y = ring.y + ring.ry * Math.sin(angle);
    return [n, { x, y, r: 10 + 20 * Math.sqrt(sum(n) / most), cos: Math.cos(angle), sin: Math.sin(angle) }];
  }));

  // Fit the picture to what is drawn: three profiles on a ring leave its bottom empty.
  const all = [...nodes];
  const labelRoom = (n: string, cos: number) => (Math.abs(cos) > 0.3 ? n.length * 7.5 + 12 : 0);
  const box = {
    left: Math.min(...all.map(([n, p]) => p.x - p.r - (p.cos < -0.3 ? labelRoom(n, p.cos) : 0))) - 10,
    right: Math.max(...all.map(([n, p]) => p.x + p.r + (p.cos > 0.3 ? labelRoom(n, p.cos) : 0))) + 10,
    top: Math.min(...all.map(([, p]) => p.y - p.r)) - 28,
    bottom: Math.max(...all.map(([, p]) => p.y + p.r)) + 28,
  };
  const viewW = box.right - box.left, viewH = box.bottom - box.top;

  const show = (key: string, html: string) => (e: React.MouseEvent) => {
    const box = (e.currentTarget as SVGElement).ownerSVGElement?.parentElement?.getBoundingClientRect();
    setHover({ key, html, at: { x: e.clientX - (box?.left ?? 0), y: e.clientY - (box?.top ?? 0) }, width: box?.width ?? 0 });
  };
  const dim = (key: string, ends: string[] = []) => hover && hover.key !== key && !ends.includes(hover.key) ? 0.2 : 1;

  return (
    <div className="relative" onMouseLeave={() => setHover(null)}>
      <svg viewBox={`${box.left} ${box.top} ${viewW} ${viewH}`} className="w-full" style={{ maxHeight: viewH }} role="img" aria-label="Money moved between profiles, as arrows">
        {flows.map((f) => {
          const a = nodes.get(f.from), b = nodes.get(f.to);
          if (!a || !b) return null;
          const key = `${f.from}>${f.to}`;
          const width = 2 + 10 * (f.total / biggest);
          const head = Math.max(9, width * 1.6 + 4);
          // A gentle bend, always to the same side of the travel, so A→B and B→A part.
          const dx = b.x - a.x, dy = b.y - a.y, len = Math.hypot(dx, dy) || 1;
          const c = { x: (a.x + b.x) / 2 - (dy / len) * len * 0.18, y: (a.y + b.y) / 2 + (dx / len) * len * 0.18 };
          const toward = (p: Point, q: Point, by: number) => {
            const l = Math.hypot(q.x - p.x, q.y - p.y) || 1;
            return { x: p.x + ((q.x - p.x) / l) * by, y: p.y + ((q.y - p.y) / l) * by };
          };
          const start = toward(a, c, a.r + 3);
          const tip_ = toward(b, c, b.r + 3); // where the arrowhead's point touches
          const end = toward(tip_, c, head * 0.8); // where the line stops, under the head
          const ux = (tip_.x - c.x), uy = (tip_.y - c.y), ul = Math.hypot(ux, uy) || 1;
          const nx = ux / ul, ny = uy / ul;
          const base = { x: tip_.x - nx * head, y: tip_.y - ny * head };
          const half = head * 0.55;
          const mid = { x: 0.25 * start.x + 0.5 * c.x + 0.25 * end.x, y: 0.25 * start.y + 0.5 * c.y + 0.25 * end.y };
          const color = colorOf(f.to);
          return (
            <g key={key} opacity={dim(key, [f.from, f.to])} onMouseMove={show(key, tip.flow(f))} className="cursor-default transition-opacity">
              <path d={`M${start.x},${start.y} Q${c.x},${c.y} ${end.x},${end.y}`} fill="none" stroke={color} strokeOpacity={0.8} strokeWidth={width} strokeLinecap="round" />
              <polygon points={`${tip_.x},${tip_.y} ${base.x - ny * half},${base.y + nx * half} ${base.x + ny * half},${base.y - nx * half}`} fill={color} />
              {/* Wide and invisible, so a thin arrow is easy to hover. */}
              <path d={`M${start.x},${start.y} Q${c.x},${c.y} ${end.x},${end.y}`} fill="none" stroke="transparent" strokeWidth={Math.max(width, 16)} />
              <text x={mid.x} y={mid.y} dy="0.35em" textAnchor="middle" fontSize={11} fill={theme.muted}
                stroke={theme.tooltipBg} strokeWidth={4} paintOrder="stroke" className="tabular-nums">{money(f.total)}</text>
            </g>
          );
        })}
        {[...nodes].map(([n, p]) => {
          const side = p.cos > 0.3 ? 'start' : p.cos < -0.3 ? 'end' : 'middle';
          const lx = p.x + (side === 'start' ? p.r + 8 : side === 'end' ? -p.r - 8 : 0);
          const ly = side === 'middle' ? p.y + (p.sin < 0 ? -p.r - 8 : p.r + 16) : p.y + 4;
          return (
            <g key={n} opacity={dim(n, flows.filter((f) => f.from === n || f.to === n).map((f) => `${f.from}>${f.to}`))} onMouseMove={show(n, tip.node(n))} className="transition-opacity">
              <circle cx={p.x} cy={p.y} r={p.r} fill={colorOf(n)} stroke={theme.tooltipBg} strokeWidth={2} />
              <text x={lx} y={ly} textAnchor={side} fontSize={12} fontWeight={600} fill={theme.text}>{n}</text>
            </g>
          );
        })}
      </svg>
      {hover && (
        <div className="pointer-events-none absolute z-10 max-w-[min(420px,90%)] rounded-md border px-3 py-2 text-xs shadow-md"
          // Beside the pointer, on whichever side has the room.
          style={{ ...(hover.at.x < hover.width / 2 ? { left: hover.at.x + 12 } : { right: hover.width - hover.at.x + 12 }), top: hover.at.y + 12, background: theme.tooltipBg, borderColor: theme.tooltipBorder, color: theme.text }}
          dangerouslySetInnerHTML={{ __html: hover.html }} />
      )}
    </div>
  );
}
