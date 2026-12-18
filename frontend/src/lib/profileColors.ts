// One color per profile, in this order, the same on its card and in the chart.
// The dataviz skill's reference palette; passes its validate_palette.js on both
// card surfaces (#fcfcfb, #1c1b19). More than these can't be told apart.
const LIGHT = ['#257de0', '#f47230', '#00b894', '#f2a600', '#ee7fac', '#008a17', '#6a4ce2', '#ec4647'];
const DARK = ['#338ced', '#e76624', '#00a888', '#d28e05', '#e24d8b', '#0aac23', '#9887ef', '#eb6263'];

export function profileColors(isDark: boolean): string[] {
  return isDark ? DARK : LIGHT;
}
