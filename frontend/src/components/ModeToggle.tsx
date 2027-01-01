import { Monitor, Moon, Sun } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { IconHint } from './IconHint';
import { useTheme } from '@/lib/theme';

// Same order as the docs page's own switch (frontend/public/docs).
const THEMES = {
  system: { label: 'System', Icon: Monitor, next: 'light' },
  light: { label: 'Light', Icon: Sun, next: 'dark' },
  dark: { label: 'Dark', Icon: Moon, next: 'system' },
} as const;

/** `inTopBar`: an outlined button like its neighbours there, with the app's own label. */
export function ModeToggle({ inTopBar = false }: { inTopBar?: boolean }) {
  const { theme, setTheme } = useTheme();
  const { label, Icon, next } = THEMES[theme] ?? THEMES.system;
  const text = `Theme: ${label}. Click for ${THEMES[next].label}.`;

  const button = (
    <Button variant={inTopBar ? 'outline' : 'ghost'} size="icon" aria-label={text} title={inTopBar ? undefined : text} onClick={() => setTheme(next)}>
      <Icon className="size-4" />
    </Button>
  );
  return inTopBar ? <IconHint label={`Theme: ${label}`}>{button}</IconHint> : button;
}
