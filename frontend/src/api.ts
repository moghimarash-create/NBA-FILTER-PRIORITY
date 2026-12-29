import {
  AnalyticsReportResponse,
  AutoFilterFacetResponse,
  AutoRunResponse,
  ChainStep,
  ColumnDefaultTolerance,
  ColumnSchemaItem,
  DatasetAudit,
  DatasetMode,
  DatasetProfile,
  DecisionEngineMode,
  DecisionEngineSpecItem,
  DiscoverLockResponse,
  EnsembleLeaderboardResponse,
  FormulaConsensusPayload,
  GematriaMode,
  ManualDayResponse,
  ManualFilterInput,
  NBATeamAuditItem,
  NightlySignalBoardResponse,
  OptimizerResponse,
  PriceSyncResponse,
  PriceSyncStatus,
  PriorityChain,
  SheetsConfig,
  SheetsSyncResponse,
  SignalGatesConfig,
  WalkForwardDashboardResponse,
  WeeklyScheduleResponse,
} from './types';

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, {
    ...init,
    headers: {
      ...(init?.body instanceof FormData ? {} : { 'Content-Type': 'application/json' }),
      ...(init?.headers || {}),
    },
  });
  const data = await res.json().catch(() => null);
  if (res.status === 401 && data && data.auth_locked === true && typeof window !== 'undefined') {
    window.location.reload();
  }
  if (!res.ok || (data && data.ok === false)) {
    const msg = (data && (data.detail || data.message)) || `خطای ارتباط با سرور (${res.status})`;
    throw new Error(msg);
  }
  return data as T;
}

export const api = {
  getAuthStatus(): Promise<{
    auth_enabled: boolean;
    authenticated: boolean;
  }> {
    return requestJson('/api/auth/status');
  },

  logout(): Promise<{
    ok: boolean;
    authenticated: boolean;
    message?: string;
  }> {
    return requestJson('/api/auth/logout', {
      method: 'POST',
    });
  },

  getSchema(): Promise<{
    ok: boolean;
    columns_count: number;
    derived_columns_count?: number;
    train_cutoff_date?: string;
    groups?: Array<{ id: number; title: string }>;
    columns: ColumnSchemaItem[];
    derived_columns?: ColumnSchemaItem[];
  }> {
    return requestJson('/api/schema');
  },

  getProfiles(timeframe?: GematriaMode): Promise<{
    ok: boolean;
    active_profile_id: string;
    decision_engine_mode?: DecisionEngineMode;
    sheets_config?: SheetsConfig;
    profiles: DatasetProfile[];
    active_audit: DatasetAudit | null;
    has_service_account_env: boolean;
  }> {
    const qs = timeframe ? `?timeframe=${encodeURIComponent(timeframe)}` : '';
    return requestJson(`/api/profiles${qs}`);
  },

  getAudit(timeframe: GematriaMode): Promise<{
    ok: boolean;
    profile: DatasetProfile;
    audit: DatasetAudit;
  }> {
    return requestJson(`/api/audit?timeframe=${encodeURIComponent(timeframe)}`);
  },

  activateProfile(profile_id: string): Promise<{
    ok: boolean;
    active_profile_id: string;
    decision_engine_mode?: DecisionEngineMode;
    profiles: DatasetProfile[];
    active_audit: DatasetAudit | null;
  }> {
    return requestJson('/api/profiles/activate', {
      method: 'POST',
      body: JSON.stringify({ profile_id }),
    });
  },

  createProfile(payload: {
    name: string;
    symbol?: string;
    spreadsheet_url: string;
    sheet_tab: string;
    gematria_mode?: GematriaMode;
    auto_sync?: boolean;
  }): Promise<{
    ok: boolean;
    profile: DatasetProfile;
    active_profile_id: string;
    profiles: DatasetProfile[];
    sync_error?: string | null;
  }> {
    return requestJson('/api/profiles', {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },

  deleteProfile(profile_id: string): Promise<{
    ok: boolean;
    active_profile_id: string;
    profiles: DatasetProfile[];
  }> {
    return requestJson(`/api/profiles/${encodeURIComponent(profile_id)}`, {
      method: 'DELETE',
    });
  },

  getSheetsConfig(): Promise<{
    ok: boolean;
    sheets_config: SheetsConfig;
    has_service_account_env: boolean;
  }> {
    return requestJson('/api/sheets/config');
  },

  saveSheetsConfig(payload: {
    spreadsheet_url: string;
    player_j1_tab?: string;
    scenario_c_tab?: string;
    scenario_b_tab?: string;
    fullname_tab?: string;
    tricode_tab?: string;
    sync_now?: boolean;
  }): Promise<{
    ok: boolean;
    sheets_config: SheetsConfig;
    profiles_state: {
      active_profile_id: string;
      sheets_config?: SheetsConfig;
      profiles: DatasetProfile[];
    };
    sync_result?: SheetsSyncResponse | null;
    has_service_account_env: boolean;
  }> {
    return requestJson('/api/sheets/config', {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },

  syncSheets(payload?: {
    spreadsheet_url?: string;
    player_j1_tab?: string;
    scenario_c_tab?: string;
    scenario_b_tab?: string;
    fullname_tab?: string;
    tricode_tab?: string;
    modes?: DatasetMode[];
    reconcile_nba_cdn?: boolean;
  }): Promise<SheetsSyncResponse> {
    return requestJson('/api/sheets/sync', {
      method: 'POST',
      body: JSON.stringify(payload || {}),
    });
  },

  syncAllSheetsAndNbaCdn(payload?: {
    spreadsheet_url?: string;
    reconcile_nba_cdn?: boolean;
  }): Promise<SheetsSyncResponse> {
    return requestJson('/api/sheets/sync-all', {
      method: 'POST',
      body: JSON.stringify(payload || { reconcile_nba_cdn: true }),
    });
  },

  getDecisionEngine(): Promise<{
    ok: boolean;
    decision_engine_mode: DecisionEngineMode;
    spec: DecisionEngineSpecItem;
    available_modes: DecisionEngineSpecItem[];
  }> {
    return requestJson('/api/decision-engine');
  },

  setDecisionEngine(decision_engine_mode: DecisionEngineMode): Promise<{
    ok: boolean;
    decision_engine_mode: DecisionEngineMode;
    updated_at: string;
    spec: DecisionEngineSpecItem;
    available_modes: DecisionEngineSpecItem[];
  }> {
    return requestJson('/api/decision-engine', {
      method: 'POST',
      body: JSON.stringify({ decision_engine_mode }),
    });
  },

  getWalkForwardDashboard(params?: {
    timeframe?: DatasetMode;
    dataset_mode?: DatasetMode;
    profile_id?: string;
    decision_engine_mode?: DecisionEngineMode;
    pending_date?: string;
    pending_limit?: number;
  }): Promise<WalkForwardDashboardResponse> {
    const qs = new URLSearchParams();
    if (params?.timeframe) qs.set('timeframe', params.timeframe);
    if (params?.dataset_mode) qs.set('dataset_mode', params.dataset_mode);
    if (params?.profile_id) qs.set('profile_id', params.profile_id);
    if (params?.decision_engine_mode) qs.set('decision_engine_mode', params.decision_engine_mode);
    if (params?.pending_date) qs.set('pending_date', params.pending_date);
    if (params?.pending_limit !== undefined) qs.set('pending_limit', String(params.pending_limit));
    const qStr = qs.toString();
    return requestJson(`/api/nba/walkforward-dashboard${qStr ? `?${qStr}` : ''}`);
  },

  discoverAndLockChains(payload?: {
    mode?: DatasetMode | 'ALL';
    min_samples?: number;
    max_steps?: number;
  }): Promise<DiscoverLockResponse> {
    return requestJson('/api/optimizer/discover-lock', {
      method: 'POST',
      body: JSON.stringify(payload || { mode: 'ALL', min_samples: 5, max_steps: 6 }),
    });
  },

  syncDataset(profile_id: string): Promise<{
    ok: boolean;
    message: string;
    audit: DatasetAudit;
    per_mode_audits?: Partial<Record<DatasetMode, DatasetAudit>>;
    sheets_config?: SheetsConfig;
    profile: DatasetProfile;
  }> {
    return requestJson(`/api/datasets/${encodeURIComponent(profile_id)}/sync`, {
      method: 'POST',
    });
  },

  uploadDataset(profile_id: string, file: File): Promise<{
    ok: boolean;
    message: string;
    audit: DatasetAudit;
    profile: DatasetProfile;
  }> {
    const fd = new FormData();
    fd.append('file', file);
    return requestJson(`/api/datasets/${encodeURIComponent(profile_id)}/upload`, {
      method: 'POST',
      body: fd,
    });
  },

  getPriceSyncStatus(): Promise<{ ok: boolean; price_sync: PriceSyncStatus }> {
    return requestJson('/api/prices/status');
  },

  syncNBAResults(profile_id?: string): Promise<PriceSyncResponse> {
    return requestJson('/api/prices/sync', {
      method: 'POST',
      body: JSON.stringify({ profile_id: profile_id || null }),
    });
  },

  getNBATeams(): Promise<{ ok: boolean; count: number; teams: NBATeamAuditItem[] }> {
    return requestJson('/api/nba/teams');
  },

  getNightlyBoard(params?: {
    target_date?: string;
    fullname_chain_id?: string;
    tricode_chain_id?: string;
  }): Promise<NightlySignalBoardResponse> {
    const qs = new URLSearchParams();
    if (params?.target_date) qs.set('target_date', params.target_date);
    if (params?.fullname_chain_id) qs.set('fullname_chain_id', params.fullname_chain_id);
    if (params?.tricode_chain_id) qs.set('tricode_chain_id', params.tricode_chain_id);
    const qStr = qs.toString();
    return requestJson(`/api/nba/nightly-board${qStr ? `?${qStr}` : ''}`);
  },

  getAnalyticsReport(params?: {
    window?: string;
    fullname_chain_id?: string;
    tricode_chain_id?: string;
  }): Promise<AnalyticsReportResponse> {
    const qs = new URLSearchParams();
    if (params?.window) qs.set('window', params.window);
    if (params?.fullname_chain_id) qs.set('fullname_chain_id', params.fullname_chain_id);
    if (params?.tricode_chain_id) qs.set('tricode_chain_id', params.tricode_chain_id);
    const qStr = qs.toString();
    return requestJson(`/api/nba/analytics-report${qStr ? `?${qStr}` : ''}`);
  },

  async downloadAnalyticsReportXlsx(params?: {
    window?: string;
    fullname_chain_id?: string;
    tricode_chain_id?: string;
  }): Promise<void> {
    const qs = new URLSearchParams();
    if (params?.window) qs.set('window', params.window);
    if (params?.fullname_chain_id) qs.set('fullname_chain_id', params.fullname_chain_id);
    if (params?.tricode_chain_id) qs.set('tricode_chain_id', params.tricode_chain_id);
    const qStr = qs.toString();
    const res = await fetch(`/api/reports/export.xlsx${qStr ? `?${qStr}` : ''}`);
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: 'خطا در تولید اکسل گزارش تحلیلی' }));
      throw new Error(err.detail || 'خطا در دانلود اکسل گزارش تحلیلی');
    }
    const blob = await res.blob();
    const url = window.URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    const todayStr = new Date().toISOString().slice(0, 10).replace(/-/g, '');
    a.download = `nba_5mode_analytics_report_${todayStr}.xlsx`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    window.URL.revokeObjectURL(url);
  },

  getPriorityChains(
    timeframe: GematriaMode = 'PLAYER_J1',
    profile_id?: string
  ): Promise<{
    ok: boolean;
    timeframe?: GematriaMode;
    gematria_mode?: GematriaMode;
    core_3x3_columns: string[];
    column_defaults?: Record<string, ColumnDefaultTolerance>;
    active_chain_id: string;
    active_chain: PriorityChain;
    chains: PriorityChain[];
  }> {
    const profParam = profile_id ? `&profile_id=${encodeURIComponent(profile_id)}` : '';
    return requestJson(`/api/priority-chains?timeframe=${encodeURIComponent(timeframe)}${profParam}`);
  },

  savePriorityChain(payload: {
    timeframe?: GematriaMode;
    chain_id?: string;
    name?: string;
    method_badge?: string;
    order_mode?: 'priority' | 'largest_freq';
    min_samples?: number;
    max_cap?: number | null;
    steps?: ChainStep[];
    reset_defaults?: boolean;
    delete_chain_id?: string;
  }): Promise<{
    ok: boolean;
    timeframe?: GematriaMode;
    column_defaults?: Record<string, ColumnDefaultTolerance>;
    active_chain_id: string;
    active_chain: PriorityChain;
    chains: PriorityChain[];
  }> {
    return requestJson('/api/priority-chains', {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },

  getFormulaConsensus(payload: {
    timeframe?: GematriaMode;
    target_date?: string;
    target_game_id?: string;
    profile_id?: string;
  }): Promise<FormulaConsensusPayload> {
    const params = new URLSearchParams();
    params.set('timeframe', payload.timeframe || 'PLAYER_J1');
    if (payload.target_date) params.set('target_date', payload.target_date);
    if (payload.target_game_id) params.set('target_game_id', payload.target_game_id);
    if (payload.profile_id) params.set('profile_id', payload.profile_id);
    return requestJson(`/api/priority-chains/consensus?${params.toString()}`);
  },

  getEnsembleLeaderboard(payload: {
    profile_id?: string;
    timeframe?: GematriaMode;
    target_date?: string;
    target_game_id?: string;
    include_self?: boolean;
  }): Promise<EnsembleLeaderboardResponse> {
    const params = new URLSearchParams();
    params.set('timeframe', payload.timeframe || 'PLAYER_J1');
    if (payload.profile_id) params.set('profile_id', payload.profile_id);
    if (payload.target_date) params.set('target_date', payload.target_date);
    if (payload.target_game_id) params.set('target_game_id', payload.target_game_id);
    if (payload.include_self !== undefined) params.set('include_self', String(payload.include_self));
    return requestJson(`/api/ensemble-leaderboard?${params.toString()}`);
  },

  getAutoFilterFacet(payload: {
    profile_id: string;
    timeframe?: GematriaMode;
    col_key: string;
    target_date?: string;
    target_game_id?: string;
    day_filter: string;
    include_today: boolean;
    filters: ManualFilterInput[];
    search?: string;
    limit?: number;
  }): Promise<AutoFilterFacetResponse> {
    const encoded = encodeURIComponent(JSON.stringify(payload));
    return requestJson(`/api/autofilter/facet?q=${encoded}`);
  },

  queryManualDay(payload: {
    profile_id: string;
    timeframe?: GematriaMode;
    target_date?: string;
    target_game_id?: string;
    day_filter: string;
    include_today: boolean;
    filters: ManualFilterInput[];
    date_search: string;
    page: number;
    page_size: number;
    full_columns: boolean;
    extra_dropdown_cols: string[];
  }): Promise<ManualDayResponse> {
    const encoded = encodeURIComponent(JSON.stringify(payload));
    return requestJson(`/api/manual/query?q=${encoded}`);
  },

  runAutoNarrowing(payload: {
    profile_id: string;
    chain_id?: string;
    timeframe?: GematriaMode;
    target_date?: string;
    target_game_id?: string;
    include_today: boolean;
    min_samples?: number;
    max_cap?: number | null;
    order_mode?: string;
    method_badge?: string;
    steps?: ChainStep[];
  }): Promise<AutoRunResponse> {
    const encoded = encodeURIComponent(JSON.stringify(payload));
    return requestJson(`/api/auto/run?q=${encoded}`);
  },

  getWeeklySchedule(payload: {
    profile_id: string;
    chain_id?: string;
    timeframe?: GematriaMode;
    window: string;
    min_samples?: number;
    max_cap?: number | null;
    order_mode?: string;
    include_pending_52: boolean;
    start_date?: string;
    end_date?: string;
    steps?: ChainStep[];
  }): Promise<WeeklyScheduleResponse> {
    const encoded = encodeURIComponent(JSON.stringify(payload));
    return requestJson(`/api/weekly/schedule?q=${encoded}`);
  },

  getGatesConfig(): Promise<{
    ok: boolean;
    gates_config: SignalGatesConfig;
  }> {
    return requestJson('/api/gates/config');
  },

  saveGatesConfig(patch: Partial<SignalGatesConfig>): Promise<{
    ok: boolean;
    gates_config: SignalGatesConfig;
    message?: string;
  }> {
    return requestJson('/api/gates/config', {
      method: 'POST',
      body: JSON.stringify(patch),
    });
  },

  runPriorityOptimizer(payload: {
    profile_id: string;
    timeframe?: GematriaMode;
    min_samples: number;
    max_steps: number;
    require_day_first: boolean;
    enforce_matchup_early?: boolean;
    target_window: string;
  }): Promise<OptimizerResponse> {
    const encoded = encodeURIComponent(JSON.stringify(payload));
    return requestJson(`/api/optimizer/optimize?q=${encoded}`);
  },

  async downloadXlsx(payload: {
    profile_id: string;
    chain_id?: string;
    timeframe?: GematriaMode;
    filters: ManualFilterInput[];
    target_date?: string;
    target_game_id?: string;
    walk_forward: boolean;
    daily_only: boolean;
    day_filter?: string;
  }): Promise<void> {
    const encoded = encodeURIComponent(JSON.stringify(payload));
    const res = await fetch(`/api/export/xlsx?q=${encoded}`);
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: 'خطا در تولید فایل اکسل' }));
      throw new Error(err.detail || 'خطا در دانلود فایل اکسل');
    }
    const blob = await res.blob();
    const url = window.URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = 'nba_filter_priority_export.xlsx';
    document.body.appendChild(a);
    a.click();
    a.remove();
    window.URL.revokeObjectURL(url);
  },
};
