import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import './index.css'
import { App } from './App.tsx'
import { ThemeProvider } from './components/theme-provider'
import { startTabProfile } from './lib/tabProfile'

const queryClient = new QueryClient({
  // refetchOnWindowFocus: not overridden to false - leaving it off meant
  // tabbing away mid-sync and back (or just switching back to this tab
  // later) needed a hard refresh to see whether a transaction had actually
  // synced, since nothing else refetches an inactive query on its own
  // (SyncStatusWidget's invalidateQueries() only fires its own 15s poll
  // while mounted AND focused in practice). staleTime still keeps this
  // cheap - anything refetched in the last 10s is left alone regardless.
  defaultOptions: { queries: { staleTime: 10_000 } },
})

// The website's demo answers from recorded data (src/demo/install.ts); never in the app itself.
const demo = import.meta.env.MODE === 'demo' ? import('./demo/install').then((m) => m.install()) : Promise.resolve();

demo.then(startTabProfile).finally(() => createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <ThemeProvider>
      <QueryClientProvider client={queryClient}>
        <App />
      </QueryClientProvider>
    </ThemeProvider>
  </StrictMode>,
))
