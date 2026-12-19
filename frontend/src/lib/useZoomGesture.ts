import { useEffect, useRef, type RefObject } from 'react';

/** Pinch, or Ctrl and the wheel (a trackpad's pinch comes in as that too):
 * 1 to zoom in, -1 to zoom out. React adds these as passive, and then the
 * browser would zoom the page as well. */
export function useZoomGesture(box: RefObject<HTMLElement | null>, zoomBy: (by: number) => void) {
  const latest = useRef(zoomBy);
  useEffect(() => { latest.current = zoomBy; });
  useEffect(() => {
    const el = box.current;
    if (!el) return;
    let last = 0, apart = 0;
    const gap = (e: TouchEvent) => Math.hypot(e.touches[0].clientX - e.touches[1].clientX, e.touches[0].clientY - e.touches[1].clientY);
    const wheel = (e: WheelEvent) => {
      if (!e.ctrlKey) return;
      e.preventDefault();
      if (Date.now() - last < 350) return;
      last = Date.now();
      latest.current(e.deltaY < 0 ? 1 : -1);
    };
    const start = (e: TouchEvent) => { apart = e.touches.length === 2 ? gap(e) : 0; };
    const move = (e: TouchEvent) => {
      if (e.touches.length !== 2) return;
      e.preventDefault();
      const by = apart ? gap(e) / apart : 1;
      if (by > 1.3 || by < 0.75) { apart = 0; latest.current(by > 1 ? 1 : -1); }
    };
    el.addEventListener('wheel', wheel, { passive: false });
    el.addEventListener('touchstart', start, { passive: true });
    el.addEventListener('touchmove', move, { passive: false });
    return () => {
      el.removeEventListener('wheel', wheel);
      el.removeEventListener('touchstart', start);
      el.removeEventListener('touchmove', move);
    };
  }, [box]);
}
