import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { X } from 'lucide-react';
import { api } from '@/lib/api';
import { useConfirmDialog } from '@/lib/useConfirmDialog';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Badge } from '@/components/ui/badge';

/** The bank accounts a transaction can be from: add one, or deactivate it. */
export function BankAccounts() {
  const queryClient = useQueryClient();
  const { confirm, dialog: confirmDialog } = useConfirmDialog();
  const accounts = useQuery({ queryKey: ['accounts'], queryFn: api.listAccounts });
  const refetch = () => queryClient.invalidateQueries({ queryKey: ['accounts'] });
  const [newAcctName, setNewAcctName] = useState('');
  const addAccount = useMutation({
    mutationFn: () => api.addAccount(newAcctName),
    onSuccess: () => { setNewAcctName(''); refetch(); },
  });
  const deactivateAccount = useMutation({ mutationFn: (id: number) => api.deactivateAccount(id), onSuccess: refetch });

  return (
    <Card>
      <CardHeader>
        <CardTitle>Bank accounts</CardTitle>
      </CardHeader>
      <CardContent className="space-y-4">
        <div className="flex flex-wrap gap-2">
          {accounts.data?.map((a) => (
            <Badge key={a.id} variant="outline" className="gap-1.5 py-1 pl-2.5 pr-2 text-xs">
              {a.name}
              <button
                type="button" aria-label={`Deactivate ${a.name}`} title={`Deactivate ${a.name}`}
                className="ml-0.5 text-muted-foreground hover:text-destructive"
                onClick={async () => { if (await confirm('Deactivate this account?')) deactivateAccount.mutate(a.id); }}
              >
                <X className="size-3" />
              </button>
            </Badge>
          ))}
        </div>
        <div data-add-form className="flex flex-wrap items-center gap-2.5">
          <Input type="text" placeholder="New account name" value={newAcctName} onChange={(e) => setNewAcctName(e.target.value)} className="w-48" />
          <Button size="sm" disabled={!newAcctName.trim()} onClick={() => addAccount.mutate()}>Add Account</Button>
        </div>
      </CardContent>
      {confirmDialog}
    </Card>
  );
}
