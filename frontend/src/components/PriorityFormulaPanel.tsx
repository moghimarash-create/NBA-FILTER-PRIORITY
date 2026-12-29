import React, { useMemo, useState } from 'react';
import {
  ArrowLeft,
  ArrowRight,
  ArrowUpLeft,
  BarChart3,
  CheckCircle2,
  CopyCheck,
  GitMerge,
  Layers,
  Lock,
  Plus,
  RotateCcw,
  ShieldCheck,
  Sparkles,
  Trash2,
  X,
  XCircle,
  Zap,
} from 'lucide-react';
import {
  AutoRunResponse,
  ChainStep,
  ColumnDefaultTolerance,
  ColumnSchemaItem,
  DATASET_MODE_META,
  FormulaConsensusPayload,
  GematriaMode,
  PriorityChain,
  WeeklyScheduleResponse,
} from '../types';
import { CollapsibleBox } from './CollapsibleBox';
import { FormulaConsensusBadge } from './FormulaConsensusBadge';
import { ResultBadge } from './TableBadges';

interface Props {
  timeframe?: GematriaMode;
  allColumns: ColumnSchemaItem[];
  columnDefaults?: Record<string, ColumnDefaultTolerance>;
  chains: PriorityChain[];
  activeChain: PriorityChain | null;
  liveAuto?: AutoRunResponse | null;
  workingSteps: ChainStep[];
  workingOrderMode: 'priority' | 'largest_freq';
  isLockedDraftModified?: boolean;
  onRevertLockedDraft?: () => void;
  formulaConsensus?: FormulaConsensusPayload | null;
  scorecardWindow: string;
  onChangeScorecardWindow: (w: string) => void;
  scorecardData: WeeklyScheduleResponse | null;
  minSamples: number;
  onChangeMinSamples: (n: number) => void;
  onUpdateWorkingChain: (patch: {
    steps?: ChainStep[];
    min_samples?: number;
    order_mode?: 'priority' | 'largest_freq';
  }) => Promise<void>;
  onSaveChain: (payload: {
    chain_id?: string;
    name?: string;
    method_badge?: string;
    order_mode?: 'priority' | 'largest_freq';
    min_samples?: number;
    max_cap?: number | null;
    steps?: ChainStep[];
    reset_defaults?: boolean;
    delete_chain_id?: string;
  }) => Promise<void>;
  onCopyChainToManualFilters: () => void;
  onOpenWeeklyTab: () => void;
  onNotify: (msg: string, isError?: boolean) => void;
}

function formatChainOptionLabel(ch: PriorityChain): string {
  if (ch.name.startsWith('🔒')) return ch.name;
  if (ch.locked_builtin) return `🔒 ${ch.name}`;
  return ch.name;
}

export const PriorityFormulaPanel: React.FC<Props> = ({
  timeframe = 'PLAYER_J1',
  allColumns,
  columnDefaults = {},
  chains,
  activeChain,
  liveAuto = null,
  workingSteps,
  workingOrderMode,
  isLockedDraftModified = false,
  onRevertLockedDraft,
  formulaConsensus,
  scorecardWindow,
  onChangeScorecardWindow,
  scorecardData,
  minSamples,
  onChangeMinSamples,
  onUpdateWorkingChain,
  onSaveChain,
  onCopyChainToManualFilters,
  onOpenWeeklyTab,
  onNotify,
}) => {
  const [addColKey, setAddColKey] = useState<string>('');
  const [addTol, setAddTol] = useState<string>('0');
  const [saveNewName, setSaveNewName] = useState<string>('');
  const [showSaveModal, setShowSaveModal] = useState<boolean>(false);
  const [confirmBase1Open, setConfirmBase1Open] = useState<boolean>(false);

  const modeMeta = DATASET_MODE_META[timeframe];
  const isTricode = timeframe === 'TRICODE';
  const isEnsembleActive = Boolean(activeChain?.is_ensemble);
  const ensembleMeta = isEnsembleActive ? liveAuto?.ensemble ?? null : null;
  const steps = workingSteps;
  const summary = scorecardData?.summary;

  const groupedChains = useMemo(() => {
    const baseBuiltins: PriorityChain[] = [];
    const discoveryAndCustom: PriorityChain[] = [];
    const ensembles: PriorityChain[] = [];
    for (const ch of chains) {
      if (ch.is_ensemble) {
        ensembles.push(ch);
      } else if (ch.locked_builtin) {
        baseBuiltins.push(ch);
      } else {
        discoveryAndCustom.push(ch);
      }
    }
    return { baseBuiltins, discoveryAndCustom, ensembles };
  }, [chains]);

  const colMap = useMemo(() => {
    const m: Record<string, ColumnSchemaItem> = {};
    for (const c of allColumns) m[c.col_key] = c;
    return m;
  }, [allColumns]);

  // Allowed predictive columns (excluding Spread_C_vs_B & Spread_Regime in differential modes)
  const predictiveCols = useMemo(
    () =>
      allColumns.filter((c) => {
        if (c.kind === 'blank' || c.kind === 'date' || c.is_outcome) return false;
        if (c.col_key === 'Row' || c.col_key === 'Is_Same_Weekday') return false;
        if (
          modeMeta.is_differential &&
          (c.col_key === 'Spread_C_vs_B' || c.col_key === 'Spread_Regime')
        ) {
          return false;
        }
        return true;
      }),
    [allColumns, modeMeta.is_differential]
  );

  const resolveEmpiricalStepDefault = (
    colKey: string
  ): { mode: 'exact' | 'range' | 'sign_range'; tolerance: number } => {
    const emp = columnDefaults[colKey];
    if (emp) {
      return {
        mode: emp.mode,
        tolerance: emp.mode === 'range' || emp.mode === 'sign_range' ? emp.tolerance : 0,
      };
    }
    const meta = colMap[colKey];
    if (meta?.has_numeric) {
      return { mode: modeMeta.is_differential ? 'sign_range' : 'range', tolerance: 0 };
    }
    return { mode: 'exact', tolerance: 0 };
  };

  const handleToggleStep = async (idx: number) => {
    const next = steps.map((s, i) => (i === idx ? { ...s, enabled: !s.enabled } : s));
    await onUpdateWorkingChain({ steps: next });
  };

  const handleMoveStep = async (idx: number, dir: -1 | 1) => {
    const target = idx + dir;
    if (target < 0 || target >= steps.length) return;
    const next = [...steps];
    const [picked] = next.splice(idx, 1);
    next.splice(target, 0, picked);
    await onUpdateWorkingChain({ steps: next });
  };

  const handleRemoveStep = async (idx: number) => {
    const next = steps.filter((_, i) => i !== idx);
    await onUpdateWorkingChain({ steps: next });
  };

  const handleChangeStepColumn = async (idx: number, nextColKey: string) => {
    if (!nextColKey) return;
    const def = resolveEmpiricalStepDefault(nextColKey);
    const next = steps.map((s, i) =>
      i === idx
        ? {
            ...s,
            col_key: nextColKey,
            mode: def.mode,
            tolerance: def.tolerance,
            label: undefined,
          }
        : s
    );
    await onUpdateWorkingChain({ steps: next });
  };

  const handleChangeStepTol = async (idx: number, nextTol: number) => {
    const next = steps.map((s, i) => {
      if (i !== idx) return s;
      const emp = columnDefaults[s.col_key];
      const nextMode: 'exact' | 'range' | 'sign_range' =
        emp?.mode === 'sign_range' || s.mode === 'sign_range'
          ? 'sign_range'
          : nextTol > 0
          ? 'range'
          : 'exact';
      return {
        ...s,
        tolerance: nextTol,
        mode: nextMode,
      };
    });
    await onUpdateWorkingChain({ steps: next });
  };

  const handleSelectAddCol = (nextColKey: string) => {
    setAddColKey(nextColKey);
    if (!nextColKey) {
      setAddTol('0');
      return;
    }
    const def = resolveEmpiricalStepDefault(nextColKey);
    setAddTol(String(def.tolerance));
  };

  const handleAddStep = async () => {
    if (!addColKey) return;
    const meta = colMap[addColKey];
    const emp = columnDefaults[addColKey];
    const canNum = emp ? emp.has_numeric_bounds : Boolean(meta?.has_numeric);
    const t = canNum ? Math.max(0, Number(addTol) || 0) : 0;
    const stepMode: 'exact' | 'range' | 'sign_range' =
      emp?.mode === 'sign_range' ? 'sign_range' : t > 0 ? 'range' : 'exact';
    const next: ChainStep[] = [
      ...steps,
      {
        col_key: addColKey,
        mode: stepMode,
        tolerance: t,
        enabled: true,
      },
    ];
    await onUpdateWorkingChain({ steps: next });
    setAddColKey('');
    setAddTol('0');
  };

  const handleConfirmSaveIntoBase1 = async () => {
    if (!activeChain || activeChain.is_ensemble || steps.length === 0) return;
    await onSaveChain({
      chain_id: modeMeta.base1_id,
      method_badge: `${modeMeta.badge_prefix}-BASE1`,
      order_mode: workingOrderMode,
      min_samples: minSamples,
      max_cap: activeChain.max_cap ?? null,
      steps,
    });
    setConfirmBase1Open(false);
    onNotify(
      `فرمول فعلی (${timeframe}) با موفقیت در اسلات ایزوله «🔒 فرمول پایه ۱» قفل و عضو اول توافق مرجع ۳تایی شد.`
    );
  };

  const handleSaveIntoDiscoverySlot = async (slotNum: 1 | 2) => {
    if (!activeChain || activeChain.is_ensemble) return;
    const slotId = slotNum === 1 ? modeMeta.disc1_id : modeMeta.disc2_id;
    await onSaveChain({
      chain_id: slotId,
      method_badge: `${modeMeta.badge_prefix}-DISC-${slotNum}`,
      order_mode: workingOrderMode,
      min_samples: minSamples,
      max_cap: activeChain.max_cap ?? null,
      steps,
    });
    onNotify(
      `فرمول فعلی (${timeframe}) با موفقیت در اسلات ایزوله «🧪 فرمول کشف ${slotNum}» ذخیره شد.`
    );
  };

  const handleSaveAsNewFormula = async () => {
    if (!activeChain || activeChain.is_ensemble) return;
    const cleanName = saveNewName.trim();
    await onSaveChain({
      name: cleanName || undefined,
      method_badge: `${modeMeta.badge_prefix}-USER`,
      order_mode: workingOrderMode,
      min_samples: minSamples,
      max_cap: activeChain.max_cap ?? null,
      steps,
    });
    setSaveNewName('');
    setShowSaveModal(false);
    onNotify(`فرمول اولویت جدید برای حالت ${timeframe} ذخیره و فعال شد.`);
  };

  const handleDeleteOrClearSlot = async () => {
    if (!activeChain || activeChain.locked_builtin || activeChain.is_ensemble) return;
    const wasDisc = Boolean(activeChain.is_discovery_slot);
    await onSaveChain({ delete_chain_id: activeChain.id });
    onNotify(
      wasDisc
        ? 'اسلات کشف پاک‌سازی شد و آماده ذخیره فرمول جدید است.'
        : 'فرمول سفارشی حذف شد.'
    );
  };

  const windowOptions: ReadonlyArray<readonly [string, string]> = [
    ['14d', '۱۴ روز اخیر'],
    ['30d', '۳۰ روز اخیر'],
    ['90d', '۹۰ روز اخیر'],
    ['train_2022_26', '۴ فصل Train ۲۲-۲۶'],
    ['season_2026_27', 'فصل جاری ۲۰۲۶-۲۷'],
    ['all', 'کل ۵ فصل'],
  ];

  const pendingGamesCount = summary?.pending_games ?? summary?.pending_days ?? 0;
  const tier3 = summary?.tier_3of3;
  const tier2 = summary?.tier_2of3;
  const actSig = summary?.actionable_signals;
  const ntSig = summary?.no_trade_signals;

  const kpiCollapsedPills = summary ? (
    <>
      {actSig && (
        <span className="rounded bg-emerald-600 text-white px-2 py-0.5 font-mono font-extrabold ltr-num">
          ✅ Actionable: {actSig.win_rate_pct.toFixed(1)}% ({actSig.wins}/{actSig.games})
        </span>
      )}
      <span className="rounded bg-amber-100 border border-amber-300 text-amber-950 px-2 py-0.5 font-mono font-extrabold ltr-num">
        کل: {summary.overall_win_rate_pct.toFixed(1)}% ({summary.settled_wins}W/{summary.settled_losses}L)
      </span>
      {tier3 && (
        <span className="rounded bg-orange-100 border border-orange-300 text-orange-950 px-2 py-0.5 font-mono font-extrabold ltr-num">
          3/3 ★: {tier3.win_rate_pct.toFixed(1)}% ({tier3.wins}/{tier3.games})
        </span>
      )}
      {ntSig && (
        <span className="rounded bg-rose-50 border border-rose-300 text-rose-900 px-2 py-0.5 font-mono font-bold ltr-num">
          ⛔ NO_TRADE: {ntSig.games} (دفع {ntSig.avoided_losses} باخت)
        </span>
      )}
    </>
  ) : null;

  const enabledStepsPreview = steps
    .filter((s) => s.enabled)
    .map((s) => s.col_key.replace('ELE-', ''))
    .slice(0, 5)
    .join(' → ');

  const chainCollapsedPills = activeChain ? (
    <>
      <span className="rounded bg-slate-900 text-amber-300 px-2 py-0.5 font-bold">
        {activeChain.method_badge}
      </span>
      {isEnsembleActive ? (
        <span className="rounded bg-indigo-50 border border-indigo-300 text-indigo-950 px-2 py-0.5 font-bold">
          {ensembleMeta
            ? `${ensembleMeta.vote_badge} · ${
                ensembleMeta.pool_mode === 'aligned' ? 'Aligned' : 'Union'
              } · N=${ensembleMeta.unique_twins_count}`
            : activeChain.pool_mode === 'aligned'
            ? 'استخر هم‌جهت اکثریت (Aligned)'
            : 'استخر یکتای کل (Union)'}
        </span>
      ) : (
        <span
          dir="ltr"
          className="rounded bg-white border border-slate-300 text-slate-800 px-2 py-0.5 font-mono font-bold"
        >
          {enabledStepsPreview || '—'}
        </span>
      )}
    </>
  ) : null;

  return (
    <section
      id="priority-winloss-scorecard"
      data-testid="priority-winloss-scorecard"
      className="rounded-xl border border-slate-200 bg-white p-3.5 shadow-xs space-y-2.5"
    >
      {/* Top Bar: Title + Window Switcher + Zero-Leakage Badge + Live Formula Consensus + Copy to Manual */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <div className="flex items-center gap-1.5">
            <Sparkles
              className={`h-4 w-4 ${
                modeMeta.is_differential
                  ? 'text-emerald-600'
                  : isTricode
                  ? 'text-indigo-600'
                  : 'text-orange-600'
              }`}
            />
            <h2 className="text-xs sm:text-sm font-extrabold text-slate-900">
              کارنامه تک‌بازی قیف اولویت ({modeMeta.short_fa} · {modeMeta.subtitle_fa})
            </h2>
          </div>

          <div className="inline-flex rounded-lg border border-slate-300 bg-slate-100 p-0.5 text-[11px]">
            {windowOptions.map(([wk, lbl]) => (
              <button
                key={wk}
                id={`scorecard-window-${wk}`}
                type="button"
                onClick={() => onChangeScorecardWindow(wk)}
                className={`px-2.5 py-1 rounded-md font-bold transition-colors ${
                  scorecardWindow === wk
                    ? 'bg-slate-900 text-amber-300 shadow-2xs'
                    : 'text-slate-600 hover:text-slate-950'
                }`}
              >
                {lbl}
              </button>
            ))}
          </div>

          <span
            className={`inline-flex items-center gap-1 rounded border px-2 py-0.5 text-[11px] font-bold ${
              isTricode
                ? 'bg-indigo-50 border-indigo-200 text-indigo-900'
                : 'bg-orange-50 border-orange-200 text-orange-950'
            }`}
          >
            <ShieldCheck className="h-3.5 w-3.5 text-emerald-600" />
            <span>گارد صفر نشت هم‌شب (Game_Date_ET &lt; Target) · N = N_UP + N_DOWN</span>
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {liveAuto?.signal_gate && (
            <span
              data-testid="scorecard-target-gate-badge"
              className={`inline-flex items-center gap-1 rounded-md border px-2 py-0.5 text-[11px] font-extrabold ${
                liveAuto.signal_gate.is_actionable
                  ? 'bg-emerald-100 border-emerald-400 text-emerald-950'
                  : liveAuto.signal_gate.is_mismatch_veto
                  ? 'bg-rose-100 border-rose-400 text-rose-950'
                  : 'bg-amber-100 border-amber-300 text-amber-950'
              }`}
            >
              {liveAuto.signal_gate.badge_fa}
            </span>
          )}

          {formulaConsensus && (
            <FormulaConsensusBadge
              consensus={formulaConsensus}
              activeChainId={activeChain?.id}
              onSelectChainId={(cid) => onSaveChain({ chain_id: cid })}
              variant="light"
            />
          )}

          <button
            id="copy-chain-to-manual-btn"
            type="button"
            disabled={isEnsembleActive}
            onClick={onCopyChainToManualFilters}
            className="h-7 px-2.5 rounded-md border border-sky-300 bg-sky-50 hover:bg-sky-100 text-sky-900 text-[11px] font-bold flex items-center gap-1 disabled:opacity-40 disabled:cursor-not-allowed"
            title={
              isEnsembleActive
                ? 'در حالت فرمول توافقی چندپایه، ابتدا با دکمه پرش به یکی از فرمول‌های عضو سوییچ کنید'
                : 'کپی مقادیر مسابقه هدف در ستون‌های زنجیره اولویت فعال به تب ۱ (Excel AutoFilter)'
            }
          >
            <CopyCheck className="h-3.5 w-3.5 text-sky-700" />
            <span>کپی پله‌ها به فیلتر دستی مسابقه هدف</span>
          </button>
        </div>
      </div>

      {/* Box 1: Collapsible 5 KPI Scorecard Cards (Actionable Pure Signals, NO_TRADE Gate, 3/3 ★, Raw All Games, Upcoming PENDING) */}
      <CollapsibleBox
        storageKey="top_kpi_cards"
        title={`۵ کارت کارنامه بدون نشت داده (${timeframe}): سیگنال خالص قابل معامله (Actionable)، گیت NO_TRADE، توافق ۳/۳ ★ و کل بازی‌ها`}
        icon={<BarChart3 className="h-3.5 w-3.5 text-emerald-700" />}
        summaryPills={kpiCollapsedPills}
        className="rounded-lg border border-slate-200 bg-white overflow-hidden"
        headerClassName="px-3 py-1.5 bg-slate-50/80 hover:bg-slate-100/70 transition-colors"
        bodyClassName="p-2.5 border-t border-slate-200/70"
      >
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-2.5">
          {/* Card 1: Actionable Pure Signals (Passes 3/3 + Purity + Mismatch Veto) */}
          <div
            onClick={onOpenWeeklyTab}
            data-testid="scorecard-kpi-actionable-card"
            className="rounded-lg border-2 border-emerald-400 bg-gradient-to-br from-emerald-50 via-white to-teal-50/70 hover:bg-emerald-100/60 px-3 py-2 flex items-center justify-between cursor-pointer transition-colors"
            title="سیگنال‌های خالص قابل معامله پس از عبور از گیت NO_TRADE و وتوی MISMATCH_VETO"
          >
            <div>
              <div className="text-[11px] font-extrabold text-emerald-950">
                ✅ سیگنال‌های خالص قابل معامله
              </div>
              <div className="text-[10px] text-emerald-900 font-mono mt-0.5" dir="ltr">
                {actSig ? `${actSig.wins}W / ${actSig.losses}L (N=${actSig.games})` : '0W / 0L'}
              </div>
              <div className="text-[10px] text-emerald-800 font-semibold mt-0.5">
                پوشش خالص:{' '}
                <b className="font-mono ltr-num">{actSig ? `${actSig.coverage_pct}%` : '0%'}</b>
              </div>
            </div>
            <div
              data-testid="scorecard-kpi-actionable"
              dir="ltr"
              className="font-mono text-xl sm:text-2xl font-extrabold text-emerald-900 tabular-nums"
            >
              {actSig && actSig.games > 0 ? `${actSig.win_rate_pct.toFixed(1)}%` : '—'}
            </div>
          </div>

          {/* Card 2: Filtered NO_TRADE / MISMATCH_VETO Games */}
          <div
            onClick={onOpenWeeklyTab}
            data-testid="scorecard-kpi-notrade-card"
            className="rounded-lg border border-rose-300 bg-rose-50/70 hover:bg-rose-100/60 px-3 py-2 flex items-center justify-between cursor-pointer transition-colors"
            title="بازی‌های فیلترشده توسط گیت NO_TRADE (۲/۳ یا خلوص پایین) و وتوی اختلاف قدرت فصل (MISMATCH_VETO)"
          >
            <div>
              <div className="text-[11px] font-extrabold text-rose-950">
                ⛔ گیت NO_TRADE و وتوی قدرت
              </div>
              <div className="text-[10px] text-rose-900 font-semibold mt-0.5">
                دفع باخت: <b className="font-mono ltr-num">{ntSig?.avoided_losses ?? 0}</b> از{' '}
                <b className="font-mono ltr-num">{ntSig?.games ?? 0}</b> بازی
              </div>
              <div className="text-[10px] text-rose-800 font-semibold mt-0.5">
                وتوی MISMATCH:{' '}
                <b className="font-mono ltr-num">{ntSig?.mismatch_veto_games ?? 0}</b> (دفع{' '}
                <b className="font-mono ltr-num">{ntSig?.mismatch_avoided_losses ?? 0}</b> باخت)
              </div>
            </div>
            <div
              data-testid="scorecard-kpi-notrade"
              dir="ltr"
              className="font-mono text-lg sm:text-xl font-extrabold text-rose-800 tabular-nums"
            >
              {ntSig ? `${ntSig.games}` : '0'}
            </div>
          </div>

          {/* Card 3: Unanimous 3/3 ★ Consensus Scorecard */}
          <div
            onClick={onOpenWeeklyTab}
            className="rounded-lg border border-amber-300 bg-amber-50/80 hover:bg-amber-100/70 px-3 py-2 flex items-center justify-between cursor-pointer transition-colors"
          >
            <div>
              <div className="text-[11px] font-extrabold text-amber-950">
                توافق کامل ۳/۳ ★ (کاندیدای کمبو)
              </div>
              <div className="text-[10px] text-amber-900 font-mono mt-0.5" dir="ltr">
                {tier3 ? `${tier3.wins}W / ${tier3.losses}L (N=${tier3.games})` : '0W / 0L'}
              </div>
              <div className="text-[10px] text-amber-800 font-semibold mt-0.5">
                ۲/۳ اکثریت:{' '}
                <b className="font-mono ltr-num">
                  {tier2 && tier2.games > 0 ? `${tier2.win_rate_pct.toFixed(1)}%` : '0%'}
                </b>
              </div>
            </div>
            <div
              data-testid="scorecard-kpi-3of3"
              dir="ltr"
              className="font-mono text-xl sm:text-2xl font-extrabold text-amber-950 tabular-nums"
            >
              {tier3 && tier3.games > 0 ? `${tier3.win_rate_pct.toFixed(1)}%` : '—'}
            </div>
          </div>

          {/* Card 4: Overall Raw Win / Loss */}
          <div
            onClick={onOpenWeeklyTab}
            className="rounded-lg border border-slate-200 bg-slate-50/85 hover:bg-slate-100/80 px-3 py-2 flex items-center justify-between cursor-pointer transition-colors"
            title="نرخ برد خام تمام بازی‌های تسویه‌شده (قبل از فیلتر گیت NO_TRADE)"
          >
            <div>
              <div className="text-[11px] font-bold text-slate-900">
                کل خام ({summary?.settled_wins ?? 0}W / {summary?.settled_losses ?? 0}L)
              </div>
              <div className="text-[10px] text-emerald-800 font-mono mt-0.5" dir="ltr">
                Home(UP): {(summary?.up_signals?.win_rate_pct ?? 0).toFixed(1)}%
              </div>
              <div className="text-[10px] text-rose-800 font-mono mt-0.5" dir="ltr">
                Away(DN): {(summary?.down_signals?.win_rate_pct ?? 0).toFixed(1)}%
              </div>
            </div>
            <div
              data-testid="scorecard-kpi-winrate"
              dir="ltr"
              className="font-mono text-xl sm:text-2xl font-extrabold text-slate-900 tabular-nums"
            >
              {summary ? `${summary.overall_win_rate_pct.toFixed(1)}%` : '—'}
            </div>
          </div>

          {/* Card 5: Upcoming PENDING NBA Games */}
          <div
            onClick={onOpenWeeklyTab}
            className="rounded-lg border border-indigo-200 bg-indigo-50/70 hover:bg-indigo-100/60 px-3 py-2 flex items-center justify-between cursor-pointer transition-colors"
          >
            <div>
              <div className="text-[11px] font-bold text-indigo-950">
                بازی‌های آینده PENDING
              </div>
              <div className="text-[10px] text-indigo-900 font-mono mt-0.5" dir="ltr">
                UP: {summary?.pending_up ?? 0} · DN: {summary?.pending_down ?? 0}
              </div>
              <div className="text-[10px] text-indigo-800 font-semibold mt-0.5">
                خالص آینده: <b className="font-mono">{actSig?.pending_games ?? 0}</b> | ۳/۳:{' '}
                <b className="font-mono">{tier3?.pending_games ?? 0}</b>
              </div>
            </div>
            <div
              data-testid="scorecard-kpi-pending"
              dir="ltr"
              className="font-mono text-xl sm:text-2xl font-extrabold text-indigo-900 tabular-nums"
            >
              {pendingGamesCount.toLocaleString()}
            </div>
          </div>
        </div>
      </CollapsibleBox>

      {/* Box 2: Collapsible Interactive Priority Formula / Virtual Ensemble Anatomy */}
      {activeChain && (
        <CollapsibleBox
          storageKey="top_priority_chain"
          title={
            isEnsembleActive
              ? `فرمول توافقی فعال (${timeframe}) و کالبدشکافی زنده اعضا (Read-Only Ensemble)`
              : `فرمول اولویت فعال (${timeframe})، اسلات‌های مستقل کشف ۱ و ۲ و پله‌های #1..#N`
          }
          icon={
            isEnsembleActive ? (
              <GitMerge className="h-3.5 w-3.5 text-indigo-700" />
            ) : (
              <Layers className="h-3.5 w-3.5 text-orange-700" />
            )
          }
          summaryPills={chainCollapsedPills}
          className="rounded-lg border border-slate-200 bg-slate-50/90 overflow-hidden"
          headerClassName="px-3 py-1.5 bg-slate-100/80 hover:bg-slate-200/50 transition-colors"
          bodyClassName="p-2.5 border-t border-slate-200 space-y-2.5"
        >
          {/* Preset, Discovery & Virtual Ensemble Selector + Controls */}
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-xs font-extrabold text-slate-800">
                فرمول اولویت فعال ({timeframe}):
              </span>
              <select
                id="active-priority-chain-select"
                data-testid="active-priority-chain-select"
                value={activeChain.id}
                onChange={(e) => onSaveChain({ chain_id: e.target.value })}
                className="h-7 rounded-md border border-slate-300 bg-white px-2 text-xs font-bold text-slate-900 focus:outline-none focus:ring-1 focus:ring-orange-600 max-w-lg"
              >
                <optgroup label="🔒 فرمول‌های پایه قفل‌شده">
                  {groupedChains.baseBuiltins.map((ch) => (
                    <option key={ch.id} value={ch.id}>
                      {formatChainOptionLabel(ch)}
                    </option>
                  ))}
                </optgroup>

                {groupedChains.discoveryAndCustom.length > 0 && (
                  <optgroup label="🧪 اسلات‌های کشف ۱ و ۲ و فرمول‌های سفارشی">
                    {groupedChains.discoveryAndCustom.map((ch) => (
                      <option key={ch.id} value={ch.id}>
                        {formatChainOptionLabel(ch)}
                      </option>
                    ))}
                  </optgroup>
                )}

                {groupedChains.ensembles.length > 0 && (
                  <optgroup label="🤝 فرمول‌های توافقی چندپایه (از جمله مرجع ۳تایی)">
                    {groupedChains.ensembles.map((ch) => (
                      <option key={ch.id} value={ch.id}>
                        {formatChainOptionLabel(ch)}
                      </option>
                    ))}
                  </optgroup>
                )}
              </select>

              {isEnsembleActive ? (
                <span
                  data-testid="locked-ensemble-badge"
                  className="inline-flex items-center gap-1 rounded border border-indigo-300 bg-indigo-50 px-2 py-0.5 text-[10px] font-extrabold text-indigo-950"
                >
                  <Lock className="h-3 w-3 text-indigo-700" />
                  <span>توافقی قفل‌شده (Read-Only)</span>
                </span>
              ) : activeChain.locked_builtin ? (
                <span
                  data-testid="locked-builtin-badge"
                  className="inline-flex items-center gap-1 rounded border border-slate-300 bg-white px-2 py-0.5 text-[10px] font-bold text-slate-700"
                >
                  <Lock className="h-3 w-3 text-amber-600" />
                  <span>پایه قفل‌شده</span>
                </span>
              ) : null}

              {!isEnsembleActive && isLockedDraftModified && (
                <span className="inline-flex items-center gap-1.5 rounded border border-amber-300 bg-amber-50 px-2 py-0.5 text-[10px] font-bold text-amber-950">
                  <span>ویرایش موقت فعال (برای ماندگاری در کشف ۱ یا ۲ ذخیره کنید)</span>
                  {onRevertLockedDraft && (
                    <button
                      type="button"
                      onClick={onRevertLockedDraft}
                      className="underline text-sky-800 hover:text-sky-950"
                    >
                      بازگشت به پایه
                    </button>
                  )}
                </span>
              )}

              {!isEnsembleActive && (
                <>
                  <div className="inline-flex items-center gap-1 rounded-md border border-slate-300 bg-white px-2 h-7 text-[11px]">
                    <span className="text-slate-600 font-medium">حداقل بازی همزاد:</span>
                    <select
                      id="priority-min-samples-select"
                      value={minSamples}
                      onChange={(e) => {
                        const n = Number(e.target.value);
                        onChangeMinSamples(n);
                        onUpdateWorkingChain({ min_samples: n });
                      }}
                      className="font-mono font-extrabold text-orange-800 bg-transparent focus:outline-none"
                    >
                      {[3, 4, 5, 7, 10].map((n) => (
                        <option key={n} value={n}>
                          {n} بازی
                        </option>
                      ))}
                    </select>
                  </div>

                  <div className="inline-flex items-center gap-1 rounded-md border border-slate-300 bg-white px-2 h-7 text-[11px]">
                    <span className="text-slate-600 font-medium">ترتیب اعمال:</span>
                    <select
                      id="priority-order-mode-select"
                      value={workingOrderMode}
                      onChange={(e) =>
                        onUpdateWorkingChain({
                          order_mode: e.target.value as 'priority' | 'largest_freq',
                        })
                      }
                      className="font-bold text-slate-800 bg-transparent focus:outline-none"
                    >
                      <option value="priority">به ترتیب اولویت ۱ ← ۲ ← ۳</option>
                      <option value="largest_freq">گام‌به‌گام بیشترین تکرار همزادها</option>
                    </select>
                  </div>
                </>
              )}
            </div>

            {/* Quick Save Into Base 1 (Locked Reference) / Discovery 1 / Discovery 2 / + New Formula / Clear or Delete Slot */}
            <div className="flex flex-wrap items-center gap-1.5">
              <button
                id="btn-panel-save-base1"
                data-testid="btn-panel-save-base1"
                type="button"
                disabled={isEnsembleActive || steps.length === 0}
                onClick={() => setConfirmBase1Open(true)}
                title={`قفل و ذخیره این زنجیره به عنوان عضو اول توافق مرجع ۳تایی (پایه ۱) در حالت ${timeframe}`}
                className="h-7 px-2.5 rounded-md border border-amber-400 bg-amber-50 hover:bg-amber-100 text-amber-950 text-[11px] font-extrabold flex items-center gap-1 disabled:opacity-40 disabled:cursor-not-allowed"
              >
                <Lock className="h-3 w-3 text-amber-700" />
                <span>🔒 ذخیره در پایه ۱</span>
              </button>

              <button
                id="btn-panel-save-disc1"
                data-testid="btn-panel-save-disc1"
                type="button"
                disabled={isEnsembleActive}
                onClick={() => handleSaveIntoDiscoverySlot(1)}
                className="h-7 px-2.5 rounded-md border border-indigo-300 bg-indigo-50 hover:bg-indigo-100 text-indigo-950 text-[11px] font-extrabold flex items-center gap-1 disabled:opacity-40 disabled:cursor-not-allowed"
              >
                <Zap className="h-3 w-3 text-indigo-700" />
                <span>ذخیره در کشف ۱</span>
              </button>

              <button
                id="btn-panel-save-disc2"
                data-testid="btn-panel-save-disc2"
                type="button"
                disabled={isEnsembleActive}
                onClick={() => handleSaveIntoDiscoverySlot(2)}
                className="h-7 px-2.5 rounded-md border border-violet-300 bg-violet-50 hover:bg-violet-100 text-violet-950 text-[11px] font-extrabold flex items-center gap-1 disabled:opacity-40 disabled:cursor-not-allowed"
              >
                <Zap className="h-3 w-3 text-violet-700" />
                <span>ذخیره در کشف ۲</span>
              </button>

              <button
                id="btn-panel-save-new"
                data-testid="btn-panel-save-new"
                type="button"
                disabled={isEnsembleActive}
                onClick={() => setShowSaveModal((v) => !v)}
                className="h-7 px-2.5 rounded-md border border-emerald-300 bg-emerald-50 hover:bg-emerald-100 text-emerald-900 text-[11px] font-bold flex items-center gap-1 disabled:opacity-40 disabled:cursor-not-allowed"
              >
                <Plus className="h-3 w-3" />
                <span>+ فرمول جدید</span>
              </button>

              {!activeChain.locked_builtin &&
                !isEnsembleActive &&
                (!activeChain.is_discovery_slot || !activeChain.is_empty) && (
                  <button
                    id="btn-panel-delete-or-clear"
                    data-testid="btn-panel-delete-or-clear"
                    type="button"
                    onClick={handleDeleteOrClearSlot}
                    className="h-7 px-2 rounded-md border border-rose-300 bg-white hover:bg-rose-50 text-rose-700 text-[11px] font-bold flex items-center gap-1"
                  >
                    <Trash2 className="h-3 w-3" />
                    <span>{activeChain.is_discovery_slot ? 'پاک‌سازی اسلات' : 'حذف'}</span>
                  </button>
                )}

              <button
                type="button"
                onClick={() => onSaveChain({ reset_defaults: true })}
                className="h-7 px-2 rounded-md border border-slate-300 bg-white hover:bg-slate-100 text-slate-600 text-[11px] flex items-center gap-1"
                title={`بازنشانی اسلات‌های حالت ${timeframe} و برگشت به توافق مرجع ۳تایی پیش‌فرض`}
              >
                <RotateCcw className="h-3 w-3" />
              </button>
            </div>
          </div>

          {!isEnsembleActive && confirmBase1Open && (
            <div
              data-testid="confirm-save-base1-dialog"
              className="rounded-lg border-2 border-amber-400 bg-amber-50/90 p-3 flex flex-wrap items-center justify-between gap-3 text-xs"
            >
              <div className="space-y-1">
                <div className="font-extrabold text-amber-950 flex items-center gap-1.5">
                  <Lock className="h-3.5 w-3.5 text-amber-700" />
                  <span>
                    تأیید تغییر «🔒 فرمول پایه ۱» مرجع برای حالت {timeframe}
                  </span>
                </div>
                <p className="text-[11px] text-amber-900 leading-relaxed">
                  آیا مطمئن هستید که می‌خواهید این زنجیره در{' '}
                  <span dir="ltr" className="font-mono font-bold">
                    /app/data/priority_chains.json
                  </span>{' '}
                  ذخیره شده و به عنوان عضو اول توافق مرجع ۳تایی (<b>پایه ۱ + کشف ۱ + کشف ۲</b>) قفل گردد؟
                </p>
              </div>
              <div className="flex items-center gap-2 shrink-0">
                <button
                  type="button"
                  data-testid="confirm-save-base1-cancel"
                  onClick={() => setConfirmBase1Open(false)}
                  className="h-7 px-3 rounded border border-slate-300 bg-white hover:bg-slate-50 text-xs font-bold text-slate-700"
                >
                  انصراف
                </button>
                <button
                  type="button"
                  data-testid="confirm-save-base1-accept"
                  onClick={handleConfirmSaveIntoBase1}
                  className="h-7 px-3 rounded bg-amber-600 hover:bg-amber-700 text-white text-xs font-extrabold flex items-center gap-1 shadow-2xs"
                >
                  <Lock className="h-3 w-3" />
                  <span>تأیید و قفل در پایه ۱</span>
                </button>
              </div>
            </div>
          )}

          {!isEnsembleActive && showSaveModal && (
            <div className="flex flex-wrap items-center gap-2 rounded-md bg-white border border-emerald-300 p-2">
              <input
                type="text"
                value={saveNewName}
                onChange={(e) => setSaveNewName(e.target.value)}
                placeholder="نام دلخواه فرمول جدید..."
                className="h-7 flex-1 min-w-[240px] rounded border border-slate-300 px-2.5 text-xs focus:outline-none focus:ring-1 focus:ring-emerald-600"
              />
              <button
                type="button"
                onClick={handleSaveAsNewFormula}
                className="h-7 px-3 rounded bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-bold"
              >
                ثبت فرمول جدید
              </button>
              <button
                type="button"
                onClick={() => setShowSaveModal(false)}
                className="h-7 px-2 rounded text-xs text-slate-500 hover:text-slate-800"
              >
                انصراف
              </button>
            </div>
          )}

          {/* Mode A: Live Ensemble Member Anatomy Card */}
          {isEnsembleActive ? (
            <div
              data-testid="ensemble-anatomy-card"
              className="rounded-xl border border-indigo-200 bg-white p-3 space-y-2.5 shadow-2xs"
            >
              <div className="flex flex-wrap items-center justify-between gap-2 pb-2 border-b border-slate-100 text-xs">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-extrabold text-slate-900 flex items-center gap-1.5">
                    <GitMerge className="h-4 w-4 text-indigo-700" />
                    <span>کالبدشکافی زنده اعضای فرمول توافقی</span>
                    {liveAuto?.target_row?.matchup && (
                      <span dir="ltr" className="font-mono text-orange-700">
                        ({liveAuto.target_date} · {liveAuto.target_row.matchup})
                      </span>
                    )}
                  </span>

                  {ensembleMeta && (
                    <>
                      <span
                        data-testid="ensemble-vote-badge"
                        className={`rounded-full border px-2.5 py-0.5 font-extrabold text-[11px] ${
                          ensembleMeta.predicted_dir === 'UP'
                            ? 'bg-emerald-100 border-emerald-400 text-emerald-950'
                            : 'bg-rose-100 border-rose-400 text-rose-950'
                        }`}
                      >
                        {ensembleMeta.vote_badge}
                      </span>

                      <span
                        data-testid="ensemble-pool-mode-badge"
                        className={`rounded border px-2 py-0.5 font-mono text-[11px] font-extrabold ${
                          ensembleMeta.pool_mode === 'aligned'
                            ? 'bg-teal-50 border-teal-300 text-teal-900'
                            : 'bg-sky-50 border-sky-300 text-sky-900'
                        }`}
                      >
                        {ensembleMeta.pool_mode === 'aligned'
                          ? 'ALIGNED · استخر هم‌جهت اکثریت'
                          : 'UNION · استخر یکتای کل اعضا'}
                      </span>
                    </>
                  )}
                </div>

                {ensembleMeta && (
                  <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
                    <span
                      data-testid="ensemble-unique-twins-pill"
                      className="rounded bg-slate-900 text-amber-300 px-2.5 py-0.5 font-mono font-extrabold ltr-num"
                    >
                      بازی همزاد یکتا: {ensembleMeta.unique_twins_count} ({liveAuto?.up_count ?? 0}U /{' '}
                      {liveAuto?.down_count ?? 0}D)
                    </span>
                    <span
                      data-testid="ensemble-dedup-pill"
                      className="rounded bg-amber-50 border border-amber-300 text-amber-950 px-2 py-0.5 font-bold"
                    >
                      اشتراک حذف‌شده (Game_ID):{' '}
                      <b className="font-mono">{ensembleMeta.deduplicated_overlap_removed}</b> از{' '}
                      <b className="font-mono">{ensembleMeta.raw_twins_sum}</b>
                    </span>
                    {ensembleMeta.empty_discovery_slots.length > 0 && (
                      <span className="rounded bg-slate-100 border border-slate-300 text-slate-600 px-2 py-0.5 font-semibold">
                        اسلات خالی فعلی: {ensembleMeta.empty_discovery_slots.join(' ، ')}
                      </span>
                    )}
                  </div>
                )}
              </div>

              {ensembleMeta ? (
                <div className="grid grid-cols-1 md:grid-cols-3 lg:grid-cols-5 gap-2">
                  {ensembleMeta.members.map((m) => {
                    const isIncluded = m.pool_status === 'INCLUDED';
                    return (
                      <div
                        key={m.chain_id}
                        data-testid={`ensemble-member-card-${m.chain_id}`}
                        className={`rounded-lg border p-2.5 flex flex-col justify-between gap-2 text-[11px] transition ${
                          m.is_aligned
                            ? 'border-emerald-300 bg-emerald-50/40'
                            : isIncluded
                            ? 'border-amber-300 bg-amber-50/40'
                            : 'border-slate-200 bg-slate-100/75 opacity-85'
                        }`}
                      >
                        <div className="space-y-1.5">
                          <div className="flex items-center justify-between gap-1">
                            <span className="font-extrabold text-slate-900">{m.short_label}</span>
                            {m.is_aligned ? (
                              <span className="inline-flex items-center gap-0.5 rounded bg-emerald-600 text-white px-1.5 py-0.2 text-[10px] font-extrabold">
                                <CheckCircle2 className="h-3 w-3" />
                                <span>✓ هم‌سو</span>
                              </span>
                            ) : (
                              <span
                                className={`inline-flex items-center gap-0.5 rounded px-1.5 py-0.2 text-[10px] font-extrabold ${
                                  isIncluded
                                    ? 'bg-amber-200 text-amber-950'
                                    : 'bg-rose-100 text-rose-800 border border-rose-300'
                                }`}
                              >
                                <XCircle className="h-3 w-3" />
                                <span>{isIncluded ? '✕ اقلیت (Union)' : '✕ اقلیت (حذف)'}</span>
                              </span>
                            )}
                          </div>

                          <div
                            className="text-[10px] text-slate-600 font-medium line-clamp-1"
                            title={m.name}
                          >
                            {m.name}
                          </div>

                          <div className="flex items-center justify-between gap-1 pt-0.5">
                            <ResultBadge dir={m.predicted_dir} />
                            <span dir="ltr" className="font-mono font-extrabold text-slate-900">
                              {m.confidence_pct.toFixed(1)}%
                            </span>
                            <span dir="ltr" className="font-mono text-[10px] text-slate-600">
                              N={m.final_count} ({m.up_count}U/{m.down_count}D)
                            </span>
                          </div>
                        </div>

                        <div className="flex items-center justify-between gap-1 pt-1.5 border-t border-slate-200/70">
                          <span dir="ltr" className="font-mono text-[10px] text-slate-500">
                            min={m.min_samples} · {m.order_mode === 'largest_freq' ? 'freq' : 'prio'}
                          </span>
                          <button
                            type="button"
                            data-testid={`jump-to-member-${m.chain_id}`}
                            onClick={() => onSaveChain({ chain_id: m.chain_id })}
                            className="px-2 py-0.5 rounded border border-sky-300 bg-white hover:bg-sky-50 text-sky-900 text-[10px] font-extrabold inline-flex items-center gap-0.5"
                          >
                            <span>پرش به عضو</span>
                            <ArrowUpLeft className="h-3 w-3" />
                          </button>
                        </div>
                      </div>
                    );
                  })}
                </div>
              ) : (
                <div className="py-3 text-center text-xs text-slate-500">
                  در حال بارگذاری کالبدشکافی زنده اعضای فرمول توافقی...
                </div>
              )}
            </div>
          ) : (
            /* Mode B: Ordered Priority Step Boxes (#1 -> #2 -> #3 ...) */
            <div className="flex flex-wrap items-center gap-1.5">
              {steps.map((st, idx) => {
                const meta = colMap[st.col_key];
                const emp = columnDefaults[st.col_key];
                const isNum = emp ? emp.has_numeric_bounds : Boolean(meta?.has_numeric);
                const inList = predictiveCols.some((c) => c.col_key === st.col_key);
                const selectCols = inList || !meta ? predictiveCols : [meta, ...predictiveCols];

                return (
                  <div
                    key={`step-box-${idx}`}
                    data-testid={`priority-step-box-${idx}`}
                    className={`inline-flex items-center gap-1.5 rounded-lg border px-2 py-1 text-[11px] transition-all ${
                      st.enabled
                        ? 'bg-white border-orange-300 text-slate-900 shadow-2xs'
                        : 'bg-slate-100 border-slate-200 text-slate-400 opacity-75'
                    }`}
                  >
                    <input
                      type="checkbox"
                      checked={st.enabled}
                      onChange={() => handleToggleStep(idx)}
                      className="h-3.5 w-3.5 accent-orange-600 cursor-pointer"
                    />

                    <span className="px-1.5 py-0.2 rounded bg-slate-900 text-amber-300 font-mono text-[10px] font-extrabold">
                      #{idx + 1}
                    </span>

                    <select
                      dir="ltr"
                      data-testid={`priority-step-col-select-${idx}`}
                      value={st.col_key}
                      onChange={(e) => handleChangeStepColumn(idx, e.target.value)}
                      className="h-5 rounded border border-slate-200 bg-slate-50/80 hover:bg-orange-50/70 px-1 font-mono text-[11px] font-bold text-slate-900 focus:outline-none focus:ring-1 focus:ring-orange-600 max-w-[175px] cursor-pointer"
                    >
                      {selectCols.map((c) => (
                        <option key={c.col_key} value={c.col_key}>
                          {c.excel_letter}:{c.name.replace('ELE-', '')} — {c.persian_label}
                        </option>
                      ))}
                    </select>

                    {isNum ? (
                      <input
                        dir="ltr"
                        data-testid={`priority-step-tol-input-${idx}`}
                        type="number"
                        step="any"
                        min={0}
                        value={st.tolerance}
                        onChange={(e) =>
                          handleChangeStepTol(idx, Math.max(0, Number(e.target.value) || 0))
                        }
                        className="h-5 w-14 rounded border border-slate-300 bg-slate-50 px-1 font-mono text-[10px] font-bold text-orange-800"
                      />
                    ) : (
                      <span
                        data-testid={`priority-step-exact-badge-${idx}`}
                        className="rounded bg-slate-100 px-1 text-[10px] text-slate-600 font-bold"
                      >
                        دقیق
                      </span>
                    )}

                    <div className="inline-flex items-center border-r border-slate-200 pr-1 gap-0.5">
                      <button
                        type="button"
                        disabled={idx === 0}
                        onClick={() => handleMoveStep(idx, -1)}
                        className="p-0.5 hover:bg-slate-100 rounded disabled:opacity-25"
                      >
                        <ArrowRight className="h-3 w-3" />
                      </button>
                      <button
                        type="button"
                        disabled={idx === steps.length - 1}
                        onClick={() => handleMoveStep(idx, 1)}
                        className="p-0.5 hover:bg-slate-100 rounded disabled:opacity-25"
                      >
                        <ArrowLeft className="h-3 w-3" />
                      </button>
                      <button
                        type="button"
                        onClick={() => handleRemoveStep(idx)}
                        className="p-0.5 hover:bg-rose-50 text-slate-400 hover:text-rose-600 rounded"
                      >
                        <X className="h-3 w-3" />
                      </button>
                    </div>
                  </div>
                );
              })}

              <div className="inline-flex items-center gap-1 rounded-lg border border-dashed border-slate-300 bg-white px-2 py-1">
                <select
                  id="priority-add-column-select"
                  value={addColKey}
                  onChange={(e) => handleSelectAddCol(e.target.value)}
                  className="h-5 text-[11px] bg-transparent text-slate-700 focus:outline-none max-w-[180px]"
                >
                  <option value="">+ افزودن ستون از ۹۴ ستون...</option>
                  {predictiveCols.map((c) => (
                    <option key={c.col_key} value={c.col_key}>
                      {c.excel_letter}:{c.name} ({c.persian_label})
                    </option>
                  ))}
                </select>
                {addColKey &&
                  (columnDefaults[addColKey]
                    ? columnDefaults[addColKey].has_numeric_bounds
                    : colMap[addColKey]?.has_numeric) && (
                    <input
                      dir="ltr"
                      type="number"
                      step="any"
                      min={0}
                      value={addTol}
                      onChange={(e) => setAddTol(e.target.value)}
                      placeholder="±Tol"
                      className="h-5 w-14 rounded border border-slate-300 px-1 font-mono text-[10px]"
                    />
                  )}
                <button
                  type="button"
                  disabled={!addColKey}
                  onClick={handleAddStep}
                  className="h-5 px-2 rounded bg-orange-600 hover:bg-orange-700 text-white text-[10px] font-bold flex items-center gap-0.5 disabled:opacity-35"
                >
                  <Plus className="h-3 w-3" />
                  <span>افزودن</span>
                </button>
              </div>
            </div>
          )}
        </CollapsibleBox>
      )}
    </section>
  );
};
