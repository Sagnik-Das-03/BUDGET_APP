import { Eye, EyeOff, ScrollText, Sparkles } from 'lucide-react';
import { setNumbersShown, useNumbersShown } from '@/lib/numbers';
import { AI_OFF_NOTE, useCapabilities } from '@/lib/useCapabilities';
import { Link } from 'react-router-dom';
import { LogsDrawer } from './LogsDrawer';
import { ModeToggle } from './ModeToggle';
import { Button } from '@/components/ui/button';
import { IconHint } from './IconHint';

// Fixed to the viewport, rendered once outside <Routes> in App.tsx, so these
// stay reachable no matter which left-nav tab is showing. Ask is its own page
// (pages/Chat.tsx); its question in flight lives in lib/askChat.tsx.
/** Shows or hides amounts on every page; remembered on this device. */
function NumbersToggle() {
  const shown = useNumbersShown();
  const label = shown ? 'Hide numbers' : 'Show numbers';
  return (
    <IconHint label={label}>
      <Button variant="outline" size="icon" aria-label={label} aria-pressed={shown} onClick={() => setNumbersShown(!shown)}>
        {shown ? <EyeOff className="size-4" /> : <Eye className="size-4" />}
      </Button>
    </IconHint>
  );
}

export function TopRightDrawers() {
  const { has, aiFor } = useCapabilities();
  const ai = aiFor('query_parse');  // Ask
  return (
    <div className="fixed right-3 top-2.5 z-40 flex items-center gap-1 md:right-6 md:top-4 md:gap-2">
      <NumbersToggle />
      {/* On a phone it's in the menu (NavBar): the top bar has little room. */}
      <span className="hidden md:inline-flex"><ModeToggle inTopBar /></span>
      {ai === 'off' && (
        <IconHint label={`Ask your budget: ${AI_OFF_NOTE}`}>
          <Button variant="outline" size="icon" aria-label={`Ask your budget. ${AI_OFF_NOTE}`}
            aria-disabled className="opacity-50" onClick={() => window.alert(AI_OFF_NOTE)}>
            <Sparkles className="size-4" />
          </Button>
        </IconHint>
      )}
      {ai === 'ready' && (
        <IconHint label="Ask your budget">
          <Button variant="outline" size="icon" aria-label="Ask your budget" asChild>
            <Link to="/chat"><Sparkles className="size-4" /></Link>
          </Button>
        </IconHint>
      )}
      {has('sync_logs') && <LogsDrawer
        trigger={
          <IconHint label="Sync logs">
            <Button variant="outline" size="icon" aria-label="Sync logs">
              <ScrollText className="size-4" />
            </Button>
          </IconHint>
        }
      />}
    </div>
  );
}
