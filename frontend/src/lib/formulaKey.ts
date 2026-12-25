/** What a KPI formula adds up, for telling whether two are the same: a plain
 * sum (values joined by + and −) gives its signed parts in a fixed order, so
 * "income - savings - expenses" and "income - expenses - savings" match. Any
 * other formula (brackets, × or ÷) is compared as written.
 * No imports: backend/tests/test_formula_key.py runs it as-is. */
export function formulaKey(formula: string): string {
  const parts = formula.match(/\d+(?:\.\d+)?|[A-Za-z_][A-Za-z0-9_]*|[()+\-*/]/g) ?? [];
  if (parts.some((p) => '()*/'.includes(p))) return parts.join(' ');
  const terms: string[] = [];
  let sign = '+';
  for (const p of parts) {
    if (p === '+' || p === '-') sign = p;
    else { terms.push(sign + p); sign = '+'; }
  }
  return terms.sort().join(' ');
}
