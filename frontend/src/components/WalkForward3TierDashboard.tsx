import React, { useCallback, useState } from 'react';
import {
  Activity,
  Award,
  CheckCircle2,
  Clock,
  Compass,
  Cpu,
  ExternalLink,
  Flame,
  Lock,
  RefreshCw,
  ShieldCheck,
  Sparkles,
  TrendingUp,
} from 'lucide-react';
import { api } from '../api';
import {
  DATASET_MODE_META,
  DatasetMode,
  DecisionEngineMode,
  GameDecisionCard,
  WalkForwardDashboardResponse,
  WalkForwardWindowSummary,
} from '../types';
import { CollapsibleBox } from './CollapsibleBox';
import {
  ActionTiersHistoricalScorecard,
  LiveInjuryMonitorStatusBar,
  SlateOperationalFourCards,
  SyncFreshnessBanner,
  renderActionTierBadge,
  renderComboRoleBadge,
  renderComboSafetyGateBadge,
  renderGamePlayerStatusChips,
} from './KalshiOperationalCards';

interface Props {
  datasetMode: DatasetMode;
  decisionEngineMode: DecisionEngineMode;
  onChangeDecisionEngineMode: (next: DecisionEngineMode) => void;
  dashboard: WalkForwardDashboardResponse | null;
  isLoading: boolean;
  onRefresh: () => void;
  selectedPendingDate: string;
  onChangePendingDate: (dt: string) => void;
  onDiscoverAndLockMode: (mode: DatasetMode | 'ALL') => void;
  isDiscovering?: boolean;
  onSelectGameForInspect: (date: string, gameId: string) => void;
  onSyncSheets?: () => void;
  isSyncingSheets?: boolean;
}

const ENGINE_OPTIONS: ReadonlyArray<{
  mode: DecisionEngineMode;
  badge: string;
  title: string;
  sub: string;
}> = [
  {
    mode: 'HYBRID_ASTRO_FORM',
    badge: 'پیش‌فرض R1234 ★',
    title: 'HYBRID_ASTRO_FORM',
    sub: 'کالیبراسیون ۴ قانون R1234 (Train-Locked) + IDX_5_FORM',
  },
  {
    mode: 'PURE_ASTRO_94',
    badge: 'نجوم خالص',
    title: 'PURE_ASTRO_94',
    sub: 'همزادهای ۹۴ ستونی بدون دخالت فرم تیمی',
  },
  {
    mode: 'CONTROL_FORM_ONLY',
    badge: 'خط پایه کنترل',
    title: 'CONTROL_FORM_ONLY',
    sub: 'قدرت فنی IDX_5_FORM خالص بدون نجوم',
  },
];

function renderTierBadge(tierKey: string, shortLabel: string) {
  if (tierKey === 'TIER_1') {
    return (
      <span className="inline-flex items-center gap-1 rounded-md bg-emerald-600 text-white px-2 py-0.5 text-[11px] font-extrabold shadow-2xs whitespace-nowrap">
        <Award className="h-3 w-3" />
        <span>{shortLabel}</span>
      </span>
    );
  }
  if (tierKey === 'TIER_2') {
    return (
      <span className="inline-flex items-center gap-1 rounded-md bg-sky-100 border border-sky-300 text-sky-950 px-2 py-0.5 text-[11px] font-extrabold whitespace-nowrap">
        <span>{shortLabel}</span>
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1 rounded-md bg-amber-100 border border-amber-300 text-amber-950 px-2 py-0.5 text-[11px] font-bold whitespace-nowrap">
      <span>{shortLabel}</span>
    </span>
  );
}

export const WalkForward3TierDashboard: React.FC<Props> = ({
  datasetMode,
  decisionEngineMode,
  onChangeDecisionEngineMode,
  dashboard,
  isLoading,
  onRefresh,
  selectedPendingDate,
  onChangePendingDate,
  onDiscoverAndLockMode,
  isDiscovering = false,
  onSelectGameForInspect,
  onSyncSheets,
  isSyncingSheets = false,
}) => {
  const [isRefreshingInjuries, setIsRefreshingInjuries] = useState(false);

  const handleManualInjuryRefresh = useCallback(async () => {
    setIsRefreshingInjuries(true);
    try {
      await api.refreshInjuriesNow({
        dataset_mode: datasetMode,
        target_date:
          dashboard?.selected_pending_date && dashboard.selected_pending_date !== 'ALL'
            ? dashboard.selected_pending_date
            : undefined,
      });
      onRefresh();
    } catch {
      onRefresh();
    } finally {
      setIsRefreshingInjuries(false);
    }
  }, [datasetMode, dashboard?.selected_pending_date, onRefresh]);

  const modeMeta = DATASET_MODE_META[datasetMode];
  const windows: WalkForwardWindowSummary[] = dashboard?.windows || [];
  const oosWin = windows.find((w) => w.window_key === 'season_2026_27');
  const d30Win = windows.find((w) => w.window_key === '30d');
  const pendingGames: GameDecisionCard[] = dashboard?.pending_games || [];
  const nextSlateDate = dashboard?.next_slate_date || null;

  const summaryPills = (
    <>
      <span className="rounded bg-emerald-600 text-white px-2 py-0.5 font-mono font-extrabold ltr-num">
        NO_TRADE = 0 (100.0% Coverage)
      </span>
      <span className="rounded bg-slate-900 text-amber-300 px-2 py-0.5 font-mono font-bold">
        {datasetMode} · {decisionEngineMode}
      </span>
      {oosWin && (
        <span className="rounded bg-indigo-100 border border-indigo-300 text-indigo-950 px-2 py-0.5 font-mono font-extrabold ltr-num">
          OOS 26-27: {oosWin.win_rate_pct.toFixed(1)}% (T1 ★:{' '}
          {oosWin.tiers.TIER_1.win_rate_pct.toFixed(1)}%)
        </span>
      )}
      {d30Win && (
        <span className="rounded bg-sky-100 border border-sky-300 text-sky-950 px-2 py-0.5 font-mono font-extrabold ltr-num">
          30d: {d30Win.win_rate_pct.toFixed(1)}% ({d30Win.wins}W/{d30Win.losses}L)
        </span>
      )}
    </>
  );

  return (
    <section className="flex flex-col gap-3" data-testid="walkforward-3tier-dashboard">
      {/* Box 1: 3-Engine Switch + 5-Window Walk-Forward 100% Coverage 3-Tier Evaluation Table */}
      <CollapsibleBox
        storageKey="top_walkforward_3tier_table"
        defaultExpanded={true}
        title={`📊 جدول ارزیابی Walk-Forward سه سطحی با پوشش ۱۰۰٪ بازی‌ها (NO_TRADE = 0) · حالت ${modeMeta.short_fa}`}
        icon={<TrendingUp className="h-4 w-4 text-emerald-700" />}
        summaryPills={summaryPills}
        headerRight={
          <div className="flex items-center gap-1.5 flex-wrap">
            <button
              id="btn-discover-lock-current"
              data-testid="btn-discover-lock-current"
              type="button"
              disabled={isDiscovering || !dashboard?.has_data}
              onClick={() => onDiscoverAndLockMode(datasetMode)}
              title="کشف و قفل خودکار ۳ زنجیره متنوع بدون نشت منحصراً روی ۴ فصل آموزش (< 2026-10-01) برای این تب"
              className="h-7 px-2.5 rounded-md border border-violet-300 bg-violet-50 hover:bg-violet-100 text-[11px] font-extrabold text-violet-950 flex items-center gap-1 transition disabled:opacity-50"
            >
              <Lock className="h-3 w-3 text-violet-700" />
              <span>{isDiscovering ? 'در حال کشف OOS...' : `کشف و قفل Train (${datasetMode})`}</span>
            </button>

            <button
              id="btn-discover-lock-all5"
              data-testid="btn-discover-lock-all5"
              type="button"
              disabled={isDiscovering || !dashboard?.has_data}
              onClick={() => onDiscoverAndLockMode('ALL')}
              title="کشف و قفل هم‌زمان زنجیره‌های بدون نشت (Train < 2026-10-01) در هر ۵ اسلات ایزوله"
              className="h-7 px-2.5 rounded-md border border-indigo-300 bg-indigo-600 hover:bg-indigo-700 text-[11px] font-extrabold text-white flex items-center gap-1 transition disabled:opacity-50"
            >
              <Sparkles className="h-3 w-3" />
              <span>قفل OOS هر ۵ تب</span>
            </button>

            <button
              type="button"
              onClick={onRefresh}
              disabled={isLoading}
              className="h-7 px-2 rounded-md border border-slate-300 bg-white hover:bg-slate-50 text-[11px] font-bold text-slate-700 flex items-center gap-1 disabled:opacity-50"
            >
              <RefreshCw className={`h-3 w-3 ${isLoading ? 'animate-spin' : ''}`} />
              <span>بروزرسانی</span>
            </button>
          </div>
        }
        bodyClassName="p-3.5 border-t border-slate-200/80 space-y-3"
      >
        {/* 3-Way Decision Engine Switcher */}
        <div className="rounded-xl border border-slate-200 bg-slate-50/90 p-2.5 flex flex-wrap items-center justify-between gap-2.5">
          <div className="flex items-center gap-2 flex-wrap">
            <span className="text-xs font-extrabold text-slate-800 flex items-center gap-1.5">
              <Cpu className="h-4 w-4 text-orange-600" />
              <span>سوییچ موتور تصمیم‌گیری (Decision Engine):</span>
            </span>
            <div
              data-testid="decision-engine-switcher"
              className="inline-flex flex-wrap items-center gap-1.5"
            >
              {ENGINE_OPTIONS.map((opt) => {
                const active = decisionEngineMode === opt.mode;
                return (
                  <button
                    key={opt.mode}
                    id={`btn-engine-${opt.mode.toLowerCase()}`}
                    data-testid={`btn-engine-${opt.mode.toLowerCase()}`}
                    type="button"
                    onClick={() => onChangeDecisionEngineMode(opt.mode)}
                    className={`px-3 py-1.5 rounded-lg border text-right transition-all flex items-center gap-2 ${
                      active
                        ? 'bg-slate-900 text-white border-slate-900 shadow-sm ring-2 ring-orange-400/70'
                        : 'bg-white text-slate-700 border-slate-300 hover:bg-slate-100'
                    }`}
                  >
                    <div>
                      <div className="flex items-center gap-1.5">
                        <span className="font-mono text-[11px] font-extrabold">{opt.title}</span>
                        <span
                          className={`text-[10px] px-1.5 py-0.2 rounded font-bold ${
                            active
                              ? 'bg-amber-400 text-slate-950'
                              : 'bg-slate-100 text-slate-600 border border-slate-200'
                          }`}
                        >
                          {opt.badge}
                        </span>
                      </div>
                      <div
                        className={`text-[10px] mt-0.5 ${
                          active ? 'text-slate-300' : 'text-slate-500'
                        }`}
                      >
                        {opt.sub}
                      </div>
                    </div>
                  </button>
                );
              })}
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
            <span className="inline-flex items-center gap-1 rounded-md bg-emerald-50 border border-emerald-300 text-emerald-950 px-2.5 py-1 font-extrabold">
              <ShieldCheck className="h-3.5 w-3.5 text-emerald-700" />
              <span>پوشش ۱۰۰.۰٪ (NO_TRADE = 0) · Tier 1 + 2 + 3 = 100%</span>
            </span>
            {dashboard?.tier_thresholds_locked && (
              <span
                dir="ltr"
                className="inline-flex items-center gap-1 rounded-md bg-white border border-slate-300 text-slate-700 px-2.5 py-1 font-mono font-bold"
                title="آستانه‌های صدکی q67 و q33 قفل‌شده منحصراً روی ۴ فصل آموزش (< 2026-10-01)"
              >
                Train(&lt;{dashboard.train_cutoff_date}): T1≥
                {dashboard.tier_thresholds_locked.tier1_min_prob_pct.toFixed(1)}% | T2≥
                {dashboard.tier_thresholds_locked.tier2_min_prob_pct.toFixed(1)}%
              </span>
            )}
            {modeMeta.is_differential && (
              <span className="inline-flex items-center gap-1 rounded-md bg-violet-50 border border-violet-300 text-violet-900 px-2 py-1 font-bold">
                <span>باینینگ متقارن حول صفر (sign_range) + Net_BCD_Total ✓</span>
              </span>
            )}
          </div>
        </div>

        {/* Main 5-Window Walk-Forward Table */}
        {!dashboard?.has_data ? (
          <div className="rounded-lg border border-amber-200 bg-amber-50/70 p-4 text-xs text-amber-950 font-semibold">
            داده Parquet برای حالت <b className="font-mono">{datasetMode}</b> هنوز بارگذاری نشده است. روی دکمه{' '}
            <b>«همگام‌سازی هر ۵ تب از Google Sheets + نتایج زنده NBA CDN»</b> در نوار بالا کلیک کنید.
          </div>
        ) : (
          <div className="overflow-x-auto rounded-xl border border-slate-200">
            <table className="w-full text-xs border-collapse">
              <thead>
                <tr className="bg-slate-900 text-slate-100 text-[11px]">
                  <th className="py-2.5 px-3 text-right font-extrabold border-l border-slate-800">
                    پنجره ارزیابی Walk-Forward
                  </th>
                  <th className="py-2.5 px-2.5 text-center font-extrabold border-l border-slate-800">
                    کل ۱۰۰٪ پوشش
                    <div className="text-[10px] font-normal text-emerald-300">NO_TRADE = 0</div>
                  </th>
                  <th className="py-2.5 px-2.5 text-center font-extrabold border-l border-slate-800">
                    تفکیک جهت
                    <div className="text-[10px] font-normal text-slate-300">Home(UP)% · Away(DN)%</div>
                  </th>
                  <th className="py-2.5 px-2.5 text-center font-extrabold bg-emerald-950/80 border-l border-slate-800">
                    Tier 1 — سیگنال پرقدرت ★
                    <div className="text-[10px] font-normal text-emerald-300">۱/۳ بالایی قدرت</div>
                  </th>
                  <th className="py-2.5 px-2.5 text-center font-extrabold bg-sky-950/70 border-l border-slate-800">
                    Tier 2 — سیگنال متوسط
                    <div className="text-[10px] font-normal text-sky-300">۱/۳ میانی</div>
                  </th>
                  <th className="py-2.5 px-2.5 text-center font-extrabold bg-amber-950/60 border-l border-slate-800">
                    Tier 3 — بازی نزدیک / نوسانی
                    <div className="text-[10px] font-normal text-amber-300">۱/۳ نزدیک ۵۰-۵۰</div>
                  </th>
                  <th className="py-2.5 px-2.5 text-center font-extrabold border-l border-slate-800">
                    سلامت شیب یکنواخت
                    <div className="text-[10px] font-normal text-slate-300">Tier 1 &gt; Tier 2 &gt; Tier 3</div>
                  </th>
                  <th className="py-2.5 px-2.5 text-center font-extrabold border-l border-slate-800">
                    متادیتای توافق ۳ زنجیره
                    <div className="text-[10px] font-normal text-slate-300">3/3 vs 2/3 (بدون حذف)</div>
                  </th>
                  <th className="py-2.5 px-2.5 text-center font-extrabold">
                    مقایسه ۳ موتور (Win%)
                    <div className="text-[10px] font-normal text-amber-300">Hybrid · Astro · Form</div>
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200 bg-white">
                {windows.map((w) => {
                  const t1 = w.tiers.TIER_1;
                  const t2 = w.tiers.TIER_2;
                  const t3 = w.tiers.TIER_3;
                  const lift = dashboard.lift_by_window?.[w.window_key];
                  const isBlindOos =
                    w.window_key === 'season_2026_27' ||
                    w.window_key === '30d' ||
                    w.window_key === '14d';

                  return (
                    <tr
                      key={w.window_key}
                      className={`hover:bg-slate-50/90 transition-colors ${
                        w.window_key === 'season_2026_27' ? 'bg-indigo-50/35' : ''
                      }`}
                    >
                      <td className="py-2.5 px-3 border-l border-slate-200">
                        <div className="flex items-center gap-1.5 flex-wrap">
                          <span className="font-extrabold text-slate-900">{w.title_fa}</span>
                          {isBlindOos && (
                            <span className="rounded bg-indigo-600 text-white px-1.5 py-0.2 text-[10px] font-mono font-bold">
                              BLIND OOS
                            </span>
                          )}
                        </div>
                        <div dir="ltr" className="text-[10px] font-mono text-slate-500 mt-0.5">
                          {w.start_date || '—'} → {w.end_date || '—'} · N={w.n_predicted}/{w.n_settled} (100%)
                        </div>
                      </td>

                      <td className="py-2.5 px-2.5 text-center border-l border-slate-200 font-mono ltr-num">
                        <div className="text-sm font-extrabold text-slate-900">
                          {w.win_rate_pct.toFixed(2)}%
                        </div>
                        <div className="text-[11px] font-bold text-slate-600">
                          <span className="text-emerald-700">{w.wins}W</span> /{' '}
                          <span className="text-rose-700">{w.losses}L</span>
                        </div>
                      </td>

                      <td className="py-2.5 px-2.5 text-center border-l border-slate-200 font-mono ltr-num">
                        <div className="text-[11px] font-bold text-emerald-800">
                          UP: {w.home_up.win_rate_pct.toFixed(1)}% ({w.home_up.wins}/{w.home_up.predicted})
                        </div>
                        <div className="text-[11px] font-bold text-indigo-800 mt-0.5">
                          DN: {w.away_down.win_rate_pct.toFixed(1)}% ({w.away_down.wins}/{w.away_down.predicted})
                        </div>
                      </td>

                      <td className="py-2.5 px-2.5 text-center border-l border-slate-200 bg-emerald-50/45 font-mono ltr-num">
                        <div className="text-sm font-extrabold text-emerald-900">
                          {t1.win_rate_pct.toFixed(2)}%
                        </div>
                        <div className="text-[11px] text-emerald-800 font-bold">
                          {t1.wins}W / {t1.losses}L · ({t1.share_pct}%)
                        </div>
                      </td>

                      <td className="py-2.5 px-2.5 text-center border-l border-slate-200 bg-sky-50/35 font-mono ltr-num">
                        <div className="text-sm font-extrabold text-sky-950">
                          {t2.win_rate_pct.toFixed(2)}%
                        </div>
                        <div className="text-[11px] text-sky-800 font-bold">
                          {t2.wins}W / {t2.losses}L · ({t2.share_pct}%)
                        </div>
                      </td>

                      <td className="py-2.5 px-2.5 text-center border-l border-slate-200 bg-amber-50/35 font-mono ltr-num">
                        <div className="text-sm font-extrabold text-amber-950">
                          {t3.win_rate_pct.toFixed(2)}%
                        </div>
                        <div className="text-[11px] text-amber-900 font-bold">
                          {t3.wins}W / {t3.losses}L · ({t3.share_pct}%)
                        </div>
                      </td>

                      <td className="py-2.5 px-2.5 text-center border-l border-slate-200">
                        <span
                          className={`inline-flex items-center gap-1 rounded-md px-2 py-0.5 text-[11px] font-extrabold ${
                            w.monotonic_health.is_strict_monotonic
                              ? 'bg-emerald-100 border border-emerald-300 text-emerald-950'
                              : w.monotonic_health.is_t1_ge_t3
                              ? 'bg-sky-100 border border-sky-300 text-sky-950'
                              : 'bg-amber-100 border border-amber-300 text-amber-950'
                          }`}
                        >
                          {w.monotonic_health.is_strict_monotonic && (
                            <CheckCircle2 className="h-3 w-3 text-emerald-700 shrink-0" />
                          )}
                          <span>{w.monotonic_health.label_fa}</span>
                        </span>
                      </td>

                      <td className="py-2.5 px-2.5 text-center border-l border-slate-200 font-mono ltr-num text-[11px]">
                        <div className="font-bold text-slate-800">
                          3/3: {w.consensus_meta.unanimous_3of3.win_rate_pct.toFixed(1)}% (
                          {w.consensus_meta.unanimous_3of3.total})
                        </div>
                        <div className="text-slate-600 mt-0.5">
                          2/3: {w.consensus_meta.majority_2of3.win_rate_pct.toFixed(1)}% (
                          {w.consensus_meta.majority_2of3.total})
                        </div>
                      </td>

                      <td className="py-2.5 px-2.5 text-center font-mono ltr-num text-[11px]">
                        {lift ? (
                          <div className="space-y-0.5">
                            <div className="font-extrabold text-slate-900">
                              H:{lift.hybrid_win_rate_pct.toFixed(1)}% · A:{lift.pure_astro_win_rate_pct.toFixed(1)}% · F:{lift.control_form_win_rate_pct.toFixed(1)}%
                            </div>
                            <div
                              className={`font-bold ${
                                lift.lift_vs_form_pct >= 0 ? 'text-emerald-700' : 'text-amber-700'
                              }`}
                            >
                              Lift vs Form: {lift.lift_vs_form_pct >= 0 ? '+' : ''}
                              {lift.lift_vs_form_pct.toFixed(2)}% (T1:{' '}
                              {lift.tier1_lift_vs_form_pct >= 0 ? '+' : ''}
                              {lift.tier1_lift_vs_form_pct.toFixed(2)}%)
                            </div>
                          </div>
                        ) : (
                          '—'
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}

        {dashboard?.has_data && (
          <ActionTiersHistoricalScorecard
            datasetMode={datasetMode}
            trainSummary={dashboard.action_tiers_historical?.train_2022_26}
            oosSummary={dashboard.action_tiers_historical?.season_2026_27}
            tierUGuard={dashboard.tier_u_train_guard}
          />
        )}
      </CollapsibleBox>

      {/* Box 2: Upcoming PENDING Games Decision Desk (Tonight & Future Days in Tip-Off Order) */}
      {dashboard?.has_data && (
        <CollapsibleBox
          storageKey="top_pending_decision_desk"
          defaultExpanded={true}
          title={`🎯 میز تصمیم‌گیری بازی‌های آینده (PENDING امشب و روزهای بعد · پوشش ۱۰۰٪ · NO_TRADE = 0 + ۵ تایر عملیاتی Kalshi)`}
          icon={<Compass className="h-4 w-4 text-orange-600" />}
          summaryPills={
            <>
              <span className="rounded bg-orange-600 text-white px-2 py-0.5 font-mono font-extrabold ltr-num">
                {nextSlateDate ? `امشب ${nextSlateDate}: ${dashboard.next_slate_games_count ?? 0} مسابقه` : 'بدون بازی PENDING'}
              </span>
              <span className="rounded bg-slate-100 border border-slate-300 text-slate-800 px-2 py-0.5 font-mono font-bold ltr-num">
                کل PENDING فصل: {dashboard.pending_rows ?? 0}
              </span>
            </>
          }
          bodyClassName="p-3.5 border-t border-slate-200/80 space-y-3"
        >
          {/* Live 5-Min Pre-Game Lineup & Injury Monitor Bar + Data Freshness Indicator */}
          <LiveInjuryMonitorStatusBar
            monitor={dashboard.live_injury_monitor}
            kalshiFeed={dashboard.kalshi_live_feed}
            isRefreshing={isRefreshingInjuries}
            onManualRefresh={handleManualInjuryRefresh}
            onAutoCountdownElapsed={onRefresh}
          />

          <SyncFreshnessBanner
            datasetMode={datasetMode}
            syncFreshness={dashboard.sync_freshness}
            onSyncSheets={onSyncSheets}
            isSyncingSheets={isSyncingSheets}
          />

          {/* Pending Date Filter Pills */}
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-1.5 flex-wrap">
              <span className="text-xs font-bold text-slate-700 flex items-center gap-1">
                <Clock className="h-3.5 w-3.5 text-orange-600" />
                <span>انتخاب شب مسابقات آینده:</span>
              </span>
              {(dashboard.pending_dates || []).slice(0, 8).map((dt, idx) => {
                const isSel =
                  selectedPendingDate === dt || (!selectedPendingDate && idx === 0);
                return (
                  <button
                    key={dt}
                    type="button"
                    onClick={() => onChangePendingDate(dt)}
                    className={`px-2.5 py-1 rounded-md text-xs font-mono font-bold border transition ${
                      isSel
                        ? 'bg-orange-600 text-white border-orange-600 shadow-2xs'
                        : 'bg-white text-slate-700 border-slate-300 hover:bg-slate-50'
                    }`}
                  >
                    {idx === 0 ? `★ امشب ${dt}` : dt}
                  </button>
                );
              })}
              {(dashboard.pending_dates || []).length > 1 && (
                <button
                  type="button"
                  onClick={() => onChangePendingDate('ALL')}
                  className={`px-2.5 py-1 rounded-md text-xs font-bold border transition ${
                    selectedPendingDate === 'ALL'
                      ? 'bg-slate-900 text-white border-slate-900'
                      : 'bg-white text-slate-700 border-slate-300 hover:bg-slate-50'
                  }`}
                >
                  نمایش روزهای بعد (۸۰ بازی آینده)
                </button>
              )}
            </div>

            <div className="text-[11px] text-slate-500 font-semibold">
              مرتب‌شده به ترتیب زمان شروع بازی (Tip-Off UTC) · نمایش <b className="font-mono">Fair ¢</b> پایه،{' '}
              <b className="font-mono">Injury-Adjusted Fair ¢</b>، قیمت زنده <b className="font-mono">Kalshi ¢</b> و{' '}
              <b className="font-mono">Edge ¢</b>
            </div>
          </div>

          {/* 4 Scannable Operational Kalshi Cards for Selected Night */}
          <SlateOperationalFourCards
            baskets={dashboard.slate_operational_baskets}
            onSelectGame={onSelectGameForInspect}
          />

          {pendingGames.length === 0 ? (
            <div className="rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs text-slate-600">
              هیچ مسابقه PENDING در این تاریخ یافت نشد.
            </div>
          ) : (
            <div className="overflow-x-auto rounded-xl border border-slate-200">
              <table className="w-full text-xs border-collapse">
                <thead>
                  <tr className="bg-slate-100 text-slate-800 text-[11px] border-b border-slate-200">
                    <th className="py-2 px-2.5 text-right font-extrabold">زمان شروع، مسابقه و مصدومان زنده</th>
                    <th className="py-2 px-2.5 text-center font-extrabold">جهت قطعی مدل</th>
                    <th className="py-2 px-2.5 text-center font-extrabold">سطح اطمینان</th>
                    <th className="py-2 px-2.5 text-center font-extrabold">
                      تایر عملیاتی Kalshi و گیت ایمنی کمبو
                    </th>
                    <th className="py-2 px-2.5 text-center font-extrabold">
                      Fair ¢ · Injury-Adj Fair ¢ · Kalshi Live ¢ &amp; Edge ¢
                    </th>
                    <th className="py-2 px-2.5 text-center font-extrabold">
                      مقایسه فنی IDX_5_FORM (میزبان vs میهمان)
                    </th>
                    <th className="py-2 px-2.5 text-center font-extrabold">
                      همزادهای ۳ زنجیره فعال ({datasetMode})
                    </th>
                    <th className="py-2 px-2 text-center font-extrabold">کالبدشکافی</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-200 bg-white">
                  {pendingGames.map((g) => {
                    const isUp = g.predicted_dir === 'UP';
                    const f = g.idx_5_form;
                    const ast = g.astro_twins;
                    const at = g.action_tier;
                    const km = g.kalshi_market;
                    const adjFairCents = g.fair_adj_cents ?? g.fair_cents;
                    const adjFairPct = g.fair_adj_prob_pct ?? g.fair_prob_pct;
                    const deltaSel = g.injury_logit_delta_selected ?? 0;
                    const kalshiCents = km?.available ? km.kalshi_live_cents : null;
                    const edgeCents = km?.available ? km.edge_cents : null;
                    return (
                      <tr key={g.game_id} className="hover:bg-orange-50/30 transition-colors">
                        <td className="py-2.5 px-2.5">
                          <div className="flex items-center gap-1.5 flex-wrap">
                            <span
                              dir="ltr"
                              className="font-mono font-extrabold text-slate-900 text-xs"
                            >
                              {g.matchup}
                            </span>
                            <span
                              dir="ltr"
                              className="rounded bg-slate-100 border border-slate-200 px-1.5 py-0.2 font-mono text-[10px] text-slate-600"
                            >
                              ID:{g.game_id}
                            </span>
                          </div>
                          <div className="text-[11px] text-slate-500 mt-0.5 flex items-center gap-1.5 flex-wrap">
                            <span dir="ltr" className="font-mono font-semibold text-slate-700">
                              {g.date} · {g.start_time_et || g.start_time_local || 'Scheduled'}
                            </span>
                            <span>·</span>
                            <span>{g.arena_name}</span>
                          </div>
                          {renderGamePlayerStatusChips(g.live_injury, 3)}
                        </td>

                        <td className="py-2.5 px-2.5 text-center">
                          <span
                            className={`inline-flex items-center gap-1 rounded-lg px-2.5 py-1 text-xs font-extrabold border ${
                              isUp
                                ? 'bg-emerald-50 border-emerald-400 text-emerald-900'
                                : 'bg-indigo-50 border-indigo-400 text-indigo-900'
                            }`}
                          >
                            <span>{isUp ? '▲ UP' : '▼ DOWN'}</span>
                            <span>·</span>
                            <span className="font-mono">{g.predicted_team_tricode}</span>
                          </span>
                          <div className="text-[10px] text-slate-500 mt-0.5">
                            {isUp ? 'برد میزبان' : 'برد میهمان'}
                          </div>
                        </td>

                        <td className="py-2.5 px-2.5 text-center">
                          {renderTierBadge(g.tier_key, g.tier_short_fa)}
                        </td>

                        <td className="py-2.5 px-2.5 text-center">
                          <div className="flex flex-col items-center gap-1">
                            <div className="flex flex-wrap items-center justify-center gap-1">
                              {renderActionTierBadge(at)}
                              {g.combo_leg_role && renderComboRoleBadge(g.combo_leg_role)}
                            </div>
                            {g.live_injury?.combo_safety_gate &&
                              renderComboSafetyGateBadge(g.live_injury.combo_safety_gate)}
                            {km?.market_sanity_veto && (
                              <span
                                data-testid={`desk-market-veto-${g.game_id}`}
                                title={km.veto_reason_fa || ''}
                                className="rounded bg-rose-600 text-white px-2 py-0.5 text-[10px] font-extrabold shadow-2xs"
                              >
                                {km.veto_badge_fa || '⚠️ شکاف منفی بازار (Market Sanity Veto)'}
                              </span>
                            )}
                            {at?.action_tier_key === 'TIER_U' && (
                              <span
                                dir="ltr"
                                className="rounded bg-amber-100 border border-amber-300 text-amber-950 px-1.5 py-0.2 font-mono text-[10px] font-extrabold"
                              >
                                معکوس: {at.contrarian_team_tricode} ({at.upset_prob_pct}% · Max ≤{at.max_buy_cents}¢)
                              </span>
                            )}
                            {at?.action_tier_key === 'TIER_H' && (
                              <span className="rounded bg-rose-100 border border-rose-300 text-rose-900 px-1.5 py-0.2 text-[10px] font-extrabold">
                                معکوس ممنوع! ({at.recommended_team_tricode})
                              </span>
                            )}
                            {at && at.action_tier_key !== 'TIER_U' && at.action_tier_key !== 'TIER_H' && (
                              <span className="text-[10px] text-slate-500 font-semibold max-w-[180px] leading-tight">
                                {at.kalshi_guidance_fa}
                              </span>
                            )}
                          </div>
                        </td>

                        <td className="py-2.5 px-2.5 text-center font-mono ltr-num space-y-1">
                          <div className="text-xs font-extrabold text-slate-800">
                            Fair پایه: {g.fair_prob_pct.toFixed(1)}% ·{' '}
                            <span className="rounded bg-slate-100 border border-slate-300 text-slate-900 px-1.5 py-0.2">
                              {g.fair_cents}¢
                            </span>
                          </div>
                          <div className="text-xs font-extrabold">
                            <span className="font-sans text-[10px] text-slate-600">Injury-Adjusted Fair: </span>
                            <span
                              className={`rounded border px-1.5 py-0.2 ${
                                g.has_injury_adjustment
                                  ? deltaSel < 0
                                    ? 'bg-rose-50 border-rose-300 text-rose-900'
                                    : 'bg-emerald-50 border-emerald-300 text-emerald-900'
                                  : 'bg-amber-50 border-amber-300 text-amber-950'
                              }`}
                            >
                              {adjFairPct.toFixed(1)}% · {adjFairCents}¢
                              {g.has_injury_adjustment
                                ? ` (${deltaSel >= 0 ? '+' : ''}${deltaSel.toFixed(2)}L)`
                                : ''}
                            </span>
                          </div>
                          <div className="flex flex-wrap items-center justify-center gap-1 text-[11px]">
                            {kalshiCents !== null ? (
                              <>
                                <span className="rounded bg-slate-900 text-cyan-300 px-1.5 py-0.2 font-extrabold">
                                  Kalshi Live: {kalshiCents}¢
                                </span>
                                {edgeCents !== null && (
                                  <span
                                    className={`rounded border px-1.5 py-0.2 font-extrabold ${
                                      edgeCents >= 4
                                        ? 'bg-emerald-600 border-emerald-700 text-white'
                                        : edgeCents >= 0
                                        ? 'bg-emerald-100 border-emerald-300 text-emerald-950'
                                        : 'bg-amber-100 border-amber-300 text-amber-950'
                                    }`}
                                  >
                                    Edge: {edgeCents >= 0 ? '+' : ''}
                                    {edgeCents}¢
                                  </span>
                                )}
                              </>
                            ) : (
                              <span className="text-[10px] text-slate-400">Kalshi Live: —</span>
                            )}
                          </div>
                          <div className="text-[10px] text-slate-500">
                            Home(UP): {g.fair_adj_up_cents ?? g.fair_up_cents}¢ | Away(DN):{' '}
                            {g.fair_adj_down_cents ?? g.fair_down_cents}¢
                          </div>
                        </td>

                        <td className="py-2.5 px-2.5 text-center font-mono ltr-num text-[11px]">
                          <div className="font-extrabold text-slate-800 flex items-center justify-center gap-1.5 flex-wrap">
                            <span>
                              {g.home_tricode} {f.home_idx_5_form.toFixed(1)}
                            </span>
                            <span className="text-slate-400">vs</span>
                            <span>
                              {g.away_tricode} {f.away_idx_5_form.toFixed(1)}
                            </span>
                            <span
                              className={`rounded px-1 py-0.2 text-[10px] ${
                                f.idx_5_form_diff >= 0
                                  ? 'bg-emerald-100 text-emerald-900'
                                  : 'bg-indigo-100 text-indigo-900'
                              }`}
                            >
                              Δ{f.idx_5_form_diff >= 0 ? '+' : ''}
                              {f.idx_5_form_diff.toFixed(1)}
                            </span>
                          </div>
                          <div className="text-[10px] text-slate-500 mt-0.5 flex items-center justify-center gap-1.5 flex-wrap">
                            <span>
                              Pyth: {f.home_pyth_pct}%/{f.away_pyth_pct}%
                            </span>
                            <span>·</span>
                            <span>
                              L15: {f.home_last15_record}({f.home_last15_net_pts >= 0 ? '+' : ''}
                              {f.home_last15_net_pts}) vs {f.away_last15_record}(
                              {f.away_last15_net_pts >= 0 ? '+' : ''}
                              {f.away_last15_net_pts})
                            </span>
                            {(f.home_is_b2b || f.away_is_b2b) && (
                              <span className="rounded bg-rose-100 border border-rose-300 text-rose-900 px-1 font-bold inline-flex items-center gap-0.5">
                                <Flame className="h-2.5 w-2.5" />
                                {f.home_is_b2b ? `${g.home_tricode} B2B` : ''}
                                {f.home_is_b2b && f.away_is_b2b ? ' & ' : ''}
                                {f.away_is_b2b ? `${g.away_tricode} B2B` : ''}
                              </span>
                            )}
                          </div>
                        </td>

                        <td className="py-2.5 px-2.5 text-center font-mono ltr-num text-[11px]">
                          <div className="flex items-center justify-center gap-1.5 flex-wrap">
                            <span
                              className={`rounded px-1.5 py-0.2 font-extrabold text-[10px] ${
                                ast.is_3of3
                                  ? 'bg-orange-100 border border-orange-300 text-orange-950'
                                  : 'bg-slate-100 border border-slate-300 text-slate-700'
                              }`}
                            >
                              {ast.consensus_tier} ({ast.astro_predicted_dir})
                            </span>
                            <span className="font-bold text-slate-800">
                              {ast.up_twins}▲/{ast.down_twins}▼ ({ast.raw_purity_pct}%)
                            </span>
                          </div>
                          <div className="text-[10px] text-slate-500 mt-0.5 flex items-center justify-center gap-1 flex-wrap">
                            {ast.member_chains.map((mc) => (
                              <span
                                key={mc.slot_index}
                                className="rounded bg-slate-50 border border-slate-200 px-1"
                              >
                                #{mc.slot_index}:{mc.predicted_dir === 'UP' ? '▲' : '▼'}
                                {mc.confidence_pct.toFixed(0)}%({mc.final_count})
                              </span>
                            ))}
                          </div>
                        </td>

                        <td className="py-2.5 px-2 text-center">
                          <button
                            type="button"
                            onClick={() => onSelectGameForInspect(g.date, g.game_id)}
                            className="h-7 px-2 rounded-md border border-slate-300 bg-white hover:bg-orange-50 hover:border-orange-300 text-[11px] font-bold text-slate-700 inline-flex items-center gap-1 transition"
                            title="مشاهده ردیابی کامل پله‌به‌پله ۹۴ ستون این مسابقه"
                          >
                            <Activity className="h-3 w-3 text-orange-600" />
                            <span>ردیابی</span>
                            <ExternalLink className="h-2.5 w-2.5 text-slate-400" />
                          </button>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </CollapsibleBox>
      )}
    </section>
  );
};
