import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { X } from 'lucide-react';
import { api } from '@/lib/api';
import { useConfirmDialog } from '@/lib/useConfirmDialog';
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from '@/components/ui/card';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Badge } from '@/components/ui/badge';
import { ColorSwatchInput } from '@/components/ColorSwatchInput';
import { CategoryGroupsCard } from '@/components/CategoryGroupsCard';
import { RenameRulesCard } from '@/components/RenameRulesCard';
import { CustomKpisCard } from '@/components/CustomKpisCard';

/** The categories (color, essential or not, group), then groups, rename rules and KPIs. */
export function CategoriesTab() {
  const queryClient = useQueryClient();
  const { confirm, dialog: confirmDialog } = useConfirmDialog();
  const refetch = () => queryClient.invalidateQueries({ queryKey: ['categories'] });
  const categories = useQuery({ queryKey: ['categories'], queryFn: api.listCategories });
  const categoryGroups = useQuery({ queryKey: ['categoryGroups'], queryFn: api.listCategoryGroups });

  const [newCatName, setNewCatName] = useState('');
  const [newCatColor, setNewCatColor] = useState('#898781');
  const addCategory = useMutation({
    mutationFn: () => api.addCategory(newCatName, newCatColor),
    onSuccess: () => { setNewCatName(''); refetch(); },
  });
  const deactivateCategory = useMutation({ mutationFn: (id: number) => api.deactivateCategory(id), onSuccess: refetch });
  const updateCategoryColor = useMutation({
    mutationFn: ({ id, name, color }: { id: number; name: string; color: string }) => api.updateCategory(id, name, color),
    onSuccess: refetch,
  });
  const setCategoryEssential = useMutation({
    mutationFn: ({ id, isEssential }: { id: number; isEssential: boolean }) => api.setCategoryEssential(id, isEssential),
    onSuccess: refetch,
  });
  // Changes which bucket past transactions land in, so the dashboard
  // figures have to refetch too, not just the category list.
  const setCategoryGroup = useMutation({
    mutationFn: ({ id, groupKey }: { id: number; groupKey: string }) => api.setCategoryGroup(id, groupKey),
    onSuccess: () => queryClient.invalidateQueries(),
  });

  return <>
    <Card>
      <CardHeader>
        <CardTitle>Categories</CardTitle>
        <CardDescription>
          "Essential" vs "Discretionary" is just your own label for the essential/discretionary split shown on the
          Dashboard - click it to flip a category. It has no effect on any total or KPI by itself. The group picker
          next to it does: it decides which dashboard bucket (Expenses, Savings, Investments, EMI, …) the
          category's money counts toward. To track a new kind of investment such as an FD, add it as a category
          here and pick Investments.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        <div className="flex flex-wrap gap-2">
          {categories.data?.map((c) => (
            <Badge key={c.id} variant="outline" className="gap-1.5 py-1 pl-1 pr-2 text-xs">
              <ColorSwatchInput
                size="sm"
                value={c.color_hex}
                title={`${c.name} color`}
                onChange={(color) => updateCategoryColor.mutate({ id: c.id, name: c.name, color })}
              />
              {c.name}
              {c.is_transfer && (
                <span className="text-muted-foreground" title="Set by Mark as transfer on the Transactions page. In no total, so it has no group.">
                  built in, in no total
                </span>
              )}
              {!c.is_income && !c.is_transfer && (
                <button
                  type="button" data-state-label
                  className={c.is_essential ? 'text-emerald-700 dark:text-emerald-400' : 'text-muted-foreground'}
                  title="Click to toggle essential / discretionary"
                  onClick={() => setCategoryEssential.mutate({ id: c.id, isEssential: !c.is_essential })}
                >
                  {c.is_essential ? 'Essential' : 'Discretionary'}
                </button>
              )}
              {!c.is_income && !c.is_transfer && (
                <select
                  aria-label={`${c.name} group`}
                  title="Which group (dashboard bucket) this category's money counts toward"
                  value={categoryGroups.data?.find((g) => g.id === c.group_id)?.key ?? ''}
                  onChange={(e) => setCategoryGroup.mutate({ id: c.id, groupKey: e.target.value })}
                  className="rounded border-0 bg-transparent py-0 pl-0.5 pr-1 text-xs text-muted-foreground hover:text-foreground focus:ring-1"
                >
                  {categoryGroups.data?.map((g) => <option key={g.key} value={g.key}>{g.name}</option>)}
                </select>
              )}
              {!c.is_transfer && <button
                type="button" aria-label={`Deactivate ${c.name}`} title={`Deactivate ${c.name}`}
                className="ml-0.5 text-muted-foreground hover:text-destructive"
                onClick={async () => {
                  if (await confirm("Deactivate this category? Historical transactions keep it, but it won't be selectable for new ones.")) {
                    deactivateCategory.mutate(c.id);
                  }
                }}
              >
                <X className="size-3" />
              </button>}
            </Badge>
          ))}
        </div>
        <div data-add-form className="flex flex-wrap items-center gap-2.5">
          <Input type="text" placeholder="New category name" value={newCatName} onChange={(e) => setNewCatName(e.target.value)} className="w-48" />
          <ColorSwatchInput value={newCatColor} onChange={setNewCatColor} title="New category color" />
          <Button size="sm" disabled={!newCatName.trim()} onClick={() => addCategory.mutate()}>Add Category</Button>
        </div>
      </CardContent>
    </Card>

    <CategoryGroupsCard />

    <RenameRulesCard />

    <CustomKpisCard />
    {confirmDialog}
  </>;
}
