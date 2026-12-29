import { useEffect, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { CheckCircle2, MinusCircle, RotateCw, TriangleAlert, Wifi } from 'lucide-react';
import { api } from '../lib/api';
import { startRestarting } from '../lib/closing';
import { Button } from '@/components/ui/button';
import { Card } from '@/components/ui/card';
import { Label } from '@/components/ui/label';
import { Switch } from '@/components/ui/switch';

/** Admin page → Wi-Fi sharing (backend/app/api/wifi_sharing.py): other
 *  devices on the same Wi-Fi may open the app and log in. Read at the start,
 *  so a change needs a restart. */
export function WifiSharingCard() {
  const queryClient = useQueryClient();
  const status = useQuery({ queryKey: ['wifiSharing'], queryFn: api.wifiSharing });
  const change = useMutation({
    mutationFn: api.setWifiSharing,
    onSuccess: (d) => queryClient.setQueryData(['wifiSharing'], d),
  });
  const s = status.data;
  // The picture with the address it's for: shown only while that's still the address.
  const [made, setMade] = useState<{ address: string; svg: string } | null>(null);
  useEffect(() => {
    const address = s?.address;
    if (!address) return;
    let gone = false;
    import('qrcode').then((QR) => QR.toString(address, { type: 'svg', margin: 2, errorCorrectionLevel: 'M' }))
      .then((svg) => { if (!gone) setMade({ address, svg }); }, () => {});
    return () => { gone = true; };
  }, [s?.address]);
  const qr = made && made.address === s?.address ? made.svg : '';

  if (status.isError) return <p className="text-sm text-destructive">{(status.error as Error).message}</p>;
  if (!s) return null;
  const pending = s.saved !== s.on;

  return (
    <Card className="gap-4 p-5">
      <div className="flex items-start gap-3">
        <Wifi className="mt-0.5 size-5 shrink-0 text-muted-foreground" aria-hidden="true" />
        <div className="min-w-0 flex-1">
          <h2 className="text-sm font-semibold">Share on Wi-Fi</h2>
          <p className="text-sm text-muted-foreground">
            Other devices on your Wi-Fi can open the app and log in with an account's password, each into its own profiles.
          </p>
        </div>
        <Switch
          id="wifi-sharing" checked={s.saved} disabled={change.isPending}
          onCheckedChange={(on) => change.mutate(on)} aria-label="Share on Wi-Fi"
        />
      </div>

      <p className="flex gap-2 rounded-md border border-amber-500/40 bg-amber-500/10 px-3 py-2 text-xs text-amber-800 dark:text-amber-300">
        <TriangleAlert className="mt-0.5 size-3.5 shrink-0" aria-hidden="true" />
        What goes between the devices isn't encrypted. Use it only on a Wi-Fi you trust, and turn it off when you're done.
      </p>

      {pending && (
        <div className="flex flex-wrap items-center gap-3 rounded-md border bg-muted/40 px-3 py-2.5">
          <p className="min-w-0 flex-1 basis-56 text-sm">
            Saved. It takes effect when the app starts again{s.can_restart ? '.' : ': stop it and start it again (run.bat or python -m app).'}
          </p>
          {s.can_restart && (
            <Button size="sm" onClick={startRestarting}><RotateCw className="size-4" /> Restart now</Button>
          )}
        </div>
      )}
      {change.isError && <p className="text-sm text-destructive">{(change.error as Error).message}</p>}

      {s.on && (
        <div className="flex flex-wrap items-center gap-4">
          {qr && (
            <div className="size-28 shrink-0 rounded-md bg-white p-1 [&>svg]:size-full" role="img"
              aria-label={`QR code for ${s.address}`} dangerouslySetInnerHTML={{ __html: qr }} />
          )}
          <div className="min-w-0 text-sm">
            <Label className="text-xs text-muted-foreground">On another device, open</Label>
            <p className="font-mono text-base break-all">{s.address ?? 'Not now: this computer isn\'t on a network.'}</p>
            <p className="text-xs text-muted-foreground">Same Wi-Fi only. Or scan the code with a phone.</p>
          </div>
        </div>
      )}

      <div>
        <h3 className="mb-1.5 text-xs font-medium text-muted-foreground">Who can log in from another device</h3>
        <ul className="divide-y rounded-md border text-sm">
          {s.who.map((w) => (
            <li key={`${w.kind}:${w.name}`} className="flex items-center gap-3 px-3 py-2">
              <span className="min-w-0 flex-1 truncate font-medium">{w.name}</span>
              <span className="text-xs text-muted-foreground">{w.kind === 'account' ? 'account' : 'profile'}</span>
              {w.can
                ? <span className="flex items-center gap-1 text-xs text-emerald-700 dark:text-emerald-400"><CheckCircle2 className="size-3.5" /> Can, with its password</span>
                : <span className="flex items-center gap-1 text-xs text-muted-foreground"><MinusCircle className="size-3.5" /> Can't: no password set</span>}
            </li>
          ))}
          {!s.who.length && <li className="px-3 py-2 text-muted-foreground">No accounts yet.</li>}
        </ul>
      </div>
    </Card>
  );
}
