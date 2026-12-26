import { expect, it } from 'vitest';
import { extractSpreadsheetId } from '../lib/sheetId';

it('takes the Sheet id out of a pasted link, and leaves a bare id alone', () => {
  expect(extractSpreadsheetId('https://docs.google.com/spreadsheets/d/abc_DEF-123/edit#gid=0')).toBe('abc_DEF-123');
  expect(extractSpreadsheetId('abc_DEF-123')).toBe('abc_DEF-123');
});
