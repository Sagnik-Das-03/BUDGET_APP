import { Monitor, Moon, Sun } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { useTheme } from '@/components/theme-provider';

// Same order as the docs page's own switch (frontend/public/docs).
const THEMES = {
  system: { label: 'System', Icon: Monitor, next: 'light' },
  light: { label: 'Light', Icon: Sun, next: 'dark' },
  dark: { label: 'Dark', Icon: Moon, next: 'system' },
} as const;

export function ModeToggle() {
  const { theme, setTheme } = useTheme();
  const { label, Icon, next } = THEMES[theme] ?? THEMES.system;
  const text = `Theme: ${label}. Click for ${THEMES[next].label}.`;

  return (
    <Button variant="ghost" size="icon" aria-label={text} title={text} onClick={() => setTheme(next)}>
      <Icon className="size-4" />
    </Button>
  );
}
