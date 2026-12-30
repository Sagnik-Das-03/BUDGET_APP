import { useEffect, useState, type ReactNode } from 'react';
import { ThemeProviderContext, type Theme } from '@/lib/theme';

export function ThemeProvider({
  children,
  defaultTheme = 'system',
  storageKey = 'budget-tracker-theme',
}: {
  children: ReactNode;
  defaultTheme?: Theme;
  storageKey?: string;
}) {
  const [theme, setThemeState] = useState<Theme>(
    () => (localStorage.getItem(storageKey) as Theme) || defaultTheme,
  );

  useEffect(() => {
    const root = window.document.documentElement;
    const apply = (dark: boolean) => {
      root.classList.toggle('dark', dark);
      root.classList.toggle('light', !dark);
    };
    if (theme !== 'system') {
      apply(theme === 'dark');
      return;
    }
    // Keeps following the device, e.g. one that turns dark in the evening.
    const system = window.matchMedia('(prefers-color-scheme: dark)');
    const onChange = () => apply(system.matches);
    onChange();
    system.addEventListener('change', onChange);
    return () => system.removeEventListener('change', onChange);
  }, [theme]);

  // The docs page (frontend/public/docs) has its own switch on the same key;
  // follow it when it changes in another tab.
  useEffect(() => {
    const onStorage = (e: StorageEvent) => {
      if (e.key === storageKey) setThemeState((e.newValue as Theme) || defaultTheme);
    };
    window.addEventListener('storage', onStorage);
    return () => window.removeEventListener('storage', onStorage);
  }, [storageKey, defaultTheme]);

  const setTheme = (t: Theme) => {
    localStorage.setItem(storageKey, t);
    setThemeState(t);
  };

  return (
    <ThemeProviderContext.Provider value={{ theme, setTheme }}>
      {children}
    </ThemeProviderContext.Provider>
  );
}
