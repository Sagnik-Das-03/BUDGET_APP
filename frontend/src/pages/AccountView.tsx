import { useState } from 'react';
import { keepPreviousData, useQuery } from '@tanstack/react-query';
import { api } from '../lib/api';
import { colorsFor } from '../lib/profileColors';
import type { ProfileOverview, RangeKey } from '../lib/types';
import { useCapabilities } from '../lib/useCapabilities';
import { AccountAttention } from '../components/AccountAttention';
import { AccountSync } from '../components/AccountSync';
import { AccountTotals } from '../components/AccountTotals';
import { ProfileCard } from '../components/ProfileCard';
import { tooEarly } from '../lib/tooEarly';
import { Link } from 'react-router-dom';
import { Plus } from 'lucide-react';
import { ProfileTrendChart } from '../components/ProfileTrendChart';
import { TransferFlowChart } from '../components/TransferFlowChart';
import { RangeToggle } from '../components/RangeToggle';
import { useIsDark } from '@/lib/useIsDark';
import { Card, CardContent } from '@/components/ui/card';

const COMPARED_WITH: Partial<Record<RangeKey, string>> = {
  this_week: 'the same days of last week', this_month: 'the same days of last month', this_year: 'the same days of last year',
  this_fy: 'the same days of last financial year',
};

/** The highest share of income saved, if one profile alone has it. */
function savesMost(profiles: ProfileOverview[]): string | undefined {
  const ranked = profiles.filter((p) => p.savings_rate !== null).sort((a, b) => b.savings_rate! - a.savings_rate!);
  const [first, second] = ranked;
  return second && first.savings_rate! > 0 && first.savings_rate! > second.savings_rate! ? first.name : undefined;
}

/** Investments, Savings, and the like, if any profile has something in them now or had before. */
function usedGroups(profiles: ProfileOverview[]) {
  const used = new Map<string, { key: string; name: string }>();
  for (const g of profiles.flatMap((p) => [...p.groups, ...(p.before?.groups ?? [])])) {
    if (g.total > 0 && !used.has(g.key)) used.set(g.key, g);
  }
  return [...used.values()];
}

/** Moved in or out, if any profile moved money now or before: shown on every card, so they line up. */
function usedMoves(profiles: ProfileOverview[]) {
  const all = profiles.flatMap((p) => [p, ...(p.before ? [p.before] : [])]);
  return { in: all.some((f) => f.moved_in > 0), out: all.some((f) => f.moved_out > 0) };
}

export function AccountView() {
  const { readOnly, has } = useCapabilities();
  const isDark = useIsDark();
  const [range, setRange] = useState<RangeKey>('this_month');
  const view = useQuery({
    queryKey: ['accountView', range], queryFn: () => api.accountView(range), retry: false, placeholderData: keepPreviousData,
  });
  const attention = useQuery({ queryKey: ['accountAttention'], queryFn: api.accountAttention, retry: false });
  const profiles = view.data?.profiles ?? [];
  const colorOf = colorsFor(profiles, isDark);
  const best = savesMost(profiles);
  const groups = usedGroups(profiles);
  const moves = usedMoves(profiles);

  return (
    <div>
      <div className="mb-5 flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">All profiles</h1>
          <p className="text-sm text-muted-foreground">
            Each profile on its own, side by side.{COMPARED_WITH[range] && (tooEarly(range) ? ' Changes show after the first few days.' : ` Changes are from ${COMPARED_WITH[range]}.`)}
          </p>
        </div>
        <RangeToggle value={range} onChange={setRange} />
      </div>

      {view.isError && <Card><CardContent className="text-sm text-destructive">{(view.error as Error).message}</CardContent></Card>}
      {view.data && (
        <div className="flex flex-col gap-4">
          {profiles.length === 0 && <Card><CardContent className="text-sm text-muted-foreground">This account has no profiles yet.</CardContent></Card>}
          <AccountTotals profiles={profiles} />
          {attention.data && profiles.length > 0 && (
            <AccountAttention data={attention.data} currencyOf={(name) => profiles.find((p) => p.name === name)?.currency} />
          )}
          <div className="grid grid-cols-[repeat(auto-fill,minmax(min(100%,280px),1fr))] gap-4">
            {profiles.map((p) => <ProfileCard key={p.name} p={p} color={colorOf(p.name)} best={p.name === best} groups={groups} moves={moves} compare={!tooEarly(range)} />)}
            {/* One profile alone leaves the row empty: say what a second one gives. */}
            {profiles.length === 1 && !readOnly && (
              <Link to="/account-settings"
                className="flex flex-col items-center justify-center gap-2 rounded-xl border border-dashed p-6 text-center text-sm text-muted-foreground transition-colors hover:border-foreground/30 hover:text-foreground">
                <Plus className="size-5" aria-hidden />
                <span className="font-medium text-foreground">Add a profile</span>
                <span>A second profile, for a household or a business, is compared here side by side.</span>
              </Link>
            )}
          </div>
          {profiles.length > 0 && <ProfileTrendChart trend={view.data.trend} profiles={profiles} />}
          {profiles.length > 1 && (has('transfers') || !!view.data.transfers?.length) && (
            <TransferFlowChart flows={view.data.transfers ?? []} profiles={profiles} />
          )}
          {!readOnly && <AccountSync />}
        </div>
      )}
    </div>
  );
}
