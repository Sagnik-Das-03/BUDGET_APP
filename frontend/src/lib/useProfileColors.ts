import { useQuery } from '@tanstack/react-query';
import { api } from './api';
import { colorsFor } from './profileColors';
import { useIsDark } from './useIsDark';

/** The account's profile colours (Settings > My profiles), the same as on All
 *  profiles: `colorOf(name)`, and `active`, the colour of the profile this tab
 *  shows. Nothing for a profile without an account. Shares UserSwitcher's query. */
export function useProfileColors(): { colorOf: (name: string) => string; active?: string } {
  const isDark = useIsDark();
  const me = useQuery({ queryKey: ['accountMe'], queryFn: () => api.accountMe(), retry: false });
  const tenants = [...(me.data?.tenants ?? [])]
    .sort((a, b) => a.username.localeCompare(b.username, undefined, { sensitivity: 'base' }));
  const colorOf = colorsFor(tenants.map((t) => ({ name: t.username, color: t.color, color_slot: t.color_slot })), isDark);
  const open = tenants.find((t) => t.is_active);
  return { colorOf, active: open ? colorOf(open.username) : undefined };
}
