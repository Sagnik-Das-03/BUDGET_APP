import { Monitor, User as UserIcon, Users } from 'lucide-react';

/** One line under a tab bar or title: what a change here reaches. */
export function ScopeNote({ kind, name }: { kind: 'profile' | 'account' | 'device'; name?: string }) {
  const [Icon, text] = {
    profile: [UserIcon, `For ${name ?? 'this profile'} only. Other profiles keep their own.`],
    account: [Users, `For every profile in ${name ?? 'this account'}.`],
    device: [Monitor, 'Kept on this device, whichever profile is open.'],
  }[kind] as [typeof Monitor, string];
  return (
    <p className="flex items-center gap-1.5 text-xs text-muted-foreground">
      <Icon className="size-3.5 shrink-0" />{text}
    </p>
  );
}
