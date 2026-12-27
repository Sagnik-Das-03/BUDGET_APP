import { describe, expect, it } from 'vitest';
import { errorMessage } from '../lib/errors';

describe('error messages', () => {
  it("keeps the server's own sentence", () => {
    expect(errorMessage(403, '{"detail":"Only the admin can do that."}')).toBe('Only the admin can do that.');
  });

  it('turns a form check into field: what was wrong', () => {
    const body = JSON.stringify({ detail: [
      { loc: ['body', 'amount'], msg: 'Input should be greater than 0' },
      { loc: ['body', 'date'], msg: 'Value error, not a date' },
    ] });
    expect(errorMessage(422, body)).toBe('amount: Input should be greater than 0; date: not a date');
  });

  it('never shows raw server text', () => {
    expect(errorMessage(500, 'Internal Server Error')).toMatch(/^Something went wrong in the app/);
    expect(errorMessage(502, '<html>Bad gateway</html>')).not.toContain('<html>');
    expect(errorMessage(404, '{"detail":"Not Found"}')).toBe('Not Found');
    expect(errorMessage(404, '')).toBe("That isn't there any more. Refresh the page.");
    expect(errorMessage(418, '')).toBe('The app said no (418).');
  });
});
