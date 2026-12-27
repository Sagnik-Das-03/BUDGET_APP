import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from '../lib/api';
import type { SignedInDevice } from '../lib/types';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Button } from '@/components/ui/button';

/** "just now", "5 min ago", "3 h ago", or the date. */
export function lastUsed(seconds: number, now = Date.now()): string {
  const minutes = Math.floor((now - seconds * 1000) / 60000);
  if (minutes < 5) return 'just now';
  if (minutes < 60) return `${minutes} min ago`;
  if (minutes < 24 * 60) return `${Math.floor(minutes / 60)} h ago`;
  return new Date(seconds * 1000).toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' });
}

/** Account settings: where this account is logged in. Signing one out ends
 *  it on that device, with the tabs and profiles opened from it. */
export function SignedInDevices() {
  const queryClient = useQueryClient();
  const devices = useQuery({ queryKey: ['signedInDevices'], queryFn: api.signedInDevices });
  const refresh = () => queryClient.invalidateQueries({ queryKey: ['signedInDevices'] });
  const one = useMutation({ mutationFn: (id: string) => api.signOutDevice(id), onSettled: refresh });
  const others = useMutation({ mutationFn: api.signOutOtherDevices, onSettled: refresh });
  const rows = devices.data ?? [];
  const error = (one.error ?? others.error ?? devices.error) as Error | null;

  return (
    <Card>
      <CardHeader>
        <CardTitle>Signed-in devices</CardTitle>
        <CardDescription>
          Where this account is logged in: this computer's browsers, and devices on the Wi-Fi while sharing is on.
          Signing one out logs it out at once, with the profiles it opened. Logins made before this list existed
          aren't shown: Sign out everywhere else ends them too.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-3">
        <ul className="divide-y rounded-md border">
          {rows.map((row: SignedInDevice) => (
            <li key={row.id} className="flex flex-wrap items-center gap-x-3 gap-y-1 px-3 py-2 text-sm">
              <span className="font-medium">{row.device || 'A browser'}</span>
              <span className="text-muted-foreground">{row.where || 'from before this list'}</span>
              {row.current
                ? <span className="rounded bg-muted px-1.5 py-0.5 text-xs">This browser</span>
                : <span className="text-muted-foreground">Last used {lastUsed(row.seen)}</span>}
              {!row.current && (
                <Button size="sm" variant="outline" className="ml-auto" disabled={one.isPending}
                  onClick={() => one.mutate(row.id)}>
                  Sign out
                </Button>
              )}
            </li>
          ))}
          {devices.isSuccess && rows.length === 0 && (
            <li className="px-3 py-2 text-sm text-muted-foreground">No logins listed yet: they appear from the next login.</li>
          )}
        </ul>
        <div className="flex flex-wrap items-center gap-2.5">
          <Button variant="outline" disabled={others.isPending} onClick={() => others.mutate()}>
            Sign out everywhere else
          </Button>
          {others.isSuccess && (
            <span className="text-sm text-green-600">
              {others.data.signed_out === 1 ? '1 other login ended.' : `${others.data.signed_out} other logins ended.`}
            </span>
          )}
          {error && <span className="text-sm text-destructive">{error.message}</span>}
        </div>
      </CardContent>
    </Card>
  );
}
