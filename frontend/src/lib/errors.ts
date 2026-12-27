/** What a failed request says to the person using the app: the server's own
 *  sentence when it gave one, otherwise a plain one, never a JSON blob or
 *  "Internal Server Error". */
export const NOT_ANSWERING = "The app isn't answering. Is it still running? Try again in a moment.";

type Problem = { loc?: unknown[]; msg?: string };

export function errorMessage(status: number, body: string): string {
  let detail: unknown;
  try {
    detail = JSON.parse(body)?.detail;
  } catch {
    detail = undefined;
  }
  if (typeof detail === 'string' && detail.trim()) return detail;
  // A form the server's checks turned down: each field and what was wrong.
  if (Array.isArray(detail) && detail.length) {
    return (detail as Problem[]).slice(0, 3).map((p) => {
      const field = (p.loc ?? []).filter((part) => part !== 'body' && part !== 'query').join(' ');
      const msg = (p.msg ?? 'not valid').replace(/^Value error, /, '');
      return field ? `${field}: ${msg}` : msg;
    }).join('; ');
  }
  if (status === 413) return 'That file is too big.';
  if (status === 429) return 'Too many tries at once. Wait a minute and try again.';
  if (status >= 500) return 'Something went wrong in the app. Try again; if it keeps happening, the details are in its logs.';
  if (status === 404) return "That isn't there any more. Refresh the page.";
  return `The app said no (${status}).`;
}
