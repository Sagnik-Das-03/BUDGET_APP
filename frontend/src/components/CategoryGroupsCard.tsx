import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { Plus, Trash2 } from 'lucide-react';
import { api } from '../lib/api';
import { useConfirmDialog } from '../lib/useConfirmDialog';
import type { CategoryGroup } from '../lib/types';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Switch } from '@/components/ui/switch';
import { ColorSwatchInput } from './ColorSwatchInput';

// Groups decide which dashboard bucket every category's money lands in, so
// any change here refetches everything, not just this list.
export function CategoryGroupsCard() {
  const queryClient = useQueryClient();
  const { confirm, dialog } = useConfirmDialog();
  const groups = useQuery({ queryKey: ['categoryGroups'], queryFn: api.listCategoryGroups });
  const [name, setName] = useState('');
  const [color, setColor] = useState('#7C3AED');
  const [spending, setSpending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const refresh = () => { setError(null); queryClient.invalidateQueries(); };
  const fail = (e: Error) => setError(e.message);

  const create = useMutation({
    mutationFn: () => api.createCategoryGroup(name.trim(), color, spending),
    onSuccess: () => { setName(''); setSpending(false); refresh(); },
    onError: fail,
  });
  const update = useMutation({
    mutationFn: ({ id, patch }: { id: number; patch: Parameters<typeof api.updateCategoryGroup>[1] }) => api.updateCategoryGroup(id, patch),
    onSuccess: refresh,
    onError: fail,
  });
  const remove = useMutation({ mutationFn: (id: number) => api.deleteCategoryGroup(id), onSuccess: refresh, onError: fail });

  const deleteHint = (g: CategoryGroup) =>
    g.built_in ? 'Built-in groups can’t be deleted' : g.category_count ? 'Move its categories to another group first' : 'Delete group';

  return (
    <Card>
      <CardHeader>
        <CardTitle>Category groups</CardTitle>
        <CardDescription>
          Every category belongs to one group, and every group except Expenses gets its own dashboard tile. Add a group
          for anything you want to track separately (EMI, Insurance, Gold, …), then put categories in it from the
          Categories list above. “Counts as spending” decides whether its money is also included in Expenses. The key
          is the group’s name in Custom KPI formulas.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        <div className="divide-y rounded-md border">
          {groups.data?.map((g) => (
            <div key={g.id} className="flex flex-wrap items-center gap-3 px-3 py-2">
              <ColorSwatchInput size="sm" value={g.color_hex} title={`${g.name} color`}
                onChange={(c) => update.mutate({ id: g.id, patch: { color_hex: c } })} />
              <Input
                key={g.name}
                defaultValue={g.name}
                aria-label={`${g.name} name`}
                className="h-8 w-40"
                onBlur={(e) => { const v = e.target.value.trim(); if (v && v !== g.name) update.mutate({ id: g.id, patch: { name: v } }); }}
              />
              <code className="text-xs text-muted-foreground">{g.key}</code>
              <span className="text-xs text-muted-foreground">
                {g.category_count} categor{g.category_count === 1 ? 'y' : 'ies'}
              </span>
              <label className="ml-auto flex items-center gap-2 text-sm"
                title={g.built_in ? 'Fixed for built-in groups' : 'Include this group’s money in Expenses'}>
                Counts as spending
                <Switch checked={g.counts_as_expense} disabled={g.built_in}
                  onCheckedChange={(v) => update.mutate({ id: g.id, patch: { counts_as_expense: v } })} />
              </label>
              <Button variant="ghost" size="icon" className="size-8" title={deleteHint(g)} aria-label={deleteHint(g)}
                disabled={g.built_in || g.category_count > 0}
                onClick={async () => { if (await confirm(`Delete the "${g.name}" group?`)) remove.mutate(g.id); }}>
                <Trash2 className="size-4" />
              </Button>
            </div>
          ))}
        </div>
        <form
          data-add-form className="flex flex-wrap items-center gap-3"
          onSubmit={(e) => { e.preventDefault(); if (name.trim()) create.mutate(); }}
        >
          <ColorSwatchInput size="sm" value={color} onChange={setColor} title="New group color" />
          <Input id="new-group-name" value={name} onChange={(e) => setName(e.target.value)} placeholder="New group, e.g. Gold"
            className="h-8 w-48" maxLength={64} />
          <label className="flex items-center gap-2 text-sm">
            Counts as spending
            <Switch checked={spending} onCheckedChange={setSpending} />
          </label>
          <Button type="submit" size="sm" disabled={!name.trim() || create.isPending}>
            <Plus className="size-4" /> Add group
          </Button>
        </form>
        {error && <p className="text-sm text-destructive">{error}</p>}
      </CardContent>
      {dialog}
    </Card>
  );
}
