import type {
  GoogleSignIn,
  InboxSheet,
  YearlyFunds,
  SaveTargets,
  SignedInDevice,
  BackupStatus,
  Debt,
  Account, AccountInfo, PageVisit, Timings, BalanceRecorded, BalancesView, AccountViewData, AppUser, AskResponse, AskStep, Budget, BudgetList, Envelopes, BudgetAlert, BudgetVsActual, Category, CategoryDrilldownNode,
  BudgetSuggestion, EnvelopeSet, EnvelopeSetPreview, EnvelopeSetSource, CategoryGroup, Feature, Forecast, KpiDefinition, SpendingDays, KpiFormat, KpiPreview, KpiValue, Merchant, RecurringList, KpiVariable,
  CloseResult, WifiSharing, CategoryTotal, CategoryTrend, CategoryVolatility, ChartPalette, ChatMessage, ChatThread, ConflictRow, CurrencySetting,
  AiModels, EssentialSplit, FrequentEntry, Highlights, ImportCommitResult, ImportDraft, ImportPreviewResult, ImportRowIn, Insight, LlmStatus,
  MonthlyBreakdownRow, NearbyPhone, PhoneInbox, PhoneQueue, ChangeFields, ProfileSync, AccountAttention, QuickAddResult, TrashedProfile, RecurringIncomeSuggestion, SavedView, SavingsGoalProgress, SavingsStreak,
  RenameRule, RulesTaken, SearchParseResult, SplitPart, SpendConcentration, SpendingPattern, SyncConfig, SyncLogEntry, SyncStatus, Totals, Training, Transaction,
  TransferCandidates, TransferSuggestion, TrashedTransaction, UnusualSpend, TrendForRange, UpdateStatus, UserStats, ViewFilters,
} from './types';
import { clearLoginGate } from './loginGate';
import { setTabAccount, setTabToken, tabHeaders } from './tabProfile';
import { errorMessage, NOT_ANSWERING } from './errors';

// Thrown by request() below - `status` lets a caller tell one failure from
// another without re-parsing the message text.
export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(path, {
      headers: { 'Content-Type': 'application/json' },
      ...options,
    });
  } catch (e) {
    if (e instanceof DOMException && e.name === 'AbortError') throw e;
    throw new ApiError(NOT_ANSWERING, 0);  // not "Failed to fetch"
  }
  if (!res.ok) {
    const message = errorMessage(res.status, await res.text());
    // Another device whose login ran out (backend/app/security/one_login.py): back to the login screen.
    if (res.status === 401 && message === 'Log in first.' && window.location.pathname !== '/login') {
      clearLoginGate();
      window.location.href = '/login';
    }
    throw new ApiError(message, res.status);
  }
  const ct = res.headers.get('content-type') || '';
  return ct.includes('application/json') ? res.json() : (undefined as T);
}

export type QueryValue = string | number | boolean | string[] | undefined;

function qs(params: Record<string, QueryValue>): string {
  const parts: string[] = [];
  for (const [k, v] of Object.entries(params)) {
    if (v === undefined || v === '') continue;
    if (Array.isArray(v)) {
      for (const item of v) parts.push(`${encodeURIComponent(k)}=${encodeURIComponent(item)}`);
    } else {
      parts.push(`${encodeURIComponent(k)}=${encodeURIComponent(String(v))}`);
    }
  }
  return parts.length ? `?${parts.join('&')}` : '';
}

export interface DateBounds {
  date_from?: string;
  date_to?: string;
}

/** An account by name, or admin. */
export type TwoStepWho = { account: string } | 'admin';
export interface TwoStepStatus { on: boolean; recovery_left: number }
const twoStepPath = (who: TwoStepWho) =>
  who === 'admin' ? '/api/two_step/admin' : `/api/two_step/account/${encodeURIComponent(who.account)}`;

export interface GoogleSwitch {
  account: string;
  way: 'key' | 'signin';
  client_configured: boolean;
  signed_in_as: string | null;
  same_google: string[];
  pending: boolean;
  profiles: { name: string; sheet: string | null; conflicts: number }[];
}

export const api = {
  // ---------- dashboard ----------
  // A caller passing dateBounds also passes range: 'custom' to activate them -
  // see Dashboard.tsx's effectiveRange(). Backend: app/api/dashboard.py's
  // _resolve_range() already supports range=custom&date_from=&date_to=.
  summary: (range: string, dateBounds?: DateBounds) =>
    request<Totals>(`/api/dashboard/summary${qs({ range, ...dateBounds })}`),
  byCategory: (range: string, type = 'Expense', dateBounds?: DateBounds) =>
    request<CategoryTotal[]>(`/api/dashboard/by_category${qs({ range, type, ...dateBounds })}`),
  /** With `top`, only that many transactions of each category, the largest ones. */
  categoryDrilldown: (range: string, type = 'Expense', dateBounds?: DateBounds, top?: number) =>
    request<CategoryDrilldownNode[]>(`/api/dashboard/category_drilldown${qs({ range, type, ...dateBounds, top })}`),
  highlights: (range: string, dateBounds?: DateBounds) =>
    request<Highlights>(`/api/dashboard/highlights${qs({ range, ...dateBounds })}`),
  trendForRange: (range: string, bounds?: DateBounds) => request<TrendForRange>(`/api/dashboard/trend_for_range${qs({ range, ...bounds })}`),
  budgetVsActual: (month?: string) => request<BudgetVsActual[]>(`/api/dashboard/budget_vs_actual${qs({ period_key: month })}`),
  monthlyBreakdown: () => request<MonthlyBreakdownRow[]>('/api/dashboard/monthly_breakdown'),
  budgetAlerts: () => request<BudgetAlert[]>('/api/dashboard/budget_alerts'),
  categoryTrends: (range: string, type = 'Expense', dateBounds?: DateBounds) =>
    request<CategoryTrend[]>(`/api/dashboard/category_trends${qs({ range, type, ...dateBounds })}`),
  categoryVolatility: (months = 6) =>
    request<CategoryVolatility[]>(`/api/dashboard/category_volatility${qs({ months })}`),
  merchants: (range: string, by: 'money' | 'visits', dateBounds?: DateBounds) =>
    request<{ items: Merchant[]; merchants: number; spent: number }>(`/api/dashboard/merchants${qs({ range, by, ...dateBounds })}`),
  spendingPattern: (range: string, dateBounds?: DateBounds) =>
    request<SpendingPattern>(`/api/dashboard/spending_pattern${qs({ range, ...dateBounds })}`),
  essentialSplit: (range: string, dateBounds?: DateBounds) =>
    request<EssentialSplit>(`/api/dashboard/essential_split${qs({ range, ...dateBounds })}`),
  forecast: () => request<Forecast>('/api/dashboard/forecast'),
  savingsStreak: () => request<SavingsStreak>('/api/dashboard/savings_streak'),
  spendConcentration: (range: string, topN = 3, dateBounds?: DateBounds) =>
    request<SpendConcentration>(`/api/dashboard/spend_concentration${qs({ range, top_n: topN, ...dateBounds })}`),

  // ---------- savings goal ----------
  getSavingsGoal: () => request<{ period_key: string; goal_amount: number | null }>('/api/savings_goal'),
  setSavingsGoal: (goal_amount: number) =>
    request('/api/savings_goal', { method: 'POST', body: JSON.stringify({ goal_amount }) }),
  clearSavingsGoal: () => request('/api/savings_goal', { method: 'DELETE' }),
  savingsGoalProgress: (periodKey?: string) =>
    request<SavingsGoalProgress>(`/api/savings_goal/progress${qs({ period_key: periodKey })}`),

  // ---------- budgets ----------
  balances: () => request<BalancesView>('/api/balances'),
  recordBalance: (account: string, date: string, balance: number) =>
    request<BalanceRecorded>('/api/balances', { method: 'POST', body: JSON.stringify({ account, date, balance }) }),
  clearBalance: (account: string) => request<{ removed: number }>(`/api/balances/${encodeURIComponent(account)}`, { method: 'DELETE' }),
  listBudgets: () => request<BudgetList>('/api/budgets'),
  envelopes: () => request<Envelopes>('/api/budgets/envelopes'),
  budgetSuggestions: () => request<BudgetSuggestion[]>('/api/budgets/suggestions'),
  envelopeSets: () => request<{ saved: EnvelopeSet[]; profiles: string[] }>('/api/budgets/sets'),
  envelopeSetFrom: (source: EnvelopeSetSource, name = '') =>
    request<EnvelopeSetPreview & { goals: Record<string, number> }>('/api/budgets/sets/source', { method: 'POST', body: JSON.stringify({ source, name }) }),
  applyEnvelopeSet: (goals: Record<string, number>) =>
    request<{ set: number; cleared: number; missing: string[] }>('/api/budgets/sets/apply', { method: 'POST', body: JSON.stringify({ goals }) }),
  saveEnvelopeSet: (name: string, goals: Record<string, number>) =>
    request<{ saved: EnvelopeSet[] }>('/api/budgets/sets/save', { method: 'POST', body: JSON.stringify({ name, goals }) }),
  deleteEnvelopeSet: (name: string) => request<{ saved: EnvelopeSet[] }>(`/api/budgets/sets/${encodeURIComponent(name)}`, { method: 'DELETE' }),
  /** A percent of the monthly budget, or an amount while there isn't one. */
  setBudget: (category: string, goal: { goal_percent: number } | { goal_amount: number; fixed?: boolean }) =>
    request<Budget>('/api/budgets', { method: 'POST', body: JSON.stringify({ category, ...goal }) }),
  clearBudget: (category: string) => request(`/api/budgets/${encodeURIComponent(category)}`, { method: 'DELETE' }),

  // ---------- categories / accounts ----------
  listCategories: () => request<Category[]>('/api/categories'),
  addCategory: (name: string, color_hex: string) =>
    request<Category>('/api/categories', { method: 'POST', body: JSON.stringify({ name, color_hex }) }),
  updateCategory: (id: number, name: string, color_hex: string) =>
    request<Category>(`/api/categories/${id}`, { method: 'PUT', body: JSON.stringify({ name, color_hex }) }),
  deactivateCategory: (id: number) => request(`/api/categories/${id}`, { method: 'DELETE' }),
  setCategoryEssential: (id: number, is_essential: boolean) =>
    request<Category>(`/api/categories/${id}/is_essential${qs({ is_essential })}`, { method: 'PUT' }),
  setCategoryGroup: (id: number, group_key: string) =>
    request<Category>(`/api/categories/${id}/group${qs({ group_key })}`, { method: 'PUT' }),

  // ---------- category groups & custom KPIs ----------
  listCategoryGroups: () => request<CategoryGroup[]>('/api/category_groups'),
  createCategoryGroup: (name: string, color_hex: string, counts_as_expense: boolean) =>
    request<CategoryGroup>('/api/category_groups', { method: 'POST', body: JSON.stringify({ name, color_hex, counts_as_expense }) }),
  updateCategoryGroup: (id: number, patch: { name?: string; color_hex?: string; counts_as_expense?: boolean }) =>
    request<CategoryGroup>(`/api/category_groups/${id}`, { method: 'PUT', body: JSON.stringify(patch) }),
  deleteCategoryGroup: (id: number) => request<{ ok: boolean }>(`/api/category_groups/${id}`, { method: 'DELETE' }),
  listKpis: () => request<KpiDefinition[]>('/api/kpis'),
  kpiVariables: () => request<KpiVariable[]>('/api/kpis/variables'),
  kpiValues: (params: Record<string, QueryValue>) => request<KpiValue[]>(`/api/kpis/values${qs(params)}`),
  recurring: () => request<RecurringList>('/api/recurring'),
  yearly: () => request<YearlyFunds>('/api/yearly'),
  addYearly: (name: string, amount: number, month: number, day: number) =>
    request<YearlyFunds>('/api/yearly', { method: 'POST', body: JSON.stringify({ name, amount, month, day }) }),
  removeYearly: (id: string) => request<YearlyFunds>(`/api/yearly/${encodeURIComponent(id)}`, { method: 'DELETE' }),
  saveTargets: () => request<SaveTargets>('/api/yearly/targets'),
  /** `due`: YYYY-MM-01, the month it's needed by. */
  addSaveTarget: (name: string, amount: number, due: string) =>
    request<SaveTargets>('/api/yearly/targets', { method: 'POST', body: JSON.stringify({ name, amount, due }) }),
  removeSaveTarget: (id: string) => request<SaveTargets>(`/api/yearly/targets/${encodeURIComponent(id)}`, { method: 'DELETE' }),
  /** One tap for an expected payment: a copy of its last one, dated today. */
  addRecurring: (key: string) => request<Transaction>('/api/recurring/add', { method: 'POST', body: JSON.stringify({ key }) }),
  frequent: () => request<FrequentEntry[]>('/api/transactions/frequent'),
  unusual: () => request<{ items: UnusualSpend[] }>('/api/dashboard/unusual'),
  dismissUnusual: (transaction_id: string) =>
    request<unknown>('/api/dashboard/unusual/dismiss', { method: 'POST', body: JSON.stringify({ transaction_id }) }),
  transferSuggestions: () => request<{ items: TransferSuggestion[] }>('/api/transfers/suggestions'),
  transferSuggestionsAmong: (transaction_ids: string[]) =>
    request<{ items: TransferSuggestion[] }>('/api/transfers/suggestions', { method: 'POST', body: JSON.stringify({ transaction_ids }) }),
  transferCandidates: (transactionId: string) =>
    request<TransferCandidates>(`/api/transfers/candidates/${encodeURIComponent(transactionId)}`),
  markTransfer: (body: { transaction_id: string; other_profile: string; other_transaction_id?: string; create?: boolean }) =>
    request<unknown>('/api/transfers', { method: 'POST', body: JSON.stringify(body) }),
  unmarkTransfer: (transactionId: string) =>
    request<{ other_profile: string; other_transaction_id: string; made: boolean }>(
      `/api/transfers/${encodeURIComponent(transactionId)}`, { method: 'DELETE' }),
  dismissTransfer: (body: { transaction_id: string; other_profile: string; other_transaction_id: string }) =>
    request<unknown>('/api/transfers/dismiss', { method: 'POST', body: JSON.stringify(body) }),
  ignoreRecurring: (key: string, ignored: boolean) =>
    request<RecurringList>('/api/recurring/ignore', { method: 'POST', body: JSON.stringify({ key, ignored }) }),
  kpiPreview: (formula: string, format: KpiFormat) => request<KpiPreview>(`/api/kpis/preview${qs({ formula, format })}`),
  createKpi: (k: Omit<KpiDefinition, 'id'>) =>
    request<KpiDefinition>('/api/kpis', { method: 'POST', body: JSON.stringify(k) }),
  updateKpi: (id: number, k: Omit<KpiDefinition, 'id'>) =>
    request<KpiDefinition>(`/api/kpis/${id}`, { method: 'PUT', body: JSON.stringify(k) }),
  deleteKpi: (id: number) => request<{ ok: boolean }>(`/api/kpis/${id}`, { method: 'DELETE' }),
  listAccounts: () => request<Account[]>('/api/accounts'),
  addAccount: (name: string) => request<Account>('/api/accounts', { method: 'POST', body: JSON.stringify({ name }) }),
  deactivateAccount: (id: number) => request(`/api/accounts/${id}`, { method: 'DELETE' }),

  // ---------- transactions ----------
  listTransactions: (filters: Record<string, QueryValue>) =>
    request<Transaction[]>(`/api/transactions${qs(filters)}`),
  spendingDays: (year: number) =>
    request<SpendingDays>(`/api/transactions/days${qs({ year })}`),
  createTransaction: (payload: Record<string, unknown>) =>
    request<Transaction>('/api/transactions', { method: 'POST', body: JSON.stringify(payload) }),
  updateTransaction: (id: string, payload: Record<string, unknown>) =>
    request<Transaction>(`/api/transactions/${id}`, { method: 'PUT', body: JSON.stringify(payload) }),
  bulkCreateTransactions: (transactions: Record<string, unknown>[]) =>
    request<Transaction[]>('/api/transactions/bulk', { method: 'POST', body: JSON.stringify({ transactions }) }),
  deleteTransaction: (id: string) => request(`/api/transactions/${id}`, { method: 'DELETE' }),
  bulkDeleteTransactions: (transaction_ids: string[]) =>
    request<{ deleted_count: number }>('/api/transactions/bulk_delete', { method: 'POST', body: JSON.stringify({ transaction_ids }) }),
  deletePendingTransactions: () =>
    request<{ hard_deleted: number; soft_deleted: number; total: number }>('/api/transactions/pending', { method: 'DELETE' }),
  // A fixed amount (salary, say) recurring across 3+ distinct months that
  // hasn't shown up yet this month - see the backend's missing_recurring_income.
  recurringIncome: () => request<RecurringIncomeSuggestion[]>('/api/transactions/recurring_income'),
  dismissRecurringIncome: (amount: number) =>
    request<{ dismissed: boolean }>('/api/transactions/recurring_income/dismiss', {
      method: 'POST', body: JSON.stringify({ amount }),
    }),

  // ---------- trash ----------
  listTrash: () => request<TrashedTransaction[]>('/api/transactions/trash'),
  splitTransaction: (id: string, parts: SplitPart[]) =>
    request<Transaction[]>(`/api/transactions/${encodeURIComponent(id)}/split`, { method: 'POST', body: JSON.stringify({ parts }) }),
  unsplitTransaction: (id: string) =>
    request<{ transaction_id: string; parts: SplitPart[] }>(`/api/transactions/${encodeURIComponent(id)}/unsplit`, { method: 'POST' }),
  restoreTransaction: (id: string) => request<Transaction>(`/api/transactions/${id}/restore`, { method: 'POST' }),
  /** One new name for these rows; `remember`: later rows with their old names get it too. */
  bulkRenameTransactions: (transaction_ids: string[], description: string, remember: boolean) =>
    request<{ renamed: number; remembered: number; rules: number[] }>('/api/transactions/bulk_rename', {
      method: 'POST', body: JSON.stringify({ transaction_ids, description, remember }),
    }),
  listRenameRules: () => request<RenameRule[]>('/api/transactions/rename_rules'),
  forgetRenameRule: (id: number) => request<RenameRule[]>(`/api/transactions/rename_rules/${id}`, { method: 'DELETE' }),
  bulkRestoreTransactions: (transaction_ids: string[]) =>
    request<{ restored_count: number }>('/api/transactions/bulk_restore', { method: 'POST', body: JSON.stringify({ transaction_ids }) }),
  permanentDeleteTransaction: (id: string) => request(`/api/transactions/${id}/permanent`, { method: 'DELETE' }),
  bulkPermanentDeleteTransactions: (transaction_ids: string[]) =>
    request<{ deleted: number; blocked: number; not_found: number }>('/api/transactions/bulk_permanent_delete', { method: 'POST', body: JSON.stringify({ transaction_ids }) }),

  // ---------- local AI features ----------
  llmStatus: () => request<LlmStatus>('/api/llm/status'),
  aiModels: () => request<AiModels>('/api/llm/models'),
  timings: (days: number) => request<Timings>(`/api/timings?days=${days}`),
  report: (version: string) => request<{ body: string; url: string; repo: string }>(`/api/report?version=${encodeURIComponent(version)}`),
  /** A Hugging Face download link to a .litertlm file. */
  downloadModel: (url: string) => request<AiModels>('/api/llm/models/download', { method: 'POST', body: JSON.stringify({ url }) }),
  removeModel: (key: string) => request<AiModels>(`/api/llm/models/${key}`, { method: 'DELETE' }),
  // Processor or graphics chip for one model: it starts there first, or the choice goes back with why.
  modelRunsOn: (key: string, where: 'cpu' | 'gpu') =>
    request<AiModels>(`/api/llm/models/${key}/runs_on`, { method: 'PUT', body: JSON.stringify({ where }) }),
  chooseTaskModel: (task: string, model: string | null) =>
    request<AiModels>(`/api/llm/tasks/${task}`, { method: 'PUT', body: JSON.stringify({ model }) }),
  /** The file itself as the body, with progress (fetch can't report an upload's). */
  uploadModel: (file: File, onProgress: (share: number) => void) => new Promise<AiModels>((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open('POST', `/api/llm/models/upload?name=${encodeURIComponent(file.name)}`);
    for (const [header, token] of tabHeaders()) xhr.setRequestHeader(header, token);
    xhr.setRequestHeader('Content-Type', 'application/octet-stream');
    xhr.upload.onprogress = (e) => { if (e.lengthComputable) onProgress(e.loaded / e.total); };
    xhr.onload = () => {
      let body: { detail?: string } & Partial<AiModels> = {};
      try { body = JSON.parse(xhr.responseText); } catch { /* not JSON */ }
      if (xhr.status >= 200 && xhr.status < 300) resolve(body as AiModels);
      else reject(new ApiError(typeof body.detail === 'string' ? body.detail : `Upload failed (${xhr.status})`, xhr.status));
    };
    xhr.onerror = () => reject(new ApiError('The upload stopped. Try again.', 0));
    xhr.send(file);
  }),
  autocomplete: (text: string, date?: string) =>
    request<{ suggestion: string }>('/api/llm/autocomplete', { method: 'POST', body: JSON.stringify({ text, date }) }),
  categorize: (description: string) =>
    request<{ category: string; amount: number | null }>(
      '/api/llm/categorize', { method: 'POST', body: JSON.stringify({ description }) },
    ),
  insight: (range: string, dateBounds?: DateBounds, label?: string) =>
    request<Insight>(`/api/llm/insight${qs({ range, label, ...dateBounds })}`),
  llmModelStatus: (task: string) =>
    request<{ task: string; available: boolean; loaded: boolean }>(`/api/llm/model_status/${task}`),
  warmupModel: (task: string) =>
    request<{ task: string; loaded: boolean }>(`/api/llm/warmup/${task}`, { method: 'POST' }),
  ask: (question: string, threadId?: number | null) =>
    request<AskResponse>('/api/llm/ask', {
      method: 'POST', body: JSON.stringify({ question, thread_id: threadId ?? null }),
    }),
  /** Ask, step by step as the answer is worked out (see AskStep); resolves with the last step. */
  askStream: async (question: string, threadId: number | null, onStep: (step: AskStep) => void): Promise<AskResponse> => {
    let res: Response;
    try {
      res = await fetch('/api/llm/ask/stream', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ question, thread_id: threadId }),
      });
    } catch {
      throw new ApiError(NOT_ANSWERING, 0);
    }
    if (!res.ok) throw new ApiError(errorMessage(res.status, await res.text()), res.status);
    const reader = res.body?.getReader();
    if (!reader) throw new Error('Streaming responses are not supported in this browser');
    const decoder = new TextDecoder();
    let buffer = '';
    for (;;) {
      const { done, value } = await reader.read();
      buffer += decoder.decode(value, { stream: !done });
      let newlineAt: number;
      while ((newlineAt = buffer.indexOf('\n')) >= 0) {
        const line = buffer.slice(0, newlineAt).trim();
        buffer = buffer.slice(newlineAt + 1);
        if (!line) continue;
        const step = JSON.parse(line) as AskStep;
        if (step.step === 'done') return step;
        onStep(step);
      }
      if (done) throw new Error('The answer stopped before it was finished.');
    }
  },
  chatThreads: () => request<ChatThread[]>('/api/llm/chat/threads'),
  createChatThread: () => request<ChatThread>('/api/llm/chat/threads', { method: 'POST' }),
  chatMessages: (threadId: number) => request<ChatMessage[]>(`/api/llm/chat/threads/${threadId}/messages`),
  deleteChatThread: (threadId: number) =>
    request<{ deleted: boolean }>(`/api/llm/chat/threads/${threadId}`, { method: 'DELETE' }),
  sendChatFeedback: (messageId: number, helpful: boolean, note?: string) =>
    request<{ recorded: boolean }>(`/api/llm/chat/messages/${messageId}/feedback`, {
      method: 'POST', body: JSON.stringify({ helpful, note: note ?? null }),
    }),
  quickAdd: (text: string) =>
    request<QuickAddResult>('/api/llm/quick_add', { method: 'POST', body: JSON.stringify({ text }) }),
  quickAddCategory: (description: string) =>
    request<{ category: string }>('/api/llm/quick_add/category', { method: 'POST', body: JSON.stringify({ description }) }),
  searchParse: (text: string) =>
    request<SearchParseResult>('/api/llm/search_parse', { method: 'POST', body: JSON.stringify({ text }) }),

  // ---------- AI training ----------
  // `profile`: for the admin, who trains any profile; otherwise the open one.
  training: (profile?: string) => request<Training>(`/api/llm/training${qs({ profile })}`),
  startTraining: (rounds: number, profile?: string) => request<Training>(`/api/llm/training/start${qs({ profile })}`, { method: 'POST', body: JSON.stringify({ rounds }) }),
  stopTraining: (profile?: string) => request<{ stopping: boolean }>(`/api/llm/training/stop${qs({ profile })}`, { method: 'POST' }),
  continueTraining: (profile?: string) => request<{ continuing: boolean }>(`/api/llm/training/continue${qs({ profile })}`, { method: 'POST' }),
  answerTraining: (text: string, category: string | null, profile?: string, wrong = false) =>
    request<Training>(`/api/llm/training/answer${qs({ profile })}`, { method: 'POST', body: JSON.stringify({ text, category, wrong }) }),
  forgetRule: (id: number, profile?: string) => request<Training>(`/api/llm/training/rules/${id}${qs({ profile })}`, { method: 'DELETE' }),
  // Sharing them (backend/app/llm/rules_share.py): words and category names only.
  rulesFile: (profile?: string) => request<object>(`/api/llm/training/rules/file${qs({ profile })}`),
  takeRulesFile: (file: object, profile?: string) =>
    request<RulesTaken>(`/api/llm/training/rules/file${qs({ profile })}`, { method: 'POST', body: JSON.stringify({ file }) }),
  copyRules: (to: string, profile?: string) =>
    request<RulesTaken>(`/api/llm/training/rules/copy${qs({ profile })}`, { method: 'POST', body: JSON.stringify({ to }) }),
  rulesCopyTargets: (profile?: string) => request<string[]>(`/api/llm/training/rules/copy_to${qs({ profile })}`),

  // ---------- saved views ----------
  listSavedViews: () => request<SavedView[]>('/api/saved_views'),
  createSavedView: (name: string, filters: ViewFilters) =>
    request<SavedView>('/api/saved_views', { method: 'POST', body: JSON.stringify({ name, filters }) }),
  deleteSavedView: (id: number) =>
    request<{ deleted: boolean }>(`/api/saved_views/${id}`, { method: 'DELETE' }),

  // ---------- users ----------
  listUsers: () => request<AppUser[]>('/api/users'),
  getUserStats: () => request<UserStats>('/api/users/stats'),
  activateUser: async (username: string, password?: string, code?: string) => {
    const user = await request<AppUser>(`/api/users/${encodeURIComponent(username)}/activate`, {
      method: 'POST', body: JSON.stringify({ password: password || null, code: code || '' }),
    });
    if (user.tab_token) setTabToken(user.tab_token); // this tab stays here, whatever others open
    return user;
  },
  deleteUser: (username: string, adminPassword?: string) =>
    request<{ deleted: boolean }>(`/api/users/${encodeURIComponent(username)}`, {
      method: 'DELETE', body: JSON.stringify({ admin_password: adminPassword || null }),
    }),
  renameUser: (username: string, newUsername: string, adminPassword?: string) =>
    request<{ renamed: boolean; username: string }>(`/api/users/${encodeURIComponent(username)}/rename`, {
      method: 'POST', body: JSON.stringify({ new_username: newUsername, admin_password: adminPassword || null }),
    }),

  // ---------- account login ----------
  // A real login, separate from admin and from a tenant's own (now legacy)
  // per-profile password - one account can own several tenants (AppUser.account),
  // switching into any of them needs this login instead of that tenant's own
  // password. Session lives in an httpOnly cookie the browser sends automatically;
  // on this computer each tab also keeps its own (lib/tabProfile.ts).
  accountLogin: async (username: string, password: string, code?: string) => {
    const account = await request<AccountInfo>('/api/account/login', {
      method: 'POST', body: JSON.stringify({ username, password, code: code || '' }),
    });
    setTabAccount(account.tab_token); // this tab stays in it, whatever others log into
    return account;
  },
  accountLogout: async () => {
    const out = await request<{ logged_out: boolean }>('/api/account/logout', { method: 'POST' });
    setTabAccount(null);
    setTabToken(null);
    return out;
  },
  accountMe: () => request<AccountInfo>('/api/account/me'),

  // ---------- two-step login (backend app/api/two_step.py) ----------
  twoStepStatus: (who: TwoStepWho) => request<TwoStepStatus>(twoStepPath(who)),
  twoStepStart: (who: TwoStepWho, password: string) =>
    request<{ secret: string; uri: string }>(`${twoStepPath(who)}/start`, { method: 'POST', body: JSON.stringify({ password }) }),
  twoStepConfirm: (who: TwoStepWho, code: string) =>
    request<TwoStepStatus & { recovery_codes: string[] }>(`${twoStepPath(who)}/confirm`, { method: 'POST', body: JSON.stringify({ code }) }),
  twoStepOff: (who: TwoStepWho, password: string, code: string) =>
    request<TwoStepStatus>(`${twoStepPath(who)}/off`, { method: 'POST', body: JSON.stringify({ password, code }) }),
  twoStepRecovery: (who: TwoStepWho, password: string, code: string) =>
    request<TwoStepStatus & { recovery_codes: string[] }>(`${twoStepPath(who)}/recovery`, {
      method: 'POST', body: JSON.stringify({ password, code }),
    }),
  /** Forgot the password: this computer only. */
  twoStepReset: (who: TwoStepWho, code: string, newPassword: string) =>
    request<{ updated: boolean }>(`${twoStepPath(who)}/reset`, {
      method: 'POST', body: JSON.stringify({ code, new_password: newPassword }),
    }),
  signedInDevices: () => request<SignedInDevice[]>('/api/devices'),
  signOutDevice: (id: string) => request<{ signed_out: number }>(`/api/devices/${encodeURIComponent(id)}`, { method: 'DELETE' }),
  signOutOtherDevices: () => request<{ signed_out: number }>('/api/devices/sign_out_others', { method: 'POST' }),

  // ---------- most used pages (Settings) ----------
  pageVisited: (path: string) =>
    request<{ path: string; count: number }>('/api/usage/page', { method: 'POST', body: JSON.stringify({ path }) }),
  pageVisits: () => request<PageVisit[]>('/api/usage'),
  resetPageVisits: () => request<{ reset: boolean }>('/api/usage', { method: 'DELETE' }),
  // Not listAccounts() - that name's already taken by the unrelated
  // financial "Account" concept (Primary/Savings, see /api/accounts).
  // includeDeleted is for Admin's trash view - a soft-deleted account is
  // otherwise invisible everywhere (login, the switcher, this listing).
  listLoginAccounts: (includeDeleted?: boolean) =>
    request<{ username: string; deleted_at: string | null; google?: 'key' | 'signin'; phone_key?: boolean }[]>(`/api/account${includeDeleted ? '?include_deleted=true' : ''}`),
  createAccount: (username: string, adminPassword?: string, google: 'key' | 'signin' = 'key') =>
    request<{ username: string }>('/api/account', {
      method: 'POST', body: JSON.stringify({ username, admin_password: adminPassword || null, google }),
    }),
  // ---------- the phone inbox Sheet (app/phone_link/inbox_sheet.py) ----------
  inboxSheet: () => request<InboxSheet>('/api/phone_inbox/sheet'),
  setInboxSheet: (link = '') => request<InboxSheet>('/api/phone_inbox/sheet', { method: 'POST', body: JSON.stringify({ link }) }),
  removeInboxSheet: () => request<InboxSheet>('/api/phone_inbox/sheet', { method: 'DELETE' }),
  setInboxAuto: (on: boolean) => request<InboxSheet>('/api/phone_inbox/sheet/auto', { method: 'POST', body: JSON.stringify({ on }) }),
  checkInboxSheet: () => request<InboxSheet & { new: number; added: number }>('/api/phone_inbox/sheet/check', { method: 'POST' }),
  // ---------- Google sign-in (app/api/google_signin.py) ----------
  googleClient: () => request<{ configured: boolean; client: string | null }>('/api/google/client'),
  setGoogleClient: (text: string) => request<{ configured: boolean; client: string | null }>(
    '/api/google/client', { method: 'POST', body: JSON.stringify({ text }) }),
  clearGoogleClient: () => request<{ configured: boolean; client: string | null }>('/api/google/client', { method: 'DELETE' }),
  googleMe: () => request<GoogleSignIn>('/api/google/me'),
  googleStart: () => request<{ url: string }>('/api/google/start', { method: 'POST' }),
  googleMakeSheets: () => request<{ made: string[]; shared: string[] }>('/api/google/sheets', { method: 'POST' }),
  googleSignOut: () => request<{ profiles: string[] }>('/api/google/signout', { method: 'POST' }),
  // Switching between a key and Google sign-in (backend app/api/google_switch.py).
  googleSwitch: () => request<GoogleSwitch>('/api/google_switch'),
  googleSwitchToSignin: (password: string, code?: string) =>
    request<{ synced: { name: string; error: string; conflicts: number }[] }>('/api/google_switch/to_signin', {
      method: 'POST', body: JSON.stringify({ password, code: code || '' }),
    }),
  googleSwitchCancel: () => request<{ pending: boolean }>('/api/google_switch/cancel', { method: 'POST' }),
  googleSwitchToKey: (key: string, password: string, code?: string) =>
    request<{ moved: string[]; way: 'key' | 'signin' }>('/api/google_switch/to_key', {
      method: 'POST', body: JSON.stringify({ key, password, code: code || '' }),
    }),
  renameAccount: (username: string, newUsername: string, adminPassword?: string) =>
    request<{ renamed: boolean; username: string }>(`/api/account/${encodeURIComponent(username)}/rename`, {
      method: 'POST', body: JSON.stringify({ new_username: newUsername, admin_password: adminPassword || null }),
    }),
  // Soft delete - hides the account (login, switcher, listing) but touches
  // no profile's data at all; restoreAccount undoes it, deleteAccountPermanent
  // (only allowed once soft-deleted) is the actual irreversible step.
  deleteAccount: (username: string, adminPassword?: string) =>
    request<{ deleted: boolean }>(`/api/account/${encodeURIComponent(username)}`, {
      method: 'DELETE', body: JSON.stringify({ admin_password: adminPassword || null }),
    }),
  restoreAccount: (username: string, adminPassword?: string) =>
    request<{ restored: boolean }>(`/api/account/${encodeURIComponent(username)}/restore`, {
      method: 'POST', body: JSON.stringify({ admin_password: adminPassword || null }),
    }),
  deleteAccountPermanent: (username: string, adminPassword?: string) =>
    request<{ deleted: boolean; profiles_deleted: number }>(`/api/account/${encodeURIComponent(username)}/permanent`, {
      method: 'DELETE', body: JSON.stringify({ admin_password: adminPassword || null }),
    }),
  // Adding a PROFILE under an account - only works once logged into it this
  // session (the browser's own account_session cookie), no admin password.
  createTenant: (account: string, username: string,
    more: { seedDemoData?: boolean; currency?: string; color?: string; spreadsheetId?: string } = {}) =>
    request<{ username: string; db_size_bytes: number }>(`/api/account/${encodeURIComponent(account)}/tenants`, {
      method: 'POST', body: JSON.stringify({
        username, seed_demo_data: more.seedDemoData ?? false, currency: more.currency || null,
        color: more.color || null, spreadsheet_id: more.spreadsheetId ?? '',
      }),
    }),
  trashedProfiles: () => request<TrashedProfile[]>('/api/account_view/trash'),
  trashProfile: (profile: string) =>
    request<TrashedProfile[]>('/api/account_view/trash', { method: 'POST', body: JSON.stringify({ profile }) }),
  restoreProfile: (profile: string) =>
    request<TrashedProfile[]>('/api/account_view/restore', { method: 'POST', body: JSON.stringify({ profile }) }),
  accountSetPassword: (username: string, newPassword: string, oldPassword?: string) =>
    request<{ updated: boolean }>(`/api/account/${encodeURIComponent(username)}/set_password`, {
      method: 'POST', body: JSON.stringify({ new_password: newPassword, old_password: oldPassword || null }),
    }),

  // ---------- tenant data export/import ----------
  // Whole-tenant backup independent of Sheets sync - see backend's
  // app/imports/export_import.py for exactly what's included (no spreadsheet id or
  // credentials, just categories/accounts/budgets/savings goal/transactions).
  exportTenantDataUrl: '/api/export',
  importTenantData: (data: Record<string, unknown>) =>
    request<{
      categories: number; accounts: number; budgets: number; savings_goals: number;
      transactions_created: number; transactions_skipped_existing: number;
    }>('/api/export/import', { method: 'POST', body: JSON.stringify({ data }) }),
  setUserTags: (username: string, tags: string[]) =>
    request<{ tags: string[] }>(`/api/users/${encodeURIComponent(username)}/tags`, {
      method: 'PUT', body: JSON.stringify({ tags }),
    }),
  setUserPassword: (username: string, newPassword: string, oldPassword?: string) =>
    request<{ updated: boolean }>(`/api/users/${encodeURIComponent(username)}/set_password`, {
      method: 'POST', body: JSON.stringify({ new_password: newPassword, old_password: oldPassword || null }),
    }),

  // ---------- appearance ----------
  getCurrency: () => request<CurrencySetting>('/api/appearance/currency'),
  setCurrency: (code: string) =>
    request<CurrencySetting>('/api/appearance/currency', { method: 'PUT', body: JSON.stringify({ code }) }),
  getPalette: () => request<ChartPalette>('/api/appearance/palette'),
  setPalette: (partial: Partial<ChartPalette>) =>
    request<ChartPalette>('/api/appearance/palette', { method: 'PUT', body: JSON.stringify(partial) }),
  resetPalette: () => request<ChartPalette>('/api/appearance/palette', { method: 'DELETE' }),

  // ---------- csv import ----------
  // Streams newline-delimited JSON progress events (see app/api/imports.py's
  // _stream_preview) instead of one big JSON response, since the batched LLM
  // categorization step for rows the regex rules couldn't place can take a
  // real, visible while - onProgress lets the caller show an accurate bar
  // instead of a blind spinner for that part.
  importPreview: async (
    file: File,
    onProgress?: (processed: number, total: number) => void,
    onEvent?: () => void,
  ): Promise<ImportPreviewResult> => {
    const formData = new FormData();
    formData.append('file', file);
    // The server picks the reader from the file name.
    const res = await fetch('/api/imports/preview', { method: 'POST', body: formData });
    if (!res.ok) {
      const body = await res.text();
      let message = body;
      try {
        const parsed = JSON.parse(body);
        if (parsed && typeof parsed.detail === 'string') message = parsed.detail;
      } catch {
        // not JSON - fall back to the raw body text as-is
      }
      throw new Error(message);
    }
    const reader = res.body?.getReader();
    if (!reader) throw new Error('Streaming responses are not supported in this browser');

    const decoder = new TextDecoder();
    let buffer = '';
    let result: ImportPreviewResult | null = null;
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      let newlineAt: number;
      while ((newlineAt = buffer.indexOf('\n')) >= 0) {
        const line = buffer.slice(0, newlineAt).trim();
        buffer = buffer.slice(newlineAt + 1);
        if (!line) continue;
        const event = JSON.parse(line);
        onEvent?.();
        if (event.type === 'start') {
          onProgress?.(0, event.unresolved);
        } else if (event.type === 'progress') {
          onProgress?.(event.processed, event.total);
        } else if (event.type === 'done') {
          result = {
            rows: event.rows, skipped_rows: event.skipped_rows, detected_columns: event.detected_columns,
            kind: event.kind ?? '', account: event.account ?? null,
          };
        }
      }
    }
    if (!result) throw new Error('Import preview ended without a result');
    return result;
  },
  importDraft: () => request<ImportDraft | null>('/api/imports/draft'),
  importDraftChange: (change: { account?: string; rows?: { row_key: string; selected?: boolean; category?: string }[] }) =>
    request<{ ok: boolean }>('/api/imports/draft', { method: 'PATCH', body: JSON.stringify(change) }),
  importDraftDiscard: () => request<{ ok: boolean }>('/api/imports/draft', { method: 'DELETE' }),
  importDraftStop: () => request<{ ok: boolean }>('/api/imports/draft/stop', { method: 'POST' }),
  /** Takes back the last page added: its transactions go to the Trash, its rows come back. */
  importDraftUndo: () => request<{ removed: number; restored: number }>('/api/imports/draft/undo', { method: 'POST' }),
  /** One page: adds `add` with the category shown, drops `drop`, the rest stays for later. */
  importDraftCommit: (add: { row_key: string; category: string }[], drop: string[]) =>
    request<ImportCommitResult>('/api/imports/draft/commit', { method: 'POST', body: JSON.stringify({ add, drop }) }),
  importCommit: (rows: ImportRowIn[], kind: string) =>
    request<ImportCommitResult>('/api/imports/commit', { method: 'POST', body: JSON.stringify({ rows, kind }) }),

  // ---------- conflicts ----------
  listConflicts: () => request<ConflictRow[]>('/api/conflicts'),
  resolveConflict: (id: string, keep: 'app' | 'sheets' | 'both') =>
    request(`/api/conflicts/${id}/resolve`, { method: 'POST', body: JSON.stringify({ keep }) }),

  // ---------- sync ----------
  syncStatus: () => request<SyncStatus>('/api/sync/status'),
  syncConfig: () => request<SyncConfig>('/api/sync/config'),
  /** What this server offers; open before anyone has logged in. */
  capabilities: () => request<Pick<SyncConfig, 'read_only' | 'features'> & { can_close?: boolean; here?: boolean; installed?: boolean; demo_edit?: Feature[] }>('/api/capabilities'),
  /** Only the installed Windows app answers with a version. */
  updateStatus: () => request<UpdateStatus>('/api/update'),
  checkForUpdate: () => request<UpdateStatus>('/api/update/check', { method: 'POST' }),
  installUpdate: () => request<{ started: boolean }>('/api/update', { method: 'POST' }),
  setSyncInterval: (seconds: number) =>
    request<{ sync_interval_seconds: number }>('/api/sync/interval', { method: 'POST', body: JSON.stringify({ seconds }) }),
  setSpreadsheetId: (spreadsheetId: string) =>
    request<{ google_spreadsheet_id: string }>('/api/sync/spreadsheet_id', {
      method: 'POST', body: JSON.stringify({ spreadsheet_id: spreadsheetId }),
    }),
  uploadCredentials: (credentialsJson: string) =>
    request<{ configured: boolean; client_email: string }>('/api/sync/credentials', {
      method: 'POST', body: JSON.stringify({ credentials_json: credentialsJson }),
    }),
  clearCredentials: () =>
    request<{ configured: boolean }>('/api/sync/credentials', { method: 'DELETE' }),
  uploadReaderCredentials: (credentialsJson: string) =>
    request<{ client_email: string }>('/api/sync/reader_credentials', {
      method: 'POST', body: JSON.stringify({ credentials_json: credentialsJson }),
    }),
  clearReaderCredentials: () => request<{ client_email: null }>('/api/sync/reader_credentials', { method: 'DELETE' }),
  uploadAccountCredentials: (role: 'writer' | 'reader', credentialsJson: string) =>
    request<{ client_email: string; profiles: string[] }>(`/api/sync/account_credentials/${role}`, {
      method: 'POST', body: JSON.stringify({ credentials_json: credentialsJson }),
    }),
  clearAccountCredentials: (role: 'writer' | 'reader') =>
    request<{ client_email: null; profiles: string[] }>(`/api/sync/account_credentials/${role}`, { method: 'DELETE' }),
  syncNow: () => request<{ queued?: boolean }>('/api/sync/now', { method: 'POST' }),
  wifiSharing: () => request<WifiSharing>('/api/wifi_sharing'),
  setWifiSharing: (on: boolean) => request<WifiSharing>('/api/wifi_sharing', { method: 'PUT', body: JSON.stringify({ on }) }),
  restartApp: () => request<{ restarting: boolean }>('/api/wifi_sharing/restart', { method: 'POST' }),
  /** Answers once every profile's changes went out (or didn't): closing is false when one failed, unless force. */
  syncAndClose: (force = false) =>
    request<CloseResult>('/api/sync/close', { method: 'POST', body: JSON.stringify({ force }) }),
  backupStatus: () => request<BackupStatus>('/api/backup'),
  debts: () => request<Debt[]>('/api/debts'),
  saveDebt: (debt: { name: string; date: string; owed: number; category: string | null }) =>
    request<unknown>('/api/debts', { method: 'POST', body: JSON.stringify(debt) }),
  removeDebt: (name: string) => request<unknown>(`/api/debts/${encodeURIComponent(name)}`, { method: 'DELETE' }),
  backupFolder: (folder: string | null) =>
    request<BackupStatus>('/api/backup/folder', { method: 'POST', body: JSON.stringify({ folder }) }),
  backupNow: () => request<BackupStatus>('/api/backup/now', { method: 'POST' }),
  /** A key pair: the answer carries the private key this once. */
  backupNewKey: (replace: boolean) =>
    request<BackupStatus & { private_key: string }>('/api/backup/key', { method: 'POST', body: JSON.stringify({ replace }) }),
  backupCheckKey: (private_key: string) =>
    request<BackupStatus & { opened: string | null }>('/api/backup/key/check', { method: 'POST', body: JSON.stringify({ private_key }) }),
  backupRemoveUnlocked: () => request<BackupStatus>('/api/backup/remove-unlocked', { method: 'POST' }),
  /** Everything, locked with the backup key, as a file to save. */
  backupExport: async (): Promise<{ blob: Blob; name: string }> => {
    let res: Response;
    try {
      res = await fetch('/api/backup/export');
    } catch {
      throw new ApiError(NOT_ANSWERING, 0);
    }
    if (!res.ok) throw new ApiError(errorMessage(res.status, await res.text()), res.status);
    const name = /filename="?([^";]+)"?/.exec(res.headers.get('content-disposition') ?? '')?.[1] ?? 'budget-tracker.age';
    return { blob: await res.blob(), name };
  },
  syncOff: (off: boolean) => request('/api/sync/off', { method: 'POST', body: JSON.stringify({ off }) }),
  setSheetSortDirection: (descending: boolean) =>
    request<{ sheet_sort_descending: boolean }>('/api/sync/sort_direction', { method: 'POST', body: JSON.stringify({ descending }) }),
  compactSheetNow: () =>
    request<{ removed_blank: number; reordered: boolean } | { error: string }>('/api/sync/compact', { method: 'POST' }),
  setTabOrderDirection: (descending: boolean) =>
    request<{ period_tab_sort_descending: boolean }>('/api/sync/tab_order_direction', { method: 'POST', body: JSON.stringify({ descending }) }),
  reorderTabsNow: () =>
    request<{ reordered: boolean } | { error: string }>('/api/sync/reorder_tabs', { method: 'POST' }),

  // ---------- the whole account ----------
  accountView: (range: string) => request<AccountViewData>(`/api/account_view${qs({ range })}`),
  accountSync: () => request<ProfileSync[]>('/api/account_view/sync'),
  accountAttention: () => request<AccountAttention>('/api/account_view/attention'),
  setProfileColor: (profile: string, color: string | null) =>
    request<{ profile: string; color: string | null }>('/api/account_view/color', { method: 'PUT', body: JSON.stringify({ profile, color }) }),
  accountSyncNow: () => request<ProfileSync[]>('/api/account_view/sync', { method: 'POST' }),

  // ---------- phone queue, on the desktop ----------
  phoneInbox: () => request<PhoneInbox>('/api/phone_inbox'),
  phoneSearch: () => request<PhoneInbox>('/api/phone_inbox/search', { method: 'POST' }),
  phoneStop: () => request<PhoneInbox>('/api/phone_inbox/stop', { method: 'POST' }),
  phoneDecide: (decisions: { id: string; add: boolean; category?: string }[]) =>
    request<{ added: number; declined: number; problems: string[]; inbox: PhoneInbox }>(
      '/api/phone_inbox/decide', { method: 'POST', body: JSON.stringify({ decisions }) }),
  phoneLook: (address: string) =>
    request<NearbyPhone[]>('/api/phone_inbox/link/look', { method: 'POST', body: JSON.stringify({ address }) }),
  phoneLinkStart: ({ address, code }: { address: string; code?: string }) =>
    request<PhoneInbox>('/api/phone_inbox/link/start', { method: 'POST', body: JSON.stringify({ address, code: code || '' }) }),
  phoneLinkConfirm: () => request<PhoneInbox>('/api/phone_inbox/link/confirm', { method: 'POST' }),
  phoneLinkCancel: () => request<PhoneInbox>('/api/phone_inbox/link/cancel', { method: 'POST' }),
  /** A code for the phone to scan: `text` goes in the QR code, `code` is the number the phone will show. */
  phoneLinkQr: (twoStepCode?: string) => request<{ text: string; code: string; seconds: number }>('/api/phone_inbox/link/qr', {
    method: 'POST', body: JSON.stringify({ code: twoStepCode || '' }),
  }),
  phoneLinkQrConfirm: (code: string) =>
    request<PhoneInbox>('/api/phone_inbox/link/qr/confirm', { method: 'POST', body: JSON.stringify({ code }) }),
  phoneUnlink: (phone: string) => request<PhoneInbox>('/api/phone_inbox/unlink', { method: 'POST', body: JSON.stringify({ phone }) }),
  phoneAddMyAccount: (phone: string) =>
    request<PhoneInbox>('/api/phone_inbox/link/account', { method: 'POST', body: JSON.stringify({ phone }) }),
  phoneRemoveMyAccount: (phone: string) =>
    request<PhoneInbox>('/api/phone_inbox/link/account', { method: 'DELETE', body: JSON.stringify({ phone }) }),
  phoneImportFile: (file: File) => {
    const body = new FormData();
    body.append('file', file);
    return request<{ new: number; already: number; inbox: PhoneInbox }>(
      '/api/phone_inbox/file', { method: 'POST', body, headers: {} });
  },

  // ---------- phone queue, on the phone ----------
  phoneQueue: () => request<PhoneQueue>('/api/phone_queue'),
  queueAdd: (profile: string, transaction: {
    date: string; description: string; amount: number; transaction_type: string; category: string; account: string | null;
  }) => request<PhoneQueue>('/api/phone_queue', { method: 'POST', body: JSON.stringify({ profile, transaction }) }),
  queueCategory: (profile: string, description: string, transaction_type: string) =>
    request<{ category: string }>(`/api/phone_queue/category?${new URLSearchParams({ profile, description, transaction_type })}`),
  queueSend: () => request<PhoneQueue>('/api/phone_queue/send', { method: 'POST' }),
  /** An edit (`after`) or, with null, a delete, for the desktop to ask about. */
  queueChange: (profile: string, transaction_id: string, after: ChangeFields | null) =>
    request<PhoneQueue>('/api/phone_queue/change', { method: 'POST', body: JSON.stringify({ profile, transaction_id, after }) }),
  queueSearch: (on: boolean) => request<PhoneQueue>('/api/phone_queue/search', { method: 'POST', body: JSON.stringify({ on }) }),
  queueRemove: (id: string) => request<PhoneQueue>(`/api/phone_queue/${id}/remove`, { method: 'POST' }),
  queueDue: (profile: string, key: string, add: boolean) =>
    request<PhoneQueue>('/api/phone_queue/due', { method: 'POST', body: JSON.stringify({ profile, key, add }) }),
  /** Seals the queue for the linked desktop and returns it as a file. */
  queueFile: async (): Promise<{ file: File; queue: PhoneQueue }> => {
    const made = await request<PhoneQueue & { name: string }>('/api/phone_queue/file', { method: 'POST' });
    const res = await fetch('/api/phone_queue/file');
    if (!res.ok) throw new ApiError('The file could not be made. Try again.', res.status);
    return { file: new File([await res.blob()], made.name, { type: 'application/octet-stream' }), queue: made };
  },

  syncLogs: (limit = 500) => request<SyncLogEntry[]>(`/api/sync/logs?limit=${limit}`),
};
