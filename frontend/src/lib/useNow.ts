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

/** Today as "2026-12-30", in this computer's time zone. Looks once a minute and
 *  changes only when the day does, so a page left open past midnight moves on
 *  without being drawn again every minute. */
export function useToday(): string {
  const [today, setToday] = useState(dayOf);
  useEffect(() => {
    const timer = setInterval(() => setToday(dayOf()), 60_000);
    return () => clearInterval(timer);
  }, []);
  return today;
}

const dayOf = () => new Date().toLocaleDateString('en-CA');
