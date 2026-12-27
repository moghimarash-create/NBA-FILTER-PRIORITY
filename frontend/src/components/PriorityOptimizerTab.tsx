import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  CheckCircle2,
  GitMerge,
  Layers,
  Lock,
  Plus,
  RefreshCw,
  RotateCcw,
  SlidersHorizontal,
  Sparkles,
  Zap,
} from 'lucide-react';
import { api } from '../api';
import {
  ChainStep,
  ColumnSchemaItem,
  EnsembleLeaderboardItem,
  EnsembleLeaderboardResponse,
  GematriaMode,
  OptimizedChainCandidate,
  PriorityChain,
} from '../types';
import { CollapsibleBox } from './CollapsibleBox';
import { ResultBadge } from './TableBadges';

interface Props {
  profileId: string;
  timeframe?: GematriaMode;
  targetDate?: string;
  targetGameId?: string;
  allColumns: ColumnSchemaItem[];
  activeChain: PriorityChain | null;
  chains: PriorityChain[];
  onSaveChain: (payload: {
    chain_id?: string;
    name?: string;
    method_badge?: string;
    order_mode?: 'priority' | 'largest_freq';
    min_samples?: number;
    steps?: ChainStep[];
    reset_defaults?: boolean;
  }) => Promise<void>;
  onNotify: (msg: string, isError?: boolean) => void;
}

type EnsembleSortKey = 'composite' | 'w1' | 'w2' | 'w3' | 'w4' | 'unanimous' | 'confidence';

const FAMILY_BADGE_STYLES: Record<string, string> = {
  astro_power: 'bg-purple-100 text-purple-900 border-purple-300',
  bcd_channel: 'bg-sky-100 text-sky-900 border-sky-300',
  elements_prim_p: 'bg-amber-100 text-amber-950 border-amber-300',
  planets_fast_outer: 'bg-indigo-100 text-indigo-900 border-indigo-300',
  interaction: 'bg-teal-100 text-teal-900 border-teal-300',
  dom_elements: 'bg-emerald-100 text-emerald-900 border-emerald-300',
  geomancy: 'bg-fuchsia-100 text-fuchsia-900 border-fuchsia-300',
  polarity_5x5: 'bg-rose-100 text-rose-900 border-rose-300',
  calendar_ruler: 'bg-slate-200 text-slate-800 border-slate-300',
};

function stepsSignature(steps: ChainStep[] | undefined): string {
  if (!steps || steps.length === 0) return '';
  return steps
    .filter((s) => s.enabled !== false)
    .map((s) => `${s.col_key}:${s.mode}:${Number(s.tolerance || 0).toFixed(4)}`)
    .join('|');
}

export const PriorityOptimizerTab: React.FC<Props> = ({
  profileId,
  timeframe = 'FULL_NAME',
  targetDate,
  targetGameId,
  activeChain,
  chains,
  onSaveChain,
  onNotify,
}) => {
  const isTricode = timeframe === 'TRICODE';
  const [minSamples, setMinSamples] = useState<number>(activeChain?.min_samples ?? 5);
  const [maxSteps, setMaxSteps] = useState<number>(6);
  const [requireDayFirst, setRequireDayFirst] = useState<boolean>(false);
  const [enforceMatchupEarly, setEnforceMatchupEarly] = useState<boolean>(true);
  const [targetWindow, setTargetWindow] = useState<string>('train_2022_26');
  const [diversifyFamilies, setDiversifyFamilies] = useState<boolean>(true);
  const [isRunning, setIsRunning] = useState<boolean>(false);
  const [results, setResults] = useState<OptimizedChainCandidate[]>([]);
  const [pendingBase1Cand, setPendingBase1Cand] = useState<OptimizedChainCandidate | null>(null);
  const [metaInfo, setMetaInfo] = useState<{
    ms: number;
    candidates: number;
    windowLabels: string[];
    isOos?: boolean;
    trainGames?: number;
    oosGames?: number;
  } | null>(null);

  const [ensembleBoard, setEnsembleBoard] = useState<EnsembleLeaderboardResponse | null>(null);
  const [loadingEnsembles, setLoadingEnsembles] = useState<boolean>(false);
  const [ensembleSortBy, setEnsembleSortBy] = useState<EnsembleSortKey>('composite');

  useEffect(() => {
    setResults([]);
    setMetaInfo(null);
    setPendingBase1Cand(null);
    setMinSamples(activeChain?.min_samples ?? 5);
    setTargetWindow('train_2022_26');
  }, [timeframe, activeChain?.min_samples]);

  const base1Id = isTricode ? 'nba-tricode-base-1' : 'nba-fullname-base-1';
  const disc1Id = isTricode ? 'tricode_discovery_1' : 'fullname_discovery_1';
  const disc2Id = isTricode ? 'tricode_discovery_2' : 'fullname_discovery_2';

  const base1Sig = useMemo(() => {
    const ch = chains.find((c) => c.id === base1Id);
    if (!ch || ch.is_empty) return '';
    return stepsSignature(ch.steps);
  }, [chains, base1Id]);

  const disc1Sig = useMemo(() => {
    const ch = chains.find((c) => c.id === disc1Id);
    if (!ch || ch.is_empty) return '';
    return stepsSignature(ch.steps);
  }, [chains, disc1Id]);

  const disc2Sig = useMemo(() => {
    const ch = chains.find((c) => c.id === disc2Id);
    if (!ch || ch.is_empty) return '';
    return stepsSignature(ch.steps);
  }, [chains, disc2Id]);

  const refreshEnsembleLeaderboard = useCallback(async () => {
    if (!profileId) return;
    setLoadingEnsembles(true);
    try {
      const res = await api.getEnsembleLeaderboard({
        profile_id: profileId,
        timeframe,
        target_date: targetDate,
        target_game_id: targetGameId,
        include_self: false,
      });
      setEnsembleBoard(res);
    } catch (err: unknown) {
      onNotify(
        err instanceof Error ? err.message : 'خطا در بارگذاری جدول مقایسه ۶ فرمول توافقی',
        true
      );
    } finally {
      setLoadingEnsembles(false);
    }
  }, [profileId, timeframe, targetDate, targetGameId, onNotify]);

  useEffect(() => {
    refreshEnsembleLeaderboard();
  }, [refreshEnsembleLeaderboard, base1Sig, disc1Sig, disc2Sig]);

  const sortedEnsembles = useMemo<EnsembleLeaderboardItem[]>(() => {
    const arr = [...(ensembleBoard?.ensembles || [])];
    arr.sort((a, b) => {
      let diff = 0;
      if (ensembleSortBy === 'w1') diff = b.w1_win_rate - a.w1_win_rate;
      else if (ensembleSortBy === 'w2') diff = b.w2_win_rate - a.w2_win_rate;
      else if (ensembleSortBy === 'w3') diff = b.w3_win_rate - a.w3_win_rate;
      else if (ensembleSortBy === 'w4') diff = b.w4_win_rate - a.w4_win_rate;
      else if (ensembleSortBy === 'unanimous')
        diff = (b.unanimous_win_rate_pct ?? 0) - (a.unanimous_win_rate_pct ?? 0);
      else if (ensembleSortBy === 'confidence')
        diff = b.avg_confidence_pct - a.avg_confidence_pct;
      else diff = b.composite_score - a.composite_score;
      if (Math.abs(diff) > 1e-6) return diff;
      return b.composite_score - a.composite_score;
    });
    return arr;
  }, [ensembleBoard?.ensembles, ensembleSortBy]);

  const handleActivateEnsemble = async (item: EnsembleLeaderboardItem) => {
    await onSaveChain({ chain_id: item.chain_id });
    onNotify(`فرمول توافقی «${item.name}» برای حالت ${timeframe} فعال شد.`);
  };

  const visibleResults = useMemo(() => {
    if (!diversifyFamilies) return results;
    const colCounts: Record<string, number> = {};
    const out: OptimizedChainCandidate[] = [];
    for (const c of results) {
      const leadKey = c.lead_col_key || c.steps[0]?.col_key || String(c.rank);
      const cur = colCounts[leadKey] || 0;
      if (cur < 2) {
        colCounts[leadKey] = cur + 1;
        out.push(c);
      }
    }
    return out;
  }, [results, diversifyFamilies]);

  const handleRunOptimizer = async () => {
    setIsRunning(true);
    try {
      const res = await api.runPriorityOptimizer({
        profile_id: profileId,
        timeframe,
        min_samples: minSamples,
        max_steps: maxSteps,
        require_day_first: requireDayFirst,
        enforce_matchup_early: enforceMatchupEarly,
        target_window: targetWindow,
      });
      setResults(res.chains);
      setMetaInfo({
        ms: res.query_ms,
        candidates: res.evaluated_candidates,
        windowLabels: res.window_labels || [],
        isOos: res.is_oos_discovery,
        trainGames: res.train_games_count,
        oosGames: res.oos_test_games_count,
      });
      onNotify(
        `بهینه‌سازی بدون بیش‌برازش ۹۴ ستون (${timeframe}) روی ${res.evaluated_candidates} کاندید در ${res.query_ms} میلی‌ثانیه کامل شد.`
      );
    } catch (err: unknown) {
      onNotify(err instanceof Error ? err.message : 'خطا در اجرای بهینه‌ساز', true);
    } finally {
      setIsRunning(false);
    }
  };

  const handleConfirmSaveToBase1 = async () => {
    if (!pendingBase1Cand) return;
    const cand = pendingBase1Cand;
    await onSaveChain({
      chain_id: base1Id,
      method_badge: isTricode ? 'NBA-TRICODE-BASE1' : 'NBA-FULLNAME-BASE1',
      order_mode: 'priority',
      min_samples: minSamples,
      steps: cand.steps,
    });
    setPendingBase1Cand(null);
    onNotify(
      `فرمول #${cand.rank} در «🔒 فرمول پایه ۱» (${timeframe}) ذخیره و به عنوان عضو اول توافق مرجع ۳تایی قفل شد.`
    );
  };

  const handleSaveToDiscoverySlot = async (cand: OptimizedChainCandidate, slotNum: 1 | 2) => {
    const slotId = isTricode ? `tricode_discovery_${slotNum}` : `fullname_discovery_${slotNum}`;
    await onSaveChain({
      chain_id: slotId,
      method_badge: isTricode ? `NBA-TRICODE-DISC-${slotNum}` : `NBA-FULLNAME-DISC-${slotNum}`,
      order_mode: 'priority',
      min_samples: minSamples,
      steps: cand.steps,
    });
    onNotify(`فرمول #${cand.rank} در اسلات «🧪 فرمول کشف ${slotNum}» (${timeframe}) ذخیره شد.`);
  };

  const handleAddAsNewCustomFormula = async (cand: OptimizedChainCandidate) => {
    await onSaveChain({
      order_mode: 'priority',
      min_samples: minSamples,
      steps: cand.steps,
    });
    onNotify(`فرمول #${cand.rank} به لیست فرمول‌های حالت ${timeframe} اضافه و فعال شد.`);
  };

  const boardLabels = ensembleBoard?.window_labels || [];
  const hdrW1 = boardLabels[0] || '۳۰ روز اخیر';
  const hdrW2 = boardLabels[1] || '۹۰ روز اخیر';
  const hdrW3 = boardLabels[2] || 'فصل جاری ۲۰۲۶-۲۷';
  const hdrW4 = boardLabels[3] || 'کل ۵ فصل';

  const optLabels = metaInfo?.windowLabels || [];
  const optHdrW1 = optLabels[0] || (targetWindow === 'train_2022_26' ? '۳۰ روز اخیر (OOS)' : hdrW1);
  const optHdrW2 = optLabels[1] || (targetWindow === 'train_2022_26' ? 'آموزش ۴ فصل ۲۲-۲۶ (Train)' : hdrW2);
  const optHdrW3 = optLabels[2] || (targetWindow === 'train_2022_26' ? 'تست کور ۲۰۲۶-۲۷ (OOS)' : hdrW3);
  const optHdrW4 = optLabels[3] || hdrW4;

  const ensembleSummaryPills = useMemo(() => {
    if (!sortedEnsembles.length) {
      return <span className="text-slate-500">در حال محاسبه کارنامه ۶ فرمول توافقی...</span>;
    }
    const top1 = sortedEnsembles[0];
    return (
      <>
        <span className="rounded bg-indigo-100 border border-indigo-300 text-indigo-950 px-2 py-0.5 font-mono font-extrabold ltr-num">
          #1 {top1.method_badge}: Score {top1.composite_score.toFixed(1)}
        </span>
        <span className="rounded bg-emerald-50 border border-emerald-300 text-emerald-900 px-2 py-0.5 font-mono font-bold ltr-num">
          6 فرمول · 0 حذف · {ensembleBoard?.query_ms ?? 0} ms
        </span>
      </>
    );
  }, [sortedEnsembles, ensembleBoard?.query_ms]);

  const paramsSummaryPills = (
    <>
      <span className="rounded bg-slate-900 text-amber-300 px-2 py-0.5 font-mono font-bold">
        {timeframe} · MIN-{minSamples} · DEPTH-{maxSteps}
      </span>
      {enforceMatchupEarly && (
        <span className="rounded bg-sky-100 border border-sky-300 text-sky-950 px-2 py-0.5 font-bold">
          قید AR..AZ + قطبیت استادیوم در ۳ پله اول
        </span>
      )}
      <span className="rounded bg-emerald-50 border border-emerald-200 text-emerald-900 px-2 py-0.5 font-bold">
        Game_Date_ET &lt; Target
      </span>
    </>
  );

  const resultsSummaryPills =
    visibleResults.length > 0 ? (
      <>
        <span className="rounded bg-emerald-100 border border-emerald-300 text-emerald-950 px-2 py-0.5 font-mono font-extrabold ltr-num">
          Top #1: {visibleResults[0].w2_win_rate ?? visibleResults[0].win_rate_3m}% (
          {visibleResults[0].w2_wins ?? visibleResults[0].wins_3m}/
          {visibleResults[0].w2_days ?? visibleResults[0].days_3m})
        </span>
        <span className="rounded bg-sky-50 border border-sky-200 text-sky-900 px-2 py-0.5 font-mono font-bold ltr-num">
          {visibleResults.length} فرمول · {metaInfo?.ms ?? 0} ms
        </span>
      </>
    ) : (
      <span className="text-slate-500">آماده اجرای جستجوی ۹۴ ستونی</span>
    );

  return (
    <div className="flex flex-col gap-3">
      {/* Box 0: Live 4-Horizon Comparison of All 6 Virtual Ensemble Formulas */}
      <CollapsibleBox
        storageKey="tab4_ensemble_leaderboard"
        defaultExpanded={true}
        title={`🤝 مقایسه زنده ۶ فرمول توافقی چندپایه برای حالت ${timeframe} (Union vs Aligned)`}
        icon={<GitMerge className="h-4 w-4 text-indigo-700" />}
        summaryPills={ensembleSummaryPills}
        headerRight={
          <button
            type="button"
            onClick={refreshEnsembleLeaderboard}
            disabled={loadingEnsembles}
            className="h-7 px-2.5 rounded-md border border-indigo-200 bg-indigo-50 hover:bg-indigo-100 text-[11px] font-bold text-indigo-950 flex items-center gap-1 disabled:opacity-50"
          >
            <RefreshCw className={`h-3 w-3 ${loadingEnsembles ? 'animate-spin' : ''}`} />
            <span>بروزرسانی زنده</span>
          </button>
        }
        bodyClassName="p-3.5 border-t border-slate-200/80 space-y-2.5"
      >
        <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
          <div className="text-slate-600">
            ارزیابی ۱۰۰٪ Walk-Forward بدون نشت بازی‌های هم‌شب (<b className="font-mono">Game_Date_ET &lt; Target</b>) با پوشش ۱۰۰٪ بازی‌های فصل. ذخیره فرمول‌های کشف‌شده در{' '}
            <b className="text-indigo-800">کشف ۱</b> و <b className="text-violet-800">کشف ۲</b> مستقیماً توافق مرجع ۳تایی را تغذیه می‌کند.
          </div>

          <div className="inline-flex items-center gap-1.5 rounded-md border border-slate-300 bg-slate-50 px-2.5 h-7 text-[11px]">
            <span className="text-slate-600 font-semibold">مرتب‌سازی:</span>
            <select
              id="ensemble-leaderboard-sort"
              data-testid="ensemble-leaderboard-sort"
              value={ensembleSortBy}
              onChange={(e) => setEnsembleSortBy(e.target.value as EnsembleSortKey)}
              className="bg-transparent font-bold text-slate-900 focus:outline-none cursor-pointer"
            >
              <option value="composite">امتیاز ترکیبی ضد-Overfit (Composite ★)</option>
              <option value="w1">{hdrW1}</option>
              <option value="w2">{hdrW2}</option>
              <option value="w3">{hdrW3}</option>
              <option value="w4">{hdrW4}</option>
              <option value="unanimous">نرخ برد توافق کامل (3/3 ★)</option>
              <option value="confidence">خلوص همزادها (Confidence %)</option>
            </select>
          </div>
        </div>

        <div
          className="rounded-lg border border-slate-200 overflow-x-auto"
          data-testid="ensemble-leaderboard-table"
        >
          <table className="w-full text-xs text-right" dir="rtl">
            <thead className="bg-slate-100 border-b border-slate-200 text-slate-700 font-extrabold text-[11px]">
              <tr>
                <th className="px-2.5 py-2 w-10">#</th>
                <th className="px-2.5 py-2">نام فرمول توافقی و مد استخر (Union / Aligned)</th>
                <th className="px-2 py-2 text-center whitespace-nowrap">{hdrW1}</th>
                <th className="px-2 py-2 text-center whitespace-nowrap">{hdrW2}</th>
                <th className="px-2 py-2 text-center whitespace-nowrap">{hdrW3}</th>
                <th className="px-2 py-2 text-center whitespace-nowrap">{hdrW4}</th>
                <th className="px-2 py-2 text-center whitespace-nowrap">خلوص همزادها</th>
                <th className="px-2.5 py-2 text-center whitespace-nowrap">سیگنال مسابقه هدف</th>
                <th className="px-2.5 py-2 text-center whitespace-nowrap">عملیات</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {sortedEnsembles.map((item, idx) => {
                const displayRank = idx + 1;
                const isSelected = activeChain?.id === item.chain_id;
                const tp = item.target_preview;
                return (
                  <tr
                    key={item.chain_id}
                    data-testid={`ensemble-lb-row-${item.chain_id}`}
                    className={
                      isSelected
                        ? 'bg-indigo-50/75 hover:bg-indigo-50'
                        : 'bg-white hover:bg-orange-50/35'
                    }
                  >
                    <td className="px-2.5 py-2.5 font-mono font-extrabold text-slate-600">
                      #{displayRank}
                    </td>

                    <td className="px-2.5 py-2.5 space-y-1">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <span
                          className={`rounded border px-1.5 py-0.2 font-mono text-[10px] font-extrabold ${
                            item.pool_mode === 'aligned'
                              ? 'bg-teal-100 border-teal-300 text-teal-950'
                              : 'bg-sky-100 border-sky-300 text-sky-950'
                          }`}
                        >
                          {item.pool_mode === 'aligned' ? 'ALIGNED' : 'UNION'}
                        </span>
                        <span className="rounded bg-slate-900 text-amber-300 px-1.5 py-0.2 font-mono text-[10px] font-bold ltr-num">
                          Score {item.composite_score.toFixed(1)}
                        </span>
                        <span className="text-[10px] text-slate-500 font-semibold">
                          اعضا: {item.member_labels.join(' + ')}
                        </span>
                        {item.empty_discovery_slots.length > 0 && (
                          <span className="rounded bg-amber-50 border border-amber-200 text-amber-900 px-1.5 py-0.2 text-[10px] font-semibold">
                            خالی: {item.empty_discovery_slots.join('، ')}
                          </span>
                        )}
                        {isSelected && (
                          <span className="inline-flex items-center gap-0.5 rounded bg-indigo-700 text-white px-1.5 py-0.2 text-[10px] font-extrabold">
                            <CheckCircle2 className="h-3 w-3" />
                            <span>✓ فرمول فعال</span>
                          </span>
                        )}
                      </div>
                      <div className="font-bold text-slate-900 text-xs">{item.name}</div>
                    </td>

                    <td className="px-2 py-2.5 text-center font-mono font-extrabold text-emerald-700 whitespace-nowrap ltr-num">
                      {item.w1_win_rate.toFixed(1)}% ({item.w1_wins}/{item.w1_days})
                    </td>

                    <td className="px-2 py-2.5 text-center font-mono font-extrabold text-teal-800 whitespace-nowrap ltr-num">
                      {item.w2_win_rate.toFixed(1)}% ({item.w2_wins}/{item.w2_days})
                    </td>

                    <td className="px-2 py-2.5 text-center font-mono font-bold text-sky-800 whitespace-nowrap ltr-num">
                      {item.w3_win_rate.toFixed(1)}% ({item.w3_wins}/{item.w3_days})
                    </td>

                    <td className="px-2 py-2.5 text-center font-mono font-bold text-indigo-900 whitespace-nowrap ltr-num">
                      {item.w4_win_rate.toFixed(1)}% ({item.w4_wins}/{item.w4_days})
                    </td>

                    <td className="px-2 py-2.5 text-center font-mono whitespace-nowrap ltr-num">
                      <div className="font-extrabold text-slate-900">
                        Conf: {item.avg_confidence_pct.toFixed(1)}%
                      </div>
                      <div className="text-[10px] text-slate-500">
                        N≈{item.avg_unique_twins.toFixed(0)} بازی همزاد
                      </div>
                    </td>

                    <td className="px-2.5 py-2.5 text-center whitespace-nowrap">
                      <div className="inline-flex flex-col items-center gap-0.5">
                        <div className="inline-flex items-center gap-1">
                          <ResultBadge dir={tp.predicted_dir} />
                          <span className="rounded bg-slate-100 border border-slate-300 px-1.5 py-0.2 font-mono text-[10px] font-bold text-slate-800">
                            {tp.vote_badge}
                          </span>
                          <span dir="ltr" className="font-mono text-[10px] font-bold text-slate-600">
                            N={tp.unique_twins}
                          </span>
                        </div>
                        {tp.matchup && (
                          <span dir="ltr" className="font-mono text-[10px] text-slate-500">
                            {tp.matchup}
                          </span>
                        )}
                      </div>
                    </td>

                    <td className="px-2.5 py-2.5 text-center whitespace-nowrap">
                      <button
                        type="button"
                        data-testid={`activate-ensemble-btn-${item.chain_id}`}
                        onClick={() => handleActivateEnsemble(item)}
                        className={`px-2.5 py-1 rounded text-[10px] font-extrabold inline-flex items-center gap-1 transition shadow-2xs ${
                          isSelected
                            ? 'bg-emerald-600 text-white'
                            : 'bg-indigo-700 hover:bg-indigo-800 text-white'
                        }`}
                      >
                        <Zap className="h-3 w-3" />
                        <span>{isSelected ? '✓ فرمول فعال' : '⚡ انتخاب به عنوان فرمول فعال'}</span>
                      </button>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </CollapsibleBox>

      {/* Box 1: Optimizer Parameters & Settings */}
      <CollapsibleBox
        storageKey="tab4_optimizer_params"
        title={`۱. پارامترهای موتور کشف بدون بیش‌برازش ۹۴ ستونی برای حالت ${timeframe} (قید AR..AZ + قطبیت استادیوم)`}
        icon={<SlidersHorizontal className="h-4 w-4 text-orange-600" />}
        summaryPills={paramsSummaryPills}
        headerRight={
          <button
            type="button"
            onClick={() => onSaveChain({ reset_defaults: true })}
            className="h-7 px-2.5 rounded-md border border-slate-300 bg-white hover:bg-slate-50 text-[11px] font-semibold text-slate-700 flex items-center gap-1"
          >
            <RotateCcw className="h-3 w-3" />
            <span>بازنشانی اسلات‌های {timeframe}</span>
          </button>
        }
        bodyClassName="p-4 border-t border-slate-200/80 space-y-3"
      >
        <p className="text-xs text-slate-600 leading-relaxed">
          این موتور با قید اجباری حضور هم‌زمان <b>ستون‌های تقابل میزبان/میهمان (AR..AZ)</b> و <b>افق/قطبیت محلی استادیوم (Ruler_Sync / Polarity_Lock)</b> در ۳ پله اول، جستجو و رتبه‌بندی را صرفاً روی ۴ فصل آموزش (<b className="font-mono">2022-23 .. 2025-26</b>) انجام داده و فصل جاری <b className="font-mono">2026-27</b> را به عنوان تست کور Out-of-Sample بدون هیچ بیش‌برازش (Selection Bias = 0) گزارش می‌کند.
        </p>

        <div className="flex flex-wrap items-center gap-3 pt-1">
          <div className="flex items-center gap-1.5 bg-slate-50 border border-slate-200 rounded-md px-2.5 h-8 text-xs">
            <span className="text-slate-600">حداقل بازی همزاد:</span>
            <select
              value={minSamples}
              onChange={(e) => setMinSamples(Number(e.target.value))}
              className="bg-transparent font-mono font-extrabold text-orange-800 focus:outline-none"
            >
              {[3, 4, 5, 7, 10].map((n) => (
                <option key={n} value={n}>
                  {n} بازی
                </option>
              ))}
            </select>
          </div>

          <div className="flex items-center gap-1.5 bg-slate-50 border border-slate-200 rounded-md px-2.5 h-8 text-xs">
            <span className="text-slate-600">حداکثر عمق اولویت:</span>
            <select
              value={maxSteps}
              onChange={(e) => setMaxSteps(Number(e.target.value))}
              className="bg-transparent font-mono font-extrabold text-orange-800 focus:outline-none"
            >
              {[3, 4, 5, 6, 7].map((n) => (
                <option key={n} value={n}>
                  {n} ستون
                </option>
              ))}
            </select>
          </div>

          <div className="flex items-center gap-1.5 bg-slate-50 border border-slate-200 rounded-md px-2.5 h-8 text-xs">
            <span className="text-slate-600">مد کشف و ارزیابی:</span>
            <select
              id="optimizer-target-window-select"
              data-testid="optimizer-target-window-select"
              value={targetWindow}
              onChange={(e) => setTargetWindow(e.target.value)}
              className="bg-transparent font-bold text-slate-800 focus:outline-none"
            >
              <option value="train_2022_26">
                کشف بدون بیش‌برازش: Train ۴ فصل ۲۰۲۲-۲۶ ← تست کور OOS ۲۰۲۶-۲۷ ★ پیشنهادی
              </option>
              <option value="composite">
                ترکیبی چندبازه ۵ فصله (۳۰ روز + ۹۰ روز + فصل ۲۰۲۶-۲۷ + کل ۵ فصل)
              </option>
              <option value="30d">پایداری ۳۰ روز اخیر</option>
              <option value="90d">پایداری ۹۰ روز اخیر</option>
              <option value="season_2026_27">نرخ برد فصل جاری ۲۰۲۶-۲۷</option>
              <option value="all">پایداری کل ۵ فصل</option>
            </select>
          </div>

          <label className="flex items-center gap-1.5 text-xs font-extrabold text-sky-950 bg-sky-50 border border-sky-300 rounded-md px-2.5 py-1 cursor-pointer">
            <input
              id="chk-enforce-matchup-early"
              data-testid="chk-enforce-matchup-early"
              type="checkbox"
              checked={enforceMatchupEarly}
              onChange={(e) => setEnforceMatchupEarly(e.target.checked)}
              className="accent-sky-700"
            />
            <span>قید اجباری AR..AZ + قطبیت استادیوم در ۳ پله اول</span>
          </label>

          <label className="flex items-center gap-1.5 text-xs font-semibold text-slate-700 cursor-pointer">
            <input
              type="checkbox"
              checked={requireDayFirst}
              onChange={(e) => setRequireDayFirst(e.target.checked)}
              className="accent-orange-600"
            />
            <span>شروع با DAY</span>
          </label>

          <button
            id="run-priority-optimizer-btn"
            data-testid="run-priority-optimizer-btn"
            type="button"
            onClick={handleRunOptimizer}
            disabled={isRunning}
            className={`h-8 px-4 rounded-md text-white text-xs font-extrabold flex items-center gap-1.5 shadow-2xs transition disabled:opacity-50 mr-auto ${
              isTricode ? 'bg-indigo-700 hover:bg-indigo-800' : 'bg-orange-600 hover:bg-orange-700'
            }`}
          >
            <Zap className="h-3.5 w-3.5" />
            <span>
              {isRunning
                ? 'در حال جستجوی بدون بیش‌برازش (۹۴ ستون)...'
                : `اجرای کشف تیم‌محور ۹۴ ستون (${timeframe})`}
            </span>
          </button>
        </div>
      </CollapsibleBox>

      {/* Confirmation Modal for Locking a Discovered Formula into Base 1 */}
      {pendingBase1Cand && (
        <div
          dir="rtl"
          data-testid="optimizer-confirm-base1-dialog"
          className="fixed inset-0 z-50 bg-slate-900/45 backdrop-blur-[2px] flex items-center justify-center p-4"
        >
          <div className="w-full max-w-lg rounded-xl bg-white border-2 border-amber-400 shadow-xl p-5 space-y-3.5 text-slate-900">
            <div className="flex items-center gap-2 text-sm font-extrabold text-amber-950">
              <Lock className="h-4 w-4 text-amber-700" />
              <span>
                تأیید تغییر «🔒 فرمول پایه ۱» مرجع در حالت {timeframe}
              </span>
            </div>
            <p className="text-xs text-slate-700 leading-relaxed">
              آیا مطمئن هستید که می‌خواهید کاندید رتبه{' '}
              <b className="font-mono">#{pendingBase1Cand.rank}</b> به عنوان عضو اول توافق مرجع ۳تایی
              (<b>پایه ۱ + کشف ۱ + کشف ۲</b>) در{' '}
              <span dir="ltr" className="font-mono font-bold text-amber-900">
                /app/data/priority_chains.json
              </span>{' '}
              جایگزین و قفل شود؟
            </p>
            <div
              dir="ltr"
              className="rounded-lg bg-amber-50 border border-amber-300 px-3 py-2 font-mono text-[11px] font-bold text-amber-950 text-right"
            >
              {pendingBase1Cand.chain_title}
            </div>
            <div className="flex items-center justify-end gap-2 pt-1">
              <button
                type="button"
                data-testid="optimizer-confirm-base1-cancel"
                onClick={() => setPendingBase1Cand(null)}
                className="px-3.5 py-1.5 rounded-lg border border-slate-300 bg-white hover:bg-slate-50 text-xs font-bold text-slate-700"
              >
                انصراف
              </button>
              <button
                type="button"
                data-testid="optimizer-confirm-base1-accept"
                onClick={handleConfirmSaveToBase1}
                className="px-3.5 py-1.5 rounded-lg bg-amber-600 hover:bg-amber-700 text-white text-xs font-extrabold flex items-center gap-1.5 shadow-2xs"
              >
                <Lock className="h-3.5 w-3.5" />
                <span>تأیید و قفل در پایه ۱</span>
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Box 2: Discovered Priority Chains Table */}
      <CollapsibleBox
        storageKey="tab4_optimizer_results"
        title={`۲. جدول زنجیره‌های اولویت کشف‌شده برای حالت ${timeframe} و ذخیره تک‌کلیکی در اسلات‌های پایه ۱، کشف ۱ و کشف ۲`}
        icon={<Layers className="h-4 w-4 text-indigo-700" />}
        summaryPills={resultsSummaryPills}
        bodyClassName="p-3.5 border-t border-slate-200/80 space-y-2.5"
      >
        {results.length === 0 ? (
          <div className="py-6 text-center text-xs text-slate-500 flex flex-col items-center gap-2">
            <Sparkles className="h-5 w-5 text-amber-500" />
            <span>
              روی دکمه «اجرای کشف تیم‌محور ۹۴ ستون ({timeframe})» کلیک کنید تا بهترین زنجیره‌های بدون بیش‌برازش از ۴ فصل Train استخراج و روی فصل جاری تست کور شوند.
            </span>
          </div>
        ) : (
          <>
            <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
              <div className="flex flex-wrap items-center gap-2">
                <label
                  htmlFor="chk-optimizer-family-diversity"
                  className="inline-flex items-center gap-1.5 rounded-md border border-indigo-200 bg-indigo-50/70 px-2.5 py-1 font-bold text-indigo-950 cursor-pointer"
                >
                  <input
                    id="chk-optimizer-family-diversity"
                    data-testid="chk-optimizer-family-diversity"
                    type="checkbox"
                    checked={diversifyFamilies}
                    onChange={(e) => setDiversifyFamilies(e.target.checked)}
                    className="accent-indigo-700"
                  />
                  <span>تنوع خانواده ستون‌ها (حداکثر ۲ فرمول از هر ستون آغازین)</span>
                </label>

                {metaInfo?.isOos && (
                  <span className="rounded bg-emerald-50 border border-emerald-300 text-emerald-900 px-2.5 py-1 font-extrabold">
                    ✓ کشف روی Train ({metaInfo.trainGames} بازی) · تست کور OOS روی ۲۰۲۶-۲۷ ({metaInfo.oosGames} بازی)
                  </span>
                )}
              </div>

              {metaInfo && (
                <span dir="ltr" className="font-mono text-emerald-700 font-bold">
                  {metaInfo.candidates} candidates · {metaInfo.ms} ms
                </span>
              )}
            </div>

            <div className="rounded-lg border border-slate-200 overflow-x-auto">
              <table className="w-full text-xs text-right" dir="rtl">
                <thead className="bg-slate-100 border-b border-slate-200 text-slate-700 font-extrabold text-[11px]">
                  <tr>
                    <th className="px-2.5 py-2 w-10">#</th>
                    <th className="px-2.5 py-2">خانواده ستون آغازین، قید AR..AZ/استادیوم و ترتیب اولویت</th>
                    <th className="px-2 py-2 text-center whitespace-nowrap">{optHdrW1}</th>
                    <th className="px-2 py-2 text-center whitespace-nowrap">{optHdrW2}</th>
                    <th className="px-2 py-2 text-center whitespace-nowrap">{optHdrW3}</th>
                    <th className="px-2 py-2 text-center whitespace-nowrap">{optHdrW4}</th>
                    <th className="px-2 py-2 text-center whitespace-nowrap">خلوص همزادها</th>
                    <th className="px-2.5 py-2 text-center whitespace-nowrap">
                      ذخیره در اسلات‌های {timeframe} (🔒 پایه ۱ / کشف ۱ / کشف ۲ / جدید)
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {visibleResults.map((cand) => {
                    const sig = stepsSignature(cand.steps);
                    const inBase1 = Boolean(sig && base1Sig === sig);
                    const inDisc1 = Boolean(sig && disc1Sig === sig);
                    const inDisc2 = Boolean(sig && disc2Sig === sig);
                    const famCls =
                      FAMILY_BADGE_STYLES[cand.lead_family_key || ''] ||
                      'bg-slate-100 text-slate-800 border-slate-300';

                    const w1Wr = cand.w1_win_rate ?? cand.win_rate_1m;
                    const w1Wins = cand.w1_wins ?? cand.wins_1m;
                    const w1Days = cand.w1_days ?? cand.days_1m;

                    const w2Wr = cand.w2_win_rate ?? cand.win_rate_3m;
                    const w2Wins = cand.w2_wins ?? cand.wins_3m;
                    const w2Days = cand.w2_days ?? cand.days_3m;

                    const w3Wr = cand.w3_win_rate ?? 0;
                    const w3Wins = cand.w3_wins ?? 0;
                    const w3Days = cand.w3_days ?? 0;

                    const w4Wr = cand.w4_win_rate ?? 0;
                    const w4Wins = cand.w4_wins ?? 0;
                    const w4Days = cand.w4_days ?? 0;

                    return (
                      <tr
                        key={cand.rank}
                        data-testid={`optimizer-row-${cand.rank}`}
                        className={
                          inBase1
                            ? 'bg-amber-50/65 hover:bg-amber-50'
                            : inDisc1 || inDisc2
                            ? 'bg-emerald-50/55 hover:bg-emerald-50'
                            : 'hover:bg-orange-50/35'
                        }
                      >
                        <td className="px-2.5 py-2.5 font-mono font-extrabold text-slate-500">
                          #{cand.rank}
                        </td>

                        <td className="px-2.5 py-2.5 space-y-1">
                          <div className="flex flex-wrap items-center gap-1.5">
                            {cand.lead_family_label && (
                              <span
                                className={`rounded border px-1.5 py-0.2 text-[10px] font-extrabold ${famCls}`}
                              >
                                {cand.lead_family_label}
                              </span>
                            )}
                            {cand.early_matchup_cols && cand.early_matchup_cols.length > 0 && (
                              <span
                                dir="ltr"
                                className="rounded bg-sky-100 border border-sky-300 text-sky-950 px-1.5 py-0.2 font-mono text-[10px] font-extrabold"
                              >
                                Matchup: {cand.early_matchup_cols.join('+')}
                              </span>
                            )}
                            {cand.early_arena_cols && cand.early_arena_cols.length > 0 && (
                              <span
                                dir="ltr"
                                className="rounded bg-rose-100 border border-rose-300 text-rose-950 px-1.5 py-0.2 font-mono text-[10px] font-extrabold"
                              >
                                Arena: {cand.early_arena_cols.join('+')}
                              </span>
                            )}
                            {inBase1 && (
                              <span className="inline-flex items-center gap-0.5 rounded bg-amber-600 text-white px-1.5 py-0.2 text-[10px] font-extrabold">
                                <Lock className="h-3 w-3" />
                                <span>🔒 فعال در پایه ۱</span>
                              </span>
                            )}
                            {inDisc1 && (
                              <span className="inline-flex items-center gap-0.5 rounded bg-emerald-600 text-white px-1.5 py-0.2 text-[10px] font-extrabold">
                                <CheckCircle2 className="h-3 w-3" />
                                <span>✓ فعال در کشف ۱</span>
                              </span>
                            )}
                            {inDisc2 && (
                              <span className="inline-flex items-center gap-0.5 rounded bg-teal-700 text-white px-1.5 py-0.2 text-[10px] font-extrabold">
                                <CheckCircle2 className="h-3 w-3" />
                                <span>✓ فعال در کشف ۲</span>
                              </span>
                            )}
                            <span className="text-[10px] font-mono text-emerald-700 font-bold">
                              پوشش ۱۰۰٪ ({cand.coverage_pct}%)
                            </span>
                          </div>
                          <div
                            dir="ltr"
                            className="font-mono text-[11px] font-bold text-slate-900 text-right"
                          >
                            {cand.chain_title}
                          </div>
                        </td>

                        <td className="px-2 py-2.5 text-center font-mono font-extrabold text-emerald-700 whitespace-nowrap ltr-num">
                          {w1Wr}% ({w1Wins}/{w1Days})
                        </td>

                        <td className="px-2 py-2.5 text-center font-mono font-extrabold text-teal-800 whitespace-nowrap ltr-num">
                          {w2Wr}% ({w2Wins}/{w2Days})
                        </td>

                        <td className="px-2 py-2.5 text-center font-mono font-bold text-sky-800 whitespace-nowrap ltr-num">
                          {w3Wr}% ({w3Wins}/{w3Days})
                        </td>

                        <td className="px-2 py-2.5 text-center font-mono font-bold text-indigo-900 whitespace-nowrap ltr-num">
                          {w4Wr}% ({w4Wins}/{w4Days})
                        </td>

                        <td className="px-2 py-2.5 text-center font-mono font-extrabold text-slate-900 whitespace-nowrap ltr-num">
                          {cand.avg_confidence_pct !== undefined
                            ? `${cand.avg_confidence_pct.toFixed(1)}%`
                            : '—'}
                        </td>

                        <td className="px-2.5 py-2.5 text-center whitespace-nowrap">
                          <div className="inline-flex items-center gap-1.5">
                            <button
                              type="button"
                              data-testid={`save-base1-btn-${cand.rank}`}
                              onClick={() => setPendingBase1Cand(cand)}
                              className={`px-2 py-1 rounded text-[10px] font-extrabold inline-flex items-center gap-0.5 transition ${
                                inBase1
                                  ? 'bg-amber-600 text-white'
                                  : 'border border-amber-400 bg-amber-50 hover:bg-amber-100 text-amber-950'
                              }`}
                            >
                              <Lock className="h-3 w-3" />
                              <span>{inBase1 ? '🔒 پایه ۱' : '🔒 ذخیره در پایه ۱'}</span>
                            </button>

                            <button
                              type="button"
                              data-testid={`save-disc1-btn-${cand.rank}`}
                              onClick={() => handleSaveToDiscoverySlot(cand, 1)}
                              className={`px-2 py-1 rounded text-[10px] font-extrabold inline-flex items-center gap-0.5 transition ${
                                inDisc1
                                  ? 'bg-emerald-600 text-white'
                                  : 'bg-indigo-600 hover:bg-indigo-700 text-white'
                              }`}
                            >
                              <Zap className="h-3 w-3" />
                              <span>{inDisc1 ? '✓ کشف ۱' : 'کشف ۱'}</span>
                            </button>

                            <button
                              type="button"
                              data-testid={`save-disc2-btn-${cand.rank}`}
                              onClick={() => handleSaveToDiscoverySlot(cand, 2)}
                              className={`px-2 py-1 rounded text-[10px] font-extrabold inline-flex items-center gap-0.5 transition ${
                                inDisc2
                                  ? 'bg-teal-700 text-white'
                                  : 'bg-violet-600 hover:bg-violet-700 text-white'
                              }`}
                            >
                              <Zap className="h-3 w-3" />
                              <span>{inDisc2 ? '✓ کشف ۲' : 'کشف ۲'}</span>
                            </button>

                            <button
                              type="button"
                              onClick={() => handleAddAsNewCustomFormula(cand)}
                              className="px-2 py-1 rounded border border-slate-300 bg-white hover:bg-slate-50 text-slate-800 text-[10px] font-bold inline-flex items-center gap-0.5"
                            >
                              <Plus className="h-3 w-3" />
                              <span>جدید</span>
                            </button>
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </>
        )}
      </CollapsibleBox>
    </div>
  );
};
