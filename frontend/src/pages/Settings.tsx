import { useQuery } from '@tanstack/react-query';
import { useSearchParams } from 'react-router-dom';
import { api } from '../lib/api';
import { useCapabilities } from '../lib/useCapabilities';
import { useProfileColors } from '../lib/useProfileColors';
import { BalancesSettings } from '@/components/BalancesSettings';
import { DebtsSettings } from '@/components/DebtsSettings';
import { SettingsTabs } from '@/components/SettingsTabs';
import { SETTINGS_TABS } from '@/lib/settingsTabs';
import { ScopeNote } from '@/components/ScopeNote';
import { SyncTab } from './settings/SyncTab';
import { BudgetsTab } from './settings/BudgetsTab';
import { CategoriesTab } from './settings/CategoriesTab';
import { AppearanceTab } from './settings/AppearanceTab';
import { BankAccounts } from './settings/BankAccounts';
import { DataTab } from './settings/DataTab';
import { DeviceTab } from './settings/DeviceTab';

export function Settings() {
  const { readOnly } = useCapabilities();
  const users = useQuery({ queryKey: ['users'], queryFn: () => api.listUsers() });
  const { active: profileTint } = useProfileColors();

  // One group of cards at a time: the page had grown to a long scroll. The
  // tab is in the address (?tab=budgets), so a link can open the right one.
  const activeUser = users.data?.find((u) => u.is_active);
  const profile = activeUser?.username;
  const tabs = SETTINGS_TABS.filter((t) => !readOnly || t.onPhone);
  const [params, setParams] = useSearchParams();
  const tab = tabs.find((t) => t.id === params.get('tab'))?.id ?? tabs[0].id;
  const setTab = (id: string) => setParams((p) => { p.set('tab', id); return p; }, { replace: true });

  return (
    <div className="flex flex-col gap-8">
      <div>
        <h1 className="text-2xl font-bold tracking-tight">Settings</h1>
        {activeUser && !activeUser.is_admin && (
          <p className="mt-1 flex items-center gap-1.5 text-sm text-muted-foreground">
            {profileTint && <span className="size-2.5 rounded-full" style={{ background: profileTint }} />}
            {activeUser.username}
          </p>
        )}
      </div>
      {readOnly && (
        <p className="-mt-6 text-sm text-muted-foreground">
          How this profile is set up, live from Google Sheets. Changing it happens in the main app.
        </p>
      )}
      <SettingsTabs tabs={tabs} active={tab} onChange={setTab} />
      {tab === 'device' ? <div className="-mt-5"><ScopeNote kind="device" /></div>
        : activeUser && !activeUser.is_admin && <div className="-mt-5"><ScopeNote kind="profile" name={activeUser.username} /></div>}

      {!readOnly && tab === 'sync' && <SyncTab profile={profile} />}

      {/* On the phone this is the same setup, mirrored from the Sheet, to look at:
          the fieldset turns every control off natively and hides buttons and add-forms. */}
      <fieldset disabled={readOnly} className="contents [&:disabled_button:not([role],[data-state-label])]:hidden [&:disabled_[data-add-form]]:hidden">
        {tab === 'budgets' && <BudgetsTab readOnly={readOnly} />}
        {tab === 'categories' && <CategoriesTab />}
        {!readOnly && tab === 'appearance' && <AppearanceTab profile={profile} />}
        {tab === 'accounts' && <BankAccounts />}
      </fieldset>

      {!readOnly && tab === 'accounts' && <>
        <BalancesSettings />
        <DebtsSettings />
      </>}

      {!readOnly && tab === 'data' && <DataTab profile={profile} />}

      {tab === 'device' && <DeviceTab />}
    </div>
  );
}
