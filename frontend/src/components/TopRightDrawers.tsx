import { ScrollText, Sparkles } from 'lucide-react';
import { useCapabilities } from '@/lib/useCapabilities';
import { AskDrawer } from './AskDrawer';
import { LogsDrawer } from './LogsDrawer';
import { ModeToggle } from './ModeToggle';
import { Button } from '@/components/ui/button';

// Fixed to the viewport, rendered once outside <Routes> in App.tsx, so these
// stay reachable (and Ask's own state stays alive) no matter which left-nav
// tab is currently showing.
export function TopRightDrawers() {
  const { has } = useCapabilities();
  return (
    <div className="fixed right-4 top-2.5 z-40 flex md:right-6 md:top-4 items-center gap-2">
      <ModeToggle />
      {has('ai') && <AskDrawer
        trigger={
          <Button variant="outline" size="icon" aria-label="Ask Your Budget" title="Ask Your Budget">
            <Sparkles className="size-4" />
          </Button>
        }
      />}
      {has('sync_logs') && <LogsDrawer
        trigger={
          <Button variant="outline" size="icon" aria-label="Sync Logs" title="Sync Logs">
            <ScrollText className="size-4" />
          </Button>
        }
      />}
    </div>
  );
}
