/** A duration: "120 ms", "2.5 s", "42 s". */
export function fmtMs(v: number): string {
  return v < 1000 ? `${v} ms` : `${(v / 1000).toFixed(v < 10_000 ? 1 : 0)} s`;
}
