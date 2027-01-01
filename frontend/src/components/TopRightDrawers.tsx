import { Eye, EyeOff, ScrollText, Sparkles } from 'lucide-react';
import { setNumbersShown, useNumbersShown } from '@/lib/numbers';
import { AI_OFF_NOTE, useCapabilities } from '@/lib/useCapabilities';
import { AskDrawer } from './AskDrawer';
import { LogsDrawer } from './LogsDrawer';
import { ModeToggle } from './ModeToggle';
import { Button } from '@/components/ui/button';

// Fixed to the viewport, rendered once outside <Routes> in App.tsx, so these
// stay reachable (and Ask's own state stays alive) no matter which left-nav
// tab is currently showing.
/** Shows or hides amounts on every page; remembered on this device. */
function NumbersToggle() {
  const shown = useNumbersShown();
  const label = shown ? 'Hide numbers' : 'Show numbers';
  return (
    <Button variant="outline" size="icon" aria-label={label} title={label} aria-pressed={shown} onClick={() => setNumbersShown(!shown)}>
      {shown ? <EyeOff className="size-4" /> : <Eye className="size-4" />}
    </Button>
  );
}

export function TopRightDrawers() {
  const { has, aiFor } = useCapabilities();
  const ai = aiFor('query_parse');  // Ask
  return (
    <div className="fixed right-3 top-2.5 z-40 flex items-center gap-1 md:right-6 md:top-4 md:gap-2">
      <NumbersToggle />
      {/* On a phone it's in the menu (NavBar): the top bar has little room. */}
      <span className="hidden md:inline-flex"><ModeToggle /></span>
      {ai === 'off' && (
        <Button variant="outline" size="icon" aria-label={`Ask your budget. ${AI_OFF_NOTE}`} title={AI_OFF_NOTE}
          aria-disabled className="opacity-50" onClick={() => window.alert(AI_OFF_NOTE)}>
          <Sparkles className="size-4" />
        </Button>
      )}
      {ai === 'ready' && <AskDrawer
        trigger={
          <Button variant="outline" size="icon" aria-label="Ask your budget" title="Ask your budget">
            <Sparkles className="size-4" />
          </Button>
        }
      />}
      {has('sync_logs') && <LogsDrawer
        trigger={
          <Button variant="outline" size="icon" aria-label="Sync logs" title="Sync logs">
            <ScrollText className="size-4" />
          </Button>
        }
      />}
    </div>
  );
}
