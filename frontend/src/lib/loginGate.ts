// Whether THIS browser tab has been through /login yet - module state alone
// would reset on every reload (including the one right after a successful
// login, which must NOT bounce straight back to /login), so this rides in
// sessionStorage instead: survives a reload within the same tab, clears the
// moment the tab/window closes, matching "every fresh browser session shows
// the login screen" without also showing it on an ordinary page refresh.
const KEY = 'budget_tracker.loginGatePassed';

export function hasPassedLoginGate(): boolean {
  try {
    return sessionStorage.getItem(KEY) === '1';
  } catch {
    return false;
  }
}

export function clearLoginGate(): void {
  try {
    sessionStorage.removeItem(KEY);
  } catch {
    // see markLoginGatePassed
  }
}

export function markLoginGatePassed(): void {
  try {
    sessionStorage.setItem(KEY, '1');
  } catch {
    // private window / blocked storage - worst case, the gate shows again
  }
}
