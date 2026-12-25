// Lets pasting the whole Sheet URL work exactly like pasting the bare ID -
// the ID is always the path segment right after "/d/". Anything that
// doesn't match (already a bare ID, or some other string) passes through
// unchanged rather than being mangled.
export function extractSpreadsheetId(input: string): string {
  const match = input.match(/\/spreadsheets\/d\/([a-zA-Z0-9_-]+)/);
  return match ? match[1] : input;
}
