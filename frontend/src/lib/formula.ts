/** A KPI formula as tokens, for the formula builder (components/FormulaBuilder.tsx). */
export type Token =
  | { t: 'var'; v: string }
  | { t: 'num'; v: number }
  | { t: 'op'; v: '+' | '-' | '*' | '/' }
  | { t: '(' }
  | { t: ')' };

export const OP_LABEL: Record<string, string> = { '+': '+', '-': '−', '*': '×', '/': '÷' };

/** Reads a stored formula back into tokens (also covers ones saved before
 * the builder existed). Anything unrecognised is dropped, and the builder
 * then shows the formula as incomplete rather than guessing. */
export function parseFormula(formula: string): Token[] {
  const out: Token[] = [];
  for (const m of formula.matchAll(/\d+(?:\.\d+)?|[A-Za-z_][A-Za-z0-9_]*|[()+\-*/]/g)) {
    const s = m[0];
    if (/^\d/.test(s)) out.push({ t: 'num', v: Number(s) });
    else if (/^[A-Za-z_]/.test(s)) out.push({ t: 'var', v: s });
    else if (s === '(' || s === ')') out.push({ t: s });
    else out.push({ t: 'op', v: s as '+' | '-' | '*' | '/' });
  }
  return out;
}

export function formulaFromTokens(tokens: Token[]): string {
  return tokens.map((k) => (k.t === 'var' || k.t === 'num' || k.t === 'op' ? String(k.v) : k.t)).join(' ');
}

export const isValue = (k: Token | undefined) => k?.t === 'var' || k?.t === 'num';

/** Takes a value out along with the operator that joined it, and any brackets
 * left around nothing, so that what remains is still a formula. */
export function withoutValue(tokens: Token[], at: number): Token[] {
  let from = at, to = at + 1;
  while (tokens[from - 1]?.t === '(' && tokens[to]?.t === ')') { from--; to++; }
  if (tokens[from - 1]?.t === 'op') from--;
  else if (tokens[to]?.t === 'op') to++;
  return [...tokens.slice(0, from), ...tokens.slice(to)];
}

/** Where the builder stands: what may come next, and what's still missing. */
export function analyse(tokens: Token[], known: Set<string>) {
  let open = 0;
  for (const k of tokens) open += k.t === '(' ? 1 : k.t === ')' ? -1 : 0;
  const last = tokens[tokens.length - 1];
  const expectValue = !last || last.t === 'op' || last.t === '(';
  const unknown = tokens.filter((k) => k.t === 'var' && !known.has(k.v)).map((k) => (k as { v: string }).v);
  let problem: string | null = null;
  if (!tokens.length) problem = 'Pick a value to start.';
  else if (unknown.length) problem = `"${unknown[0]}" no longer exists. Click it to replace or remove it.`;
  else if (expectValue) problem = last?.t === 'op' ? `Add a value after ${OP_LABEL[last.v]}.` : 'Add a value inside the bracket.';
  else if (open > 0) problem = `Close ${open} bracket${open > 1 ? 's' : ''}.`;
  return { open, expectValue, complete: problem === null, problem };
}
