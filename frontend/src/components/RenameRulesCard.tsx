import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { X } from 'lucide-react';
import { api } from '@/lib/api';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';

/** Names kept by bulk rename on the Transactions page. Shown only once there is one. */
export function RenameRulesCard() {
  const qc = useQueryClient();
  const rules = useQuery({ queryKey: ['renameRules'], queryFn: api.listRenameRules });
  const forget = useMutation({
    mutationFn: api.forgetRenameRule,
    onSuccess: (left) => qc.setQueryData(['renameRules'], left),
  });
  if (!rules.data?.length) return null;
  return (
    <Card>
      <CardHeader>
        <CardTitle>Renamed for you</CardTitle>
        <CardDescription>
          Rows added later with these names get the new one: typed in, imported or from the phone. Other numbers,
          dates or months in them are fine. Removing one leaves the rows already renamed as they are.
        </CardDescription>
      </CardHeader>
      <CardContent>
        <ul className="divide-y">
          {rules.data.map((r) => (
            <li key={r.id} className="flex items-center gap-3 py-2 text-sm">
              <span className="min-w-0 flex-1 truncate text-muted-foreground">{r.example}</span>
              <span aria-hidden>→</span>
              <span className="min-w-0 flex-1 truncate font-medium">{r.description}</span>
              <Button variant="ghost" size="icon" aria-label={`Stop renaming ${r.example}`} disabled={forget.isPending}
                onClick={() => forget.mutate(r.id)}><X className="size-4" /></Button>
            </li>
          ))}
        </ul>
        {forget.isError && <p className="mt-2 text-sm text-destructive">{(forget.error as Error).message}</p>}
      </CardContent>
    </Card>
  );
}
