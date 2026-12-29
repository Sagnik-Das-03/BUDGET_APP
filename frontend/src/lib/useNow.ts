import { useEffect, useState } from 'react';

/** The time, read again every `every` ms while `active`: for a count shown
 *  while something runs, without reading the clock while rendering. */
export function useNow(active: boolean, every = 1000): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (!active) return;
    const timer = setInterval(() => setNow(Date.now()), every);
    return () => clearInterval(timer);
  }, [active, every]);
  return now;
}
