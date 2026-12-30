import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { FolderUp, RefreshCw, Sparkles, X } from 'lucide-react';
import { api } from './api';
import { AutoRunTab } from './components/AutoRunTab';
import { CollapsibleProvider } from './components/CollapsibleBox';
import { DailyReportTab } from './components/DailyReportTab';
import { HeaderBar } from './components/HeaderBar';
import { ManualDayTab } from './components/ManualDayTab';
import { PriorityFormulaPanel } from './components/PriorityFormulaPanel';
import { PriorityOptimizerTab } from './components/PriorityOptimizerTab';
import { ProfileSettingsModal } from './components/ProfileSettingsModal';
import { StickyTargetNavBar } from './components/StickyTargetNavBar';
import { WalkForward3TierDashboard } from './components/WalkForward3TierDashboard';
import { WeeklyScheduleTab } from './components/WeeklyScheduleTab';
import {
  ActiveTab,
  AutoRunResponse,
  ChainStep,
  ColumnDefaultTolerance,
  ColumnSchemaItem,
  DATASET_MODE_META,
  DATASET_MODES_ORDER,
  DatasetAudit,
  DatasetMode,
  DatasetProfile,
  DecisionEngineMode,
  GematriaMode,
  ManualDayResponse,
  ManualFilterInput,
  PriceSyncStatus,
  PriorityChain,
  SheetsConfig,
  SheetsSyncResponse,
  WalkForwardDashboardResponse,
  WeeklyScheduleResponse,
} from './types';

interface WorkingChainDraft {
  chainId: string;
  steps: ChainStep[];
  order_mode: 'priority' | 'largest_freq';
}

export const LOCKED_NBA_DIFF_BASE1_STEPS: ChainStep[] = [
  { col_key: 'Net_BCD_Total', mode: 'sign_range', tolerance: 0, enabled: true },
  { col_key: 'Channel_B_Score', mode: 'sign_range', tolerance: 0, enabled: true },
  { col_key: 'Channel_C_Score', mode: 'sign_range', tolerance: 0, enabled: true },
  { col_key: 'Net_Polarity', mode: 'sign_range', tolerance: 0, enabled: true },
  { col_key: 'BCD_Phase', mode: 'exact', tolerance: 0, enabled: true },
  { col_key: 'Ruler_Sync', mode: 'exact', tolerance: 0, enabled: true },
];

export const LOCKED_NBA_BASE1_STEPS: ChainStep[] = [
  { col_key: 'DAY', mode: 'exact', tolerance: 0, enabled: true },
  { col_key: 'BCD_Phase', mode: 'exact', tolerance: 0, enabled: true },
  { col_key: 'Spread_Regime', mode: 'exact', tolerance: 0, enabled: true },
  { col_key: 'Ruler_Sync', mode: 'exact', tolerance: 0, enabled: true },
  { col_key: 'Channel_B_Score', mode: 'range', tolerance: 10.5, enabled: true },
  { col_key: 'Channel_C_Score', mode: 'range', tolerance: 10.5, enabled: true },
];

function inferModeFromProfile(prof?: DatasetProfile | null, pid?: string): DatasetMode {
  const m = (prof?.dataset_mode || prof?.gematria_mode || '') as DatasetMode;
  if (DATASET_MODES_ORDER.includes(m)) return m;
  const id = (prof?.id || pid || '').toLowerCase();
  if (id.includes('player_j1')) return 'PLAYER_J1';
  if (id.includes('scenario_c')) return 'SCENARIO_C';
  if (id.includes('scenario_b')) return 'SCENARIO_B';
  if (id.includes('tricode')) return 'TRICODE';
  if (id.includes('fullname')) return 'FULL_NAME';
  return 'PLAYER_J1';
}

export const App: React.FC = () => {
  const emptyUploadInputRef = useRef<HTMLInputElement | null>(null);
  const [timeframe, setTimeframe] = useState<GematriaMode>('PLAYER_J1');
  const [decisionEngineMode, setDecisionEngineMode] =
    useState<DecisionEngineMode>('HYBRID_ASTRO_FORM');
  const [activeTab, setActiveTab] = useState<ActiveTab>('manual');
  const [allColumns, setAllColumns] = useState<ColumnSchemaItem[]>([]);

  const [profiles, setProfiles] = useState<DatasetProfile[]>([]);
  const [sheetsConfig, setSheetsConfig] = useState<SheetsConfig | null>(null);
  const [activeProfileId, setActiveProfileId] = useState<string>('nba_player_j1');
  const [audit, setAudit] = useState<DatasetAudit | null>(null);
  const [auditsByMode, setAuditsByMode] = useState<Partial<Record<DatasetMode, DatasetAudit | null>>>(
    {}
  );
  const [hasServiceAccountEnv, setHasServiceAccountEnv] = useState<boolean>(false);

  // Top Walk-Forward 3-Tier (100% Coverage, NO_TRADE=0) & PENDING Decision Desk states
  const [wfDashboard, setWfDashboard] = useState<WalkForwardDashboardResponse | null>(null);
  const [isLoadingWf, setIsLoadingWf] = useState<boolean>(false);
  const [selectedPendingDate, setSelectedPendingDate] = useState<string>('');
  const [isDiscoveringChains, setIsDiscoveringChains] = useState<boolean>(false);

  // Header switch: شمول بازی‌های همان شب (Manual Tab only)
  const [includeToday, setIncludeToday] = useState<boolean>(false);
  const [targetDate, setTargetDate] = useState<string>('2026-12-28');
  const [targetGameId, setTargetGameId] = useState<string>('');

  // Tab 1: فیلتر دستی و Excel AutoFilter states
  const [dayFilter, setDayFilter] = useState<string>('TARGET_DAY');
  const [dateSearch, setDateSearch] = useState<string>('');
  const [manualFilters, setManualFilters] = useState<ManualFilterInput[]>([]);
  const [extraCols, setExtraCols] = useState<string[]>([]);
  const [fullColumns, setFullColumns] = useState<boolean>(false);
  const [page, setPage] = useState<number>(1);
  const [manualData, setManualData] = useState<ManualDayResponse | null>(null);

  // Isolated 5-Mode Priority Chains & Empirical Column Defaults
  const [chainsByTf, setChainsByTf] = useState<Record<DatasetMode, PriorityChain[]>>({
    PLAYER_J1: [],
    SCENARIO_C: [],
    SCENARIO_B: [],
    FULL_NAME: [],
    TRICODE: [],
  });
  const [colDefaultsByTf, setColDefaultsByTf] = useState<
    Record<DatasetMode, Record<string, ColumnDefaultTolerance>>
  >({
    PLAYER_J1: {},
    SCENARIO_C: {},
    SCENARIO_B: {},
    FULL_NAME: {},
    TRICODE: {},
  });
  const [activeChainIdByTf, setActiveChainIdByTf] = useState<Record<DatasetMode, string>>({
    PLAYER_J1: DATASET_MODE_META.PLAYER_J1.default_ensemble_id,
    SCENARIO_C: DATASET_MODE_META.SCENARIO_C.default_ensemble_id,
    SCENARIO_B: DATASET_MODE_META.SCENARIO_B.default_ensemble_id,
    FULL_NAME: DATASET_MODE_META.FULL_NAME.default_ensemble_id,
    TRICODE: DATASET_MODE_META.TRICODE.default_ensemble_id,
  });
  const [chains, setChains] = useState<PriorityChain[]>([]);
  const [activeChainId, setActiveChainId] = useState<string>(
    DATASET_MODE_META.PLAYER_J1.default_ensemble_id
  );
  const [workingDraft, setWorkingDraft] = useState<WorkingChainDraft | null>(null);
  const [minSamples, setMinSamples] = useState<number>(5);
  const [autoData, setAutoData] = useState<AutoRunResponse | null>(null);

  const [weeklyWindow, setWeeklyWindow] = useState<string>('season_2026_27');
  const [includePending52, setIncludePending52] = useState<boolean>(true);
  const [weeklyData, setWeeklyData] = useState<WeeklyScheduleResponse | null>(null);

  // 5-Tab Google Sheets + Live NBA CDN Sync / Upload / Settings / Auth states
  const [isSyncing, setIsSyncing] = useState(false);
  const [isSyncingPrices, setIsSyncingPrices] = useState(false);
  const [priceSyncStatus, setPriceSyncStatus] = useState<PriceSyncStatus | null>(null);
  const [isUploading, setIsUploading] = useState(false);
  const [isDownloading, setIsDownloading] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [authEnabled, setAuthEnabled] = useState(false);
  const [isLoggingOut, setIsLoggingOut] = useState(false);
  const [toast, setToast] = useState<{ msg: string; isError: boolean } | null>(null);

  const notify = useCallback((msg: string, isError = false) => {
    setToast({ msg, isError });
    setTimeout(() => {
      setToast((prev) => (prev?.msg === msg ? null : prev));
    }, 6000);
  }, []);

  const refreshPriceStatus = useCallback(async () => {
    try {
      const ps = await api.getPriceSyncStatus();
      if (ps?.price_sync) {
        setPriceSyncStatus(ps.price_sync);
      }
    } catch {
      // Non-fatal
    }
  }, []);

  const resolveFirstGameForDate = useCallback(
    (aud: DatasetAudit | null, dt: string, preferredGameId?: string): string => {
      if (!aud?.games_by_date) return preferredGameId || '';
      const list = aud.games_by_date[dt] || [];
      if (!list.length) return '';
      if (preferredGameId && list.some((g) => g.game_id === preferredGameId)) {
        return preferredGameId;
      }
      return list[0].game_id;
    },
    []
  );

  const handleSelectTargetGame = useCallback(
    (nextDate: string, explicitGameId?: string) => {
      setPage(1);
      setTargetDate(nextDate);
      const gid = resolveFirstGameForDate(audit, nextDate, explicitGameId);
      setTargetGameId(gid);
    },
    [audit, resolveFirstGameForDate]
  );

  const refreshWalkForwardDashboard = useCallback(
    async (
      overrideMode?: DatasetMode,
      overrideProfileId?: string,
      overrideEngine?: DecisionEngineMode,
      overridePendingDate?: string
    ) => {
      const effMode = overrideMode || timeframe;
      const effPid = overrideProfileId || activeProfileId;
      const effEng = overrideEngine || decisionEngineMode;
      const effPDate =
        overridePendingDate !== undefined ? overridePendingDate : selectedPendingDate;
      setIsLoadingWf(true);
      try {
        const res = await api.getWalkForwardDashboard({
          timeframe: effMode,
          dataset_mode: effMode,
          profile_id: effPid,
          decision_engine_mode: effEng,
          pending_date: effPDate || undefined,
          pending_limit: 80,
        });
        setWfDashboard(res);
      } catch {
        setWfDashboard(null);
      } finally {
        setIsLoadingWf(false);
      }
    },
    [timeframe, activeProfileId, decisionEngineMode, selectedPendingDate]
  );

  const handleChangeDecisionEngineMode = useCallback(
    async (nextEngine: DecisionEngineMode) => {
      setDecisionEngineMode(nextEngine);
      try {
        await api.setDecisionEngine(nextEngine);
        await refreshWalkForwardDashboard(timeframe, activeProfileId, nextEngine);
      } catch (err: unknown) {
        notify(err instanceof Error ? err.message : 'خطا در تغییر موتور تصمیم‌گیری', true);
      }
    },
    [timeframe, activeProfileId, refreshWalkForwardDashboard, notify]
  );

  const handleSwitchTimeframe = useCallback(
    async (nextTf: GematriaMode, explicitTargetDate?: string) => {
      if (nextTf === timeframe) {
        if (explicitTargetDate) {
          handleSelectTargetGame(explicitTargetDate);
        }
        return;
      }
      try {
        const nextProfileId = DATASET_MODE_META[nextTf].profile_id;
        const [chainRes, auditRes] = await Promise.all([
          api.getPriorityChains(nextTf, nextProfileId),
          api.getAudit(nextTf).catch(() => null),
        ]);
        api.activateProfile(nextProfileId).catch(() => null);

        const tfChains = chainRes.chains;
        const tfActiveId = chainRes.active_chain_id;
        const tfActiveChain = tfChains.find((c) => c.id === tfActiveId) || tfChains[0] || null;
        const nextAudit = auditRes?.audit || null;

        setChainsByTf((prev) => ({ ...prev, [nextTf]: tfChains }));
        setActiveChainIdByTf((prev) => ({ ...prev, [nextTf]: tfActiveId }));
        if (chainRes.column_defaults) {
          setColDefaultsByTf((prev) => ({
            ...prev,
            [nextTf]: chainRes.column_defaults || {},
          }));
        }
        setAuditsByMode((prev) => ({ ...prev, [nextTf]: nextAudit }));

        const nextDate =
          explicitTargetDate ||
          (nextAudit?.dates?.some((d) => d.date === targetDate)
            ? targetDate
            : nextAudit?.last_settled_date || nextAudit?.max_date || targetDate);
        const nextGid = resolveFirstGameForDate(nextAudit, nextDate, targetGameId);

        setWorkingDraft(null);
        setTimeframe(nextTf);
        setActiveProfileId(auditRes?.profile?.id || nextProfileId);
        setAudit(nextAudit);
        setChains(tfChains);
        setActiveChainId(tfActiveId);
        setMinSamples(tfActiveChain?.min_samples ?? 5);
        setManualFilters([]);
        setIncludeToday(false);
        setPage(1);
        setTargetDate(nextDate);
        setTargetGameId(nextGid);
        if (!nextAudit) {
          setAutoData(null);
          setWeeklyData(null);
          setManualData(null);
        }
        await refreshWalkForwardDashboard(nextTf, nextProfileId, decisionEngineMode);
      } catch (err: unknown) {
        notify(err instanceof Error ? err.message : 'خطا در تغییر حالت دیتاست', true);
      }
    },
    [
      timeframe,
      targetDate,
      targetGameId,
      decisionEngineMode,
      handleSelectTargetGame,
      resolveFirstGameForDate,
      refreshWalkForwardDashboard,
      notify,
    ]
  );

  const loadInitial = useCallback(async () => {
    try {
      const [schemaRes, profRes, authRes, psRes] = await Promise.all([
        api.getSchema(),
        api.getProfiles('PLAYER_J1'),
        api.getAuthStatus().catch(() => ({ auth_enabled: false, authenticated: true })),
        api.getPriceSyncStatus().catch(() => null),
      ]);

      setAuthEnabled(Boolean(authRes.auth_enabled));
      if (psRes?.price_sync) {
        setPriceSyncStatus(psRes.price_sync);
      }
      const mergedCols = [...schemaRes.columns, ...(schemaRes.derived_columns || [])];
      setAllColumns(mergedCols);
      setProfiles(profRes.profiles);
      setSheetsConfig(profRes.sheets_config || null);
      setHasServiceAccountEnv(profRes.has_service_account_env);
      const initEngine = profRes.decision_engine_mode || 'HYBRID_ASTRO_FORM';
      setDecisionEngineMode(initEngine);

      // Load chains and audits for all 5 isolated DatasetModes in parallel
      const modeBundles = await Promise.all(
        DATASET_MODES_ORDER.map(async (m) => {
          const pid = DATASET_MODE_META[m].profile_id;
          const [chRes, audRes] = await Promise.all([
            api.getPriorityChains(m, pid),
            api.getAudit(m).catch(() => null),
          ]);
          return { mode: m, chRes, aud: audRes?.audit || null };
        })
      );

      const nextChainsMap = {} as Record<DatasetMode, PriorityChain[]>;
      const nextDefaultsMap = {} as Record<DatasetMode, Record<string, ColumnDefaultTolerance>>;
      const nextActiveIdsMap = {} as Record<DatasetMode, string>;
      const nextAuditsMap: Partial<Record<DatasetMode, DatasetAudit | null>> = {};

      for (const b of modeBundles) {
        nextChainsMap[b.mode] = b.chRes.chains;
        nextDefaultsMap[b.mode] = b.chRes.column_defaults || {};
        nextActiveIdsMap[b.mode] = b.chRes.active_chain_id;
        nextAuditsMap[b.mode] = b.aud;
      }

      setChainsByTf(nextChainsMap);
      setColDefaultsByTf(nextDefaultsMap);
      setActiveChainIdByTf(nextActiveIdsMap);
      setAuditsByMode(nextAuditsMap);

      // Default to PLAYER_J1 ★ (if PLAYER_J1 has parquet or no tab has parquet yet; else still default to PLAYER_J1 ★)
      const initMode: DatasetMode = 'PLAYER_J1';
      const initPid = DATASET_MODE_META[initMode].profile_id;
      const initAudit = nextAuditsMap[initMode] || null;
      const initChains = nextChainsMap[initMode] || [];
      const initActiveChainId = nextActiveIdsMap[initMode];
      const initActiveChain = initChains.find((c) => c.id === initActiveChainId) || initChains[0];

      setTimeframe(initMode);
      setActiveProfileId(initPid);
      setChains(initChains);
      setActiveChainId(initActiveChainId);
      setWorkingDraft(null);
      setMinSamples(initActiveChain?.min_samples ?? 5);

      if (initAudit) {
        setAudit(initAudit);
        const initDate =
          initAudit.first_pending_date ||
          initAudit.last_settled_date ||
          initAudit.max_date ||
          '2026-12-29';
        setTargetDate(initDate);
        setTargetGameId(resolveFirstGameForDate(initAudit, initDate));
      } else {
        setAudit(null);
        setAutoData(null);
        setWeeklyData(null);
        setManualData(null);
      }

      const wfRes = await api
        .getWalkForwardDashboard({
          timeframe: initMode,
          dataset_mode: initMode,
          profile_id: initPid,
          decision_engine_mode: initEngine,
          pending_limit: 80,
        })
        .catch(() => null);
      setWfDashboard(wfRes);
    } catch (err: unknown) {
      notify(err instanceof Error ? err.message : 'خطا در راه‌اندازی اولیه', true);
    }
  }, [notify, resolveFirstGameForDate]);

  useEffect(() => {
    loadInitial();
  }, [loadInitial]);

  useEffect(() => {
    const timer = window.setInterval(refreshPriceStatus, 60000);
    return () => window.clearInterval(timer);
  }, [refreshPriceStatus]);

  useEffect(() => {
    refreshWalkForwardDashboard();
  }, [refreshWalkForwardDashboard]);

  const activeChain = chains.find((c) => c.id === activeChainId) || chains[0] || null;

  const starterBuiltinSteps = useMemo(() => {
    const base = chains.find((c) => c.locked_builtin && !c.is_ensemble) || chains[0];
    if (base?.steps && base.steps.length > 0) return base.steps;
    return DATASET_MODE_META[timeframe].is_differential
      ? LOCKED_NBA_DIFF_BASE1_STEPS
      : LOCKED_NBA_BASE1_STEPS;
  }, [chains, timeframe]);

  const effectiveSteps = useMemo<ChainStep[]>(() => {
    if (!activeChain || activeChain.is_ensemble) return [];
    if (workingDraft && workingDraft.chainId === activeChain.id) {
      return workingDraft.steps;
    }
    if (activeChain.is_empty && (!activeChain.steps || activeChain.steps.length === 0)) {
      return starterBuiltinSteps;
    }
    return activeChain.steps || [];
  }, [activeChain, workingDraft, starterBuiltinSteps]);

  const effectiveOrderMode = useMemo<'priority' | 'largest_freq'>(() => {
    if (workingDraft && activeChain && workingDraft.chainId === activeChain.id) {
      return workingDraft.order_mode;
    }
    return activeChain?.order_mode || 'priority';
  }, [activeChain, workingDraft]);

  const effectiveActiveChain = useMemo<PriorityChain | null>(() => {
    if (!activeChain) return null;
    return {
      ...activeChain,
      steps: effectiveSteps,
      order_mode: effectiveOrderMode,
      min_samples: minSamples,
    };
  }, [activeChain, effectiveSteps, effectiveOrderMode, minSamples]);

  const hasDataset = Boolean(audit && audit.total_rows > 0);

  const refreshAuto = useCallback(async () => {
    if (!hasDataset || !activeProfileId || !activeChain) return;
    try {
      const res = await api.runAutoNarrowing({
        profile_id: activeProfileId,
        chain_id: activeChain.id,
        timeframe,
        target_date: targetDate,
        target_game_id: targetGameId || undefined,
        include_today: false,
        min_samples: minSamples,
        max_cap: activeChain.max_cap ?? null,
        order_mode: effectiveOrderMode,
        method_badge: activeChain.method_badge,
        steps: activeChain.is_ensemble ? undefined : effectiveSteps,
      });
      setAutoData(res);
      if (res.target_game_id && res.target_game_id !== targetGameId) {
        setTargetGameId(res.target_game_id);
      }
    } catch (err: unknown) {
      notify(err instanceof Error ? err.message : 'خطا در اجرای خودکار مسابقه هدف', true);
    }
  }, [
    hasDataset,
    activeProfileId,
    timeframe,
    targetDate,
    targetGameId,
    minSamples,
    activeChain,
    effectiveOrderMode,
    effectiveSteps,
    notify,
  ]);

  useEffect(() => {
    refreshAuto();
  }, [refreshAuto]);

  const refreshWeekly = useCallback(async () => {
    if (!hasDataset || !activeProfileId || !activeChain) return;
    try {
      const res = await api.getWeeklySchedule({
        profile_id: activeProfileId,
        chain_id: activeChain.id,
        timeframe,
        window: weeklyWindow,
        min_samples: minSamples,
        max_cap: activeChain.max_cap ?? null,
        order_mode: effectiveOrderMode,
        include_pending_52: includePending52,
        steps: activeChain.is_ensemble ? undefined : effectiveSteps,
      });
      setWeeklyData(res);
    } catch (err: unknown) {
      notify(err instanceof Error ? err.message : 'خطا در محاسبه کارنامه تاریخی', true);
    }
  }, [
    hasDataset,
    activeProfileId,
    timeframe,
    weeklyWindow,
    minSamples,
    activeChain,
    effectiveOrderMode,
    effectiveSteps,
    includePending52,
    notify,
  ]);

  useEffect(() => {
    refreshWeekly();
  }, [refreshWeekly]);

  const refreshManual = useCallback(async () => {
    if (!hasDataset || !activeProfileId) return;
    try {
      const res = await api.queryManualDay({
        profile_id: activeProfileId,
        timeframe,
        target_date: targetDate,
        target_game_id: targetGameId || undefined,
        day_filter: dayFilter,
        include_today: includeToday,
        filters: manualFilters,
        date_search: dateSearch,
        page,
        page_size: 20,
        full_columns: fullColumns,
        extra_dropdown_cols: extraCols,
      });
      setManualData(res);
    } catch (err: unknown) {
      notify(err instanceof Error ? err.message : 'خطا در اجرای فیلتر دستی اکسل', true);
    }
  }, [
    hasDataset,
    activeProfileId,
    timeframe,
    targetDate,
    targetGameId,
    dayFilter,
    includeToday,
    manualFilters,
    dateSearch,
    page,
    fullColumns,
    extraCols,
    notify,
  ]);

  useEffect(() => {
    if (activeTab === 'manual') {
      refreshManual();
    }
  }, [activeTab, refreshManual]);

  const handleCopyChainToManualFilters = useCallback(() => {
    if (!autoData || autoData.is_ensemble || activeChain?.is_ensemble) return;
    const appliedSteps = autoData.steps.filter((s) => s.status === 'APPLIED');
    let nextDayFilter = 'ALL';
    const nextFilters: ManualFilterInput[] = [];
    const nextExtras = new Set<string>(extraCols);

    for (const st of appliedSteps) {
      if (st.col_key === 'DAY') {
        nextDayFilter = 'TARGET_DAY';
        continue;
      }
      if (st.col_key === 'Net_BCD_Total') continue; // Derived in-memory column
      if (st.tolerance > 0) {
        nextFilters.push({
          col_key: st.col_key,
          mode: 'range',
          values: [],
          tolerance: st.tolerance,
          enabled: true,
        });
      } else {
        const rawTargetVal = autoData.target_row.cells[st.col_key] || st.applied_value;
        if (rawTargetVal) {
          nextFilters.push({
            col_key: st.col_key,
            mode: 'categorical',
            values: [rawTargetVal],
            lock_target: true,
            enabled: true,
          });
        }
      }
      nextExtras.add(st.col_key);
    }

    setDayFilter(nextDayFilter);
    setExtraCols(Array.from(nextExtras));
    setManualFilters(nextFilters);
    setIncludeToday(false);
    setPage(1);
    setActiveTab('manual');
    notify(
      `${appliedSteps.length} پله اعمال‌شده مسابقه ${autoData.target_row.matchup || autoData.target_date} به پنل فیلتر دستی AutoFilter منتقل شد.`
    );
  }, [autoData, activeChain?.is_ensemble, extraCols, notify]);

  const applySheetsSyncPayload = useCallback(
    async (res: SheetsSyncResponse) => {
      if (res.price_sync) setPriceSyncStatus(res.price_sync);
      if (res.sheets_config) setSheetsConfig(res.sheets_config);
      else if (res.profiles_state?.sheets_config) setSheetsConfig(res.profiles_state.sheets_config);
      if (res.profiles_state?.profiles) setProfiles(res.profiles_state.profiles);

      const mergedAudits: Partial<Record<DatasetMode, DatasetAudit | null>> = {
        ...auditsByMode,
        ...(res.per_mode_audits || {}),
      };
      if (res.player_j1_audit) mergedAudits.PLAYER_J1 = res.player_j1_audit;
      if (res.scenario_c_audit) mergedAudits.SCENARIO_C = res.scenario_c_audit;
      if (res.scenario_b_audit) mergedAudits.SCENARIO_B = res.scenario_b_audit;
      if (res.fullname_audit) mergedAudits.FULL_NAME = res.fullname_audit;
      if (res.tricode_audit) mergedAudits.TRICODE = res.tricode_audit;
      setAuditsByMode(mergedAudits);

      const activeAud = mergedAudits[timeframe] || null;
      if (activeAud) {
        setAudit(activeAud);
        const nextDate =
          activeAud.first_pending_date ||
          activeAud.last_settled_date ||
          activeAud.max_date ||
          targetDate;
        setTargetDate(nextDate);
        setTargetGameId(resolveFirstGameForDate(activeAud, nextDate));
      }

      const chainBundles = await Promise.all(
        DATASET_MODES_ORDER.map(async (m) => ({
          mode: m,
          chRes: await api.getPriorityChains(m, DATASET_MODE_META[m].profile_id),
        }))
      );
      const nextChMap = {} as Record<DatasetMode, PriorityChain[]>;
      const nextDefMap = {} as Record<DatasetMode, Record<string, ColumnDefaultTolerance>>;
      for (const b of chainBundles) {
        nextChMap[b.mode] = b.chRes.chains;
        nextDefMap[b.mode] = b.chRes.column_defaults || {};
      }
      setChainsByTf(nextChMap);
      setColDefaultsByTf(nextDefMap);
      setChains(nextChMap[timeframe] || []);

      await refreshWalkForwardDashboard(timeframe, activeProfileId, decisionEngineMode);
      if (res.message) notify(res.message);
    },
    [
      auditsByMode,
      timeframe,
      activeProfileId,
      decisionEngineMode,
      targetDate,
      resolveFirstGameForDate,
      refreshWalkForwardDashboard,
      notify,
    ]
  );

  const handleSyncSheets = async () => {
    setIsSyncing(true);
    try {
      const res = await api.syncAllSheetsAndNbaCdn({ reconcile_nba_cdn: true });
      await applySheetsSyncPayload(res);
    } catch (err: unknown) {
      notify(err instanceof Error ? err.message : 'خطا در همگام‌سازی هر ۵ تب از Google Sheets', true);
    } finally {
      setIsSyncing(false);
    }
  };

  const handleSaveSheetsConfig = async (payload: {
    spreadsheet_url: string;
    player_j1_tab: string;
    scenario_c_tab: string;
    scenario_b_tab: string;
    fullname_tab: string;
    tricode_tab: string;
    sync_now: boolean;
  }) => {
    setIsSyncing(Boolean(payload.sync_now));
    try {
      const res = await api.saveSheetsConfig(payload);
      setSheetsConfig(res.sheets_config);
      if (res.profiles_state?.profiles) {
        setProfiles(res.profiles_state.profiles);
      }
      setHasServiceAccountEnv(res.has_service_account_env);
      if (res.sync_result) {
        await applySheetsSyncPayload(res.sync_result);
      } else {
        notify('تنظیمات ۵ تب گوگل‌شیت در /app/data/sheets_config.json ذخیره شد.');
      }
    } catch (err: unknown) {
      notify(err instanceof Error ? err.message : 'خطا در ذخیره یا همگام‌سازی شیت‌ها', true);
      throw err;
    } finally {
      setIsSyncing(false);
    }
  };

  const handleDiscoverAndLock = async (modeTarget: DatasetMode | 'ALL') => {
    setIsDiscoveringChains(true);
    try {
      const res = await api.discoverAndLockChains({
        mode: modeTarget,
        min_samples: minSamples,
        max_steps: 6,
      });
      const chainBundles = await Promise.all(
        DATASET_MODES_ORDER.map(async (m) => ({
          mode: m,
          chRes: await api.getPriorityChains(m, DATASET_MODE_META[m].profile_id),
        }))
      );
      const nextChMap = {} as Record<DatasetMode, PriorityChain[]>;
      const nextDefMap = {} as Record<DatasetMode, Record<string, ColumnDefaultTolerance>>;
      const nextActMap = {} as Record<DatasetMode, string>;
      for (const b of chainBundles) {
        nextChMap[b.mode] = b.chRes.chains;
        nextDefMap[b.mode] = b.chRes.column_defaults || {};
        nextActMap[b.mode] = b.chRes.active_chain_id;
      }
      setChainsByTf(nextChMap);
      setColDefaultsByTf(nextDefMap);
      setActiveChainIdByTf(nextActMap);
      setChains(nextChMap[timeframe]);
      setActiveChainId(nextActMap[timeframe]);
      setWorkingDraft(null);
      await refreshWalkForwardDashboard(timeframe, activeProfileId, decisionEngineMode);
      notify(
        `کشف و قفل زنجیره‌های بدون نشت (Train < ${res.train_cutoff_date}, Selection Bias = 0) برای [${res.locked_modes.join(', ')}] انجام شد.`
      );
    } catch (err: unknown) {
      notify(err instanceof Error ? err.message : 'خطا در کشف و قفل زنجیره‌ها', true);
    } finally {
      setIsDiscoveringChains(false);
    }
  };

  const handleSyncPrices = async () => {
    setIsSyncingPrices(true);
    try {
      const res = await api.syncNBAResults();
      if (res.price_sync) {
        setPriceSyncStatus(res.price_sync);
      }
      const audBundles = await Promise.all(
        DATASET_MODES_ORDER.map(async (m) => ({
          mode: m,
          aud: (await api.getAudit(m).catch(() => null))?.audit || null,
        }))
      );
      const nextAudMap: Partial<Record<DatasetMode, DatasetAudit | null>> = {};
      for (const b of audBundles) nextAudMap[b.mode] = b.aud;
      setAuditsByMode(nextAudMap);
      if (nextAudMap[timeframe]) setAudit(nextAudMap[timeframe] || null);
      await Promise.all([
        refreshWalkForwardDashboard(),
        refreshAuto(),
        refreshWeekly(),
        refreshManual(),
      ]);
      notify(res.message);
    } catch (err: unknown) {
      notify(err instanceof Error ? err.message : 'خطا در همگام‌سازی نتایج رسمی NBA', true);
    } finally {
      setIsSyncingPrices(false);
    }
  };

  const handleUploadFile = async (file: File) => {
    setIsUploading(true);
    try {
      const res = await api.uploadDataset(activeProfileId, file);
      setAudit(res.audit);
      setAuditsByMode((prev) => ({ ...prev, [timeframe]: res.audit }));
      setProfiles((prev) => prev.map((p) => (p.id === res.profile.id ? res.profile : p)));
      const nextDate =
        res.audit.first_pending_date ||
        res.audit.last_settled_date ||
        res.audit.max_date ||
        targetDate;
      setTargetDate(nextDate);
      setTargetGameId(resolveFirstGameForDate(res.audit, nextDate));

      const chRes = await api.getPriorityChains(timeframe, activeProfileId);
      setColDefaultsByTf((prev) => ({
        ...prev,
        [timeframe]: chRes.column_defaults || {},
      }));
      await refreshWalkForwardDashboard(timeframe, activeProfileId, decisionEngineMode);
      notify(res.message);
    } catch (err: unknown) {
      notify(err instanceof Error ? err.message : 'خطا در آپلود فایل اکسل NBA', true);
    } finally {
      setIsUploading(false);
    }
  };

  const handleSaveChain = useCallback(
    async (payload: {
      chain_id?: string;
      name?: string;
      method_badge?: string;
      order_mode?: 'priority' | 'largest_freq';
      min_samples?: number;
      max_cap?: number | null;
      steps?: ChainStep[];
      reset_defaults?: boolean;
      delete_chain_id?: string;
    }) => {
      try {
        const res = await api.savePriorityChain({ ...payload, timeframe });
        setWorkingDraft(null);
        setChainsByTf((prev) => ({ ...prev, [timeframe]: res.chains }));
        setActiveChainIdByTf((prev) => ({ ...prev, [timeframe]: res.active_chain_id }));
        if (res.column_defaults) {
          setColDefaultsByTf((prev) => ({
            ...prev,
            [timeframe]: res.column_defaults || prev[timeframe],
          }));
        }
        setChains(res.chains);
        setActiveChainId(res.active_chain_id);
        setMinSamples(res.active_chain?.min_samples ?? 5);
        await refreshWalkForwardDashboard(timeframe, activeProfileId, decisionEngineMode);
      } catch (err: unknown) {
        notify(err instanceof Error ? err.message : 'خطا در ذخیره فرمول اولویت', true);
        throw err;
      }
    },
    [timeframe, activeProfileId, decisionEngineMode, refreshWalkForwardDashboard, notify]
  );

  const handleUpdateWorkingChain = useCallback(
    async (patch: {
      steps?: ChainStep[];
      min_samples?: number;
      order_mode?: 'priority' | 'largest_freq';
    }) => {
      if (!activeChain || activeChain.is_ensemble) return;
      const nextSteps = patch.steps ?? effectiveSteps;
      const nextOrderMode = patch.order_mode ?? effectiveOrderMode;
      const nextMinSamples = patch.min_samples ?? minSamples;

      if (patch.min_samples !== undefined) {
        setMinSamples(patch.min_samples);
      }

      if (activeChain.locked_builtin || activeChain.is_empty) {
        if (activeChain.locked_builtin) {
          const norm = (arr: ChainStep[]) =>
            arr.map((s) => ({
              col_key: s.col_key,
              mode: s.mode,
              tolerance: Number(s.tolerance || 0),
              enabled: s.enabled !== false,
            }));
          const sameAsLocked =
            JSON.stringify(norm(nextSteps)) === JSON.stringify(norm(activeChain.steps || [])) &&
            nextOrderMode === (activeChain.order_mode || 'priority') &&
            nextMinSamples === (activeChain.min_samples ?? 5);
          if (sameAsLocked) {
            setWorkingDraft(null);
            return;
          }
        }
        setWorkingDraft({
          chainId: activeChain.id,
          steps: nextSteps,
          order_mode: nextOrderMode,
        });
        return;
      }

      await handleSaveChain({
        chain_id: activeChain.id,
        name: activeChain.name,
        method_badge: activeChain.method_badge,
        order_mode: nextOrderMode,
        min_samples: nextMinSamples,
        max_cap: activeChain.max_cap ?? null,
        steps: nextSteps,
      });
    },
    [activeChain, effectiveSteps, effectiveOrderMode, minSamples, handleSaveChain]
  );

  const handleDownloadXlsx = async () => {
    setIsDownloading(true);
    try {
      await api.downloadXlsx({
        profile_id: activeProfileId,
        chain_id: activeChain?.id,
        timeframe,
        filters: manualFilters,
        target_date: targetDate,
        target_game_id: targetGameId || undefined,
        walk_forward: !includeToday,
        daily_only: true,
        day_filter: dayFilter,
      });
      notify('خروجی اکسل ۴شیته مسابقات NBA (.xlsx) با موفقیت دانلود شد.');
    } catch (err: unknown) {
      notify(err instanceof Error ? err.message : 'خطا در دانلود اکسل', true);
    } finally {
      setIsDownloading(false);
    }
  };

  const handleLogout = async () => {
    setIsLoggingOut(true);
    try {
      await api.logout();
    } catch {
      // Reload into login gate
    } finally {
      window.location.replace('/');
    }
  };

  const activeProfile = profiles.find((p) => p.id === activeProfileId) || null;
  const isLockedDraftModified = Boolean(
    activeChain?.locked_builtin &&
      !activeChain?.is_ensemble &&
      workingDraft &&
      workingDraft.chainId === activeChain.id
  );

  return (
    <CollapsibleProvider>
      <div dir="rtl" className="min-h-[100dvh] flex flex-col bg-[#F8FAFC] text-slate-900">
        {toast && (
          <div
            className={`fixed bottom-4 left-4 z-50 max-w-lg px-3.5 py-2.5 rounded-lg border shadow-lg text-xs font-bold flex items-center justify-between gap-3 ${
              toast.isError
                ? 'bg-rose-50 border-rose-300 text-rose-800'
                : 'bg-white border-emerald-400 text-slate-800'
            }`}
          >
            <span>{toast.msg}</span>
            <button
              type="button"
              onClick={() => setToast(null)}
              className="text-slate-400 hover:text-slate-700"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          </div>
        )}

        <HeaderBar
          timeframe={timeframe}
          onChangeTimeframe={(tf) => handleSwitchTimeframe(tf)}
          decisionEngineMode={decisionEngineMode}
          onChangeDecisionEngineMode={handleChangeDecisionEngineMode}
          activeTab={activeTab}
          onChangeTab={setActiveTab}
          includeToday={includeToday}
          onToggleIncludeToday={() => {
            setPage(1);
            setIncludeToday((v) => !v);
          }}
          onSync={handleSyncSheets}
          isSyncing={isSyncing}
          sheetsConfig={sheetsConfig}
          onSyncPrices={handleSyncPrices}
          isSyncingPrices={isSyncingPrices}
          priceSyncStatus={priceSyncStatus}
          onUploadFile={handleUploadFile}
          isUploading={isUploading}
          onOpenSettings={() => setSettingsOpen(true)}
          activeProfile={activeProfile}
          audit={audit}
          auditsByMode={auditsByMode}
          activeChain={effectiveActiveChain}
          authEnabled={authEnabled}
          onLogout={handleLogout}
          isLoggingOut={isLoggingOut}
        />

        <main className="flex-1 max-w-[1640px] mx-auto w-full px-4 py-3 flex flex-col gap-3">
          {!audit && (
            <section
              data-testid="nba-empty-db-banner"
              className="rounded-xl border border-emerald-400 bg-gradient-to-l from-slate-950 via-slate-900 to-indigo-950 text-slate-100 p-4 shadow-sm flex flex-wrap items-center justify-between gap-4"
            >
              <div className="space-y-1">
                <div className="flex items-center gap-2 flex-wrap">
                  <span className="inline-flex items-center gap-1.5 rounded-full bg-emerald-400/20 border border-emerald-300/50 px-2.5 py-0.5 text-[11px] font-extrabold text-emerald-200">
                    <Sparkles className="h-3.5 w-3.5 text-emerald-300" />
                    <span>NBA Basketball · ۵ حالت ایزوله Google Sheets · NO_TRADE = 0 (100%)</span>
                  </span>
                </div>
                <h2 className="text-sm sm:text-base font-extrabold text-white">
                  اسلات ایزوله حالت <span className="font-mono text-amber-300">{timeframe}</span> آماده همگام‌سازی ۵ تب از Google Sheets است
                </h2>
                <p className="text-xs text-slate-300 leading-relaxed">
                  با کلیک روی{' '}
                  <b className="text-emerald-300">
                    «همگام‌سازی هر ۵ تب از Google Sheets + نتایج زنده NBA CDN»
                  </b>{' '}
                  هر ۵ حالت ایزوله (<span className="font-mono">PLAYER_J1 ★, SCENARIO_C, SCENARIO_B, FULL_NAME, TRICODE</span>) به صورت ۱۰۰٪ Read-Only در{' '}
                  <span dir="ltr" className="font-mono text-amber-300">
                    /app/data
                  </span>{' '}
                  بارگذاری و با نتایج زنده <span className="font-mono">cdn.nba.com</span> آشتی داده می‌شوند.
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-2 shrink-0">
                <button
                  id="btn-empty-sync-sheets"
                  data-testid="btn-empty-sync-sheets"
                  type="button"
                  onClick={() => {
                    if (sheetsConfig?.spreadsheet_url) handleSyncSheets();
                    else setSettingsOpen(true);
                  }}
                  disabled={isSyncing}
                  className="h-10 px-4 rounded-lg bg-gradient-to-r from-emerald-400 to-teal-300 hover:from-emerald-300 hover:to-teal-200 text-slate-950 text-xs font-extrabold flex items-center gap-2 shadow transition disabled:opacity-50"
                >
                  <RefreshCw className={`h-4 w-4 ${isSyncing ? 'animate-spin' : ''}`} />
                  <span>
                    {isSyncing
                      ? 'در حال همگام‌سازی ۵ تب + NBA CDN...'
                      : 'همگام‌سازی هر ۵ تب از Google Sheets + نتایج زنده NBA CDN'}
                  </span>
                </button>

                <input
                  ref={emptyUploadInputRef}
                  type="file"
                  accept=".xlsx,.xlsm,.csv"
                  className="hidden"
                  onChange={(e) => {
                    const f = e.target.files?.[0];
                    if (f) handleUploadFile(f);
                    e.target.value = '';
                  }}
                />
                <button
                  type="button"
                  onClick={() => emptyUploadInputRef.current?.click()}
                  disabled={isUploading}
                  className="h-10 px-4 rounded-lg border border-slate-600 bg-slate-800 hover:bg-slate-700 text-white text-xs font-bold flex items-center gap-2 transition disabled:opacity-50"
                >
                  <FolderUp className="h-4 w-4 text-amber-300" />
                  <span>{isUploading ? 'در حال پردازش...' : `آپلود اکسل ایزوله (${timeframe})`}</span>
                </button>
              </div>
            </section>
          )}

          {/* 0. Top Dashboard: 3-Engine Switch + 5-Window 100% Coverage 3-Tier Walk-Forward Table + PENDING Decision Desk */}
          <WalkForward3TierDashboard
            datasetMode={timeframe}
            decisionEngineMode={decisionEngineMode}
            onChangeDecisionEngineMode={handleChangeDecisionEngineMode}
            dashboard={wfDashboard}
            isLoading={isLoadingWf}
            onRefresh={() => refreshWalkForwardDashboard()}
            selectedPendingDate={selectedPendingDate}
            onChangePendingDate={(dt) => {
              setSelectedPendingDate(dt);
              refreshWalkForwardDashboard(timeframe, activeProfileId, decisionEngineMode, dt);
            }}
            onDiscoverAndLockMode={handleDiscoverAndLock}
            isDiscovering={isDiscoveringChains}
            onSelectGameForInspect={(dt, gid) => {
              handleSelectTargetGame(dt, gid);
              setActiveTab('auto');
            }}
            onSyncSheets={handleSyncSheets}
            isSyncingSheets={isSyncing}
          />

          {/* 1. Win/Loss Scorecard + Ordered Priority Column Chain Panel */}
          <PriorityFormulaPanel
            timeframe={timeframe}
            allColumns={allColumns}
            columnDefaults={colDefaultsByTf[timeframe]}
            chains={chains}
            activeChain={activeChain}
            liveAuto={autoData}
            workingSteps={effectiveSteps}
            workingOrderMode={effectiveOrderMode}
            isLockedDraftModified={isLockedDraftModified}
            onRevertLockedDraft={() => {
              setWorkingDraft(null);
              setMinSamples(activeChain?.min_samples ?? 5);
            }}
            formulaConsensus={autoData?.formula_consensus}
            scorecardWindow={weeklyWindow}
            onChangeScorecardWindow={setWeeklyWindow}
            scorecardData={weeklyData}
            minSamples={minSamples}
            onChangeMinSamples={setMinSamples}
            onUpdateWorkingChain={handleUpdateWorkingChain}
            onSaveChain={handleSaveChain}
            onCopyChainToManualFilters={handleCopyChainToManualFilters}
            onOpenWeeklyTab={() => setActiveTab('weekly')}
            onNotify={notify}
          />

          {/* 2. Sticky Target Date & Multi-Game Matchup Navigation Bar */}
          <StickyTargetNavBar
            timeframe={timeframe}
            audit={audit}
            targetDate={targetDate}
            onChangeTargetDate={(dt) => handleSelectTargetGame(dt)}
            targetGameId={targetGameId}
            onChangeTargetGameId={(gid) => setTargetGameId(gid)}
            liveAuto={autoData}
            activeChainId={activeChain?.id}
            onSelectChainId={(cid) => {
              handleSaveChain({ chain_id: cid }).catch(() => {});
            }}
          />

          {/* 3. Active Tab Content */}
          {activeTab === 'manual' && (
            <ManualDayTab
              profileId={activeProfileId}
              timeframe={timeframe}
              allColumns={allColumns}
              targetDate={targetDate}
              targetGameId={targetGameId}
              onSelectTargetGame={handleSelectTargetGame}
              dayFilter={dayFilter}
              onChangeDayFilter={setDayFilter}
              includeToday={includeToday}
              dateSearch={dateSearch}
              onChangeDateSearch={setDateSearch}
              filters={manualFilters}
              onChangeFilters={setManualFilters}
              extraCols={extraCols}
              onChangeExtraCols={setExtraCols}
              fullColumns={fullColumns}
              onSetFullColumns={setFullColumns}
              page={page}
              onChangePage={setPage}
              data={manualData}
              onCopyPriorityChainToManual={handleCopyChainToManualFilters}
              onDownloadXlsx={handleDownloadXlsx}
              isDownloading={isDownloading}
              onNotify={(m) => notify(m)}
            />
          )}

          {activeTab === 'auto' && (
            <AutoRunTab
              timeframe={timeframe}
              activeChainId={activeChain?.id}
              fullnameChainId={activeChainIdByTf.FULL_NAME}
              tricodeChainId={activeChainIdByTf.TRICODE}
              onSelectChainId={(cid) => {
                handleSaveChain({ chain_id: cid }).catch(() => {});
              }}
              targetDate={targetDate}
              targetGameId={targetGameId}
              onSelectTargetGame={handleSelectTargetGame}
              data={autoData}
              onCopyToManualFilters={handleCopyChainToManualFilters}
              onSyncSheets={handleSyncSheets}
              isSyncingSheets={isSyncing}
            />
          )}

          {activeTab === 'weekly' && (
            <WeeklyScheduleTab
              profileId={activeProfileId}
              timeframe={timeframe}
              windowRange={weeklyWindow}
              onChangeWindowRange={setWeeklyWindow}
              includePending52={includePending52}
              onTogglePending52={() => setIncludePending52((v) => !v)}
              minSamples={minSamples}
              activeChain={effectiveActiveChain}
              data={weeklyData}
              onJumpToManualWithGame={(dt, gid) => {
                handleSelectTargetGame(dt, gid);
                setActiveTab('manual');
              }}
            />
          )}

          {activeTab === 'optimizer' && (
            <PriorityOptimizerTab
              profileId={activeProfileId}
              timeframe={timeframe}
              targetDate={targetDate}
              targetGameId={targetGameId}
              allColumns={allColumns}
              activeChain={activeChain}
              chains={chains}
              onSaveChain={handleSaveChain}
              onNotify={notify}
            />
          )}

          {activeTab === 'daily_report' && (
            <DailyReportTab
              fullnameChainId={activeChainIdByTf.FULL_NAME}
              tricodeChainId={activeChainIdByTf.TRICODE}
              onJumpToTargetDate={(mode, dt) => {
                handleSwitchTimeframe(mode, dt).then(() => {
                  setActiveTab('auto');
                });
              }}
              onNotify={notify}
            />
          )}
        </main>

        <ProfileSettingsModal
          isOpen={settingsOpen}
          onClose={() => setSettingsOpen(false)}
          profiles={profiles}
          activeProfileId={activeProfileId}
          hasServiceAccountEnv={hasServiceAccountEnv}
          sheetsConfig={sheetsConfig}
          isSyncingSheets={isSyncing}
          onSaveSheetsConfig={handleSaveSheetsConfig}
          onSwitchProfile={async (id) => {
            const res = await api.activateProfile(id);
            const chosen = res.profiles.find((p) => p.id === res.active_profile_id);
            const nextMode = inferModeFromProfile(chosen, res.active_profile_id);
            setWorkingDraft(null);
            setProfiles(res.profiles);
            setActiveProfileId(res.active_profile_id);
            setTimeframe(nextMode);
            setChains(chainsByTf[nextMode]);
            setActiveChainId(activeChainIdByTf[nextMode]);
            setManualFilters([]);
            if (res.active_audit) {
              setAudit(res.active_audit);
              setAuditsByMode((prev) => ({ ...prev, [nextMode]: res.active_audit }));
              const dt =
                res.active_audit.first_pending_date ||
                res.active_audit.last_settled_date ||
                res.active_audit.max_date;
              setTargetDate(dt);
              setTargetGameId(resolveFirstGameForDate(res.active_audit, dt));
            } else {
              setAudit(null);
              setAutoData(null);
              setWeeklyData(null);
              setManualData(null);
            }
            await refreshWalkForwardDashboard(nextMode, res.active_profile_id, decisionEngineMode);
          }}
          onCreateProfile={async (p) => {
            const res = await api.createProfile({ ...p, gematria_mode: p.gematria_mode || timeframe });
            setProfiles(res.profiles);
            setActiveProfileId(res.active_profile_id);
            await loadInitial();
            if (res.sync_error) notify(res.sync_error, true);
            else notify(`پروفایل ${res.profile.name} اضافه شد.`);
          }}
          onDeleteProfile={async (id) => {
            const res = await api.deleteProfile(id);
            setProfiles(res.profiles);
            setActiveProfileId(res.active_profile_id);
            await loadInitial();
          }}
        />
      </div>
    </CollapsibleProvider>
  );
};
