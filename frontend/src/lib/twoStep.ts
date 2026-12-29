// The backend's words (app/security/two_step.py): a code is needed after the password.
export const CODE_NEEDED = 'Enter the 6-digit code from your authenticator app.';

/** The password was right and two-step login is on: ask for the code (an ApiError, 401). */
export function codeNeeded(e: unknown): boolean {
  const error = e as { status?: number; message?: string } | null;
  return error?.status === 401 && error.message === CODE_NEEDED;
}
