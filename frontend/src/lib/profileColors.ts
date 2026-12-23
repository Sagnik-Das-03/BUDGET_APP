// One color per profile, in this order, the same on its card and in the chart.
// The dataviz skill's reference palette; passes its validate_palette.js on both
// card surfaces (#fcfcfb, #1c1b19). More than these can't be told apart.
const LIGHT = ['#257de0', '#f47230', '#00b894', '#f2a600', '#ee7fac', '#008a17', '#6a4ce2', '#ec4647'];
const DARK = ['#338ced', '#e76624', '#00a888', '#d28e05', '#e24d8b', '#0aac23', '#9887ef', '#eb6263'];

export function profileColors(isDark: boolean): string[] {
  return isDark ? DARK : LIGHT;
}

/** Each profile's colour: the one picked for it in Settings (or a palette
 *  place picked before that); else its own place in the cards' order, unless
 *  another profile picked that one, then the next free. So picking one colour
 *  never repaints the others. By name, so a chart that leaves a profile out
 *  doesn't repaint them either. */
export function colorsFor(profiles: { name: string; color?: string | null; color_slot?: number | null }[],
  isDark: boolean): (name: string) => string {
  const palette = profileColors(isDark);
  const picked = (s: number | null | undefined): s is number => s !== null && s !== undefined && s < palette.length;
  const used = new Set(profiles.filter((p) => !p.color).map((p) => p.color_slot).filter(picked));
  const byName = new Map<string, string>();
  profiles.forEach((p, i) => {
    if (p.color) return byName.set(p.name, p.color);
    if (picked(p.color_slot)) return byName.set(p.name, palette[p.color_slot]);
    const own = i < palette.length && !used.has(i) ? i : palette.findIndex((_, s) => !used.has(s));
    if (own < 0) return;
    used.add(own);
    byName.set(p.name, palette[own]);
  });
  return (name) => byName.get(name) ?? '#898781';
}
