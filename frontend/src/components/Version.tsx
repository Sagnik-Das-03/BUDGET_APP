declare const __APP_VERSION__: string // set by vite.config.ts

// The version of this page, which can be older than the server's if the
// browser kept a copy.
export function Version() {
  return __APP_VERSION__ && <span className="text-xs font-normal text-muted-foreground">{__APP_VERSION__}</span>
}
