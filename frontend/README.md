# Frontend

The dashboard's web UI: React, TypeScript, Vite, Tailwind and shadcn/ui. One
build serves both versions of the app. The desktop backend serves `dist/`, and
the Android app bundles a copy of it.

```
npm install
npm run dev      # hot reload on :5173, sends /api to the backend on :8000
npm run build    # type-check, then build into dist/
npm run lint     # Oxlint
```

Start the backend first (`run.bat` in the repo root), or the dev server has no
data to show.

| Where | What's there |
|---|---|
| `src/App.tsx` | Every route, with its login, admin and feature guards |
| `src/pages/` | One file per screen |
| `src/components/` | Shared widgets; `ui/` is the generated shadcn kit |
| `src/lib/api.ts`, `types/` | The only code that calls the backend, and its types (one file per part of the app) |
| `src/lib/useCapabilities.ts` | `readOnly` and `has('feature')`, for what this version shows |
| `public/docs/index.html` | The in-app Docs page (admin only) |

Don't check for "phone" or "desktop" in a component. Ask `useCapabilities()`
instead: `readOnly` hides anything that edits, and `has('compare')` follows the
switches in `backend/app/core/features.yaml`.

See the [main README](../README.md) for everything else.
