import {
  AlertTriangle, ArrowLeftRight, GitCompare, GraduationCap, Layers, LayoutDashboard, ListPlus, Repeat, ShieldCheck, Settings, Smartphone, Sparkles, Trash2, Upload, UserCog, type LucideIcon,
} from 'lucide-react';
import type { Feature } from './types';

/** The sidebar's pages (components/NavBar.tsx). */
export type NavItem = {
  to: string; label: string; icon: LucideIcon; end?: boolean; feature?: Feature; account?: boolean;
  /** Listed under "Tools": used now and then, not every day. */
  tool?: boolean;
  /** Only listed while it has something in it, with how many. */
  onlyWhenAny?: 'conflicts' | 'trash';
};
// `feature`: shown only where backend/app/core/features.yaml has it on.
// `account`: about the whole account, listed under it; the rest is the open profile's.
export const LINKS: NavItem[] = [
  { to: '/', label: 'Dashboard', end: true, icon: LayoutDashboard },
  { to: '/transactions', label: 'Transactions', icon: ArrowLeftRight },
  { to: '/recurring', label: 'Recurring', icon: Repeat, feature: 'recurring' },
  { to: '/chat', label: 'Ask', icon: Sparkles, feature: 'ai' },
  { to: '/queue', label: 'Queue', icon: ListPlus, feature: 'phone_queue' },
  { to: '/import', label: 'Import', icon: Upload, feature: 'import', tool: true },
  { to: '/compare', label: 'Compare', icon: GitCompare, feature: 'compare', tool: true },
  { to: '/training', label: 'AI training', icon: GraduationCap, feature: 'ai', tool: true },
  { to: '/conflicts', label: 'Conflicts', icon: AlertTriangle, feature: 'conflicts', tool: true, onlyWhenAny: 'conflicts' },
  { to: '/trash', label: 'Trash', icon: Trash2, feature: 'trash', tool: true, onlyWhenAny: 'trash' },
  { to: '/settings', label: 'Settings', icon: Settings, feature: 'settings' },
  { to: '/account', label: 'All profiles', icon: Layers, feature: 'account_view', account: true },
  { to: '/phone', label: 'Phone queue', icon: Smartphone, feature: 'phone_inbox', account: true },
  { to: '/account-settings', label: 'Account settings', icon: UserCog, feature: 'account_settings', account: true },
];

/** A page's name as the sidebar shows it (Settings > Most used pages). */
export const PAGE_LABELS: Record<string, string> = Object.fromEntries(
  [...LINKS, { to: '/admin', label: 'Admin' }].map((l) => [l.to, l.label]),
);

export const ADMIN_LINKS: NavItem[] = [
  { to: '/admin', label: 'Admin', end: true, icon: ShieldCheck },
  { to: '/training', label: 'AI training', icon: GraduationCap, feature: 'ai' },
];
