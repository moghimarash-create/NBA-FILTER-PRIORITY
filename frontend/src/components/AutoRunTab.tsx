import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  ArrowUpLeft,
  CheckCircle2,
  CopyCheck,
  Flame,
  GitMerge,
  Layers,
  ListFilter,
  MapPin,
  RefreshCw,
  Scale,
  ShieldCheck,
  Sparkles,
  Trophy,
  XCircle,
  Zap,
} from 'lucide-react';
import { api } from '../api';
import {
  AutoRunResponse,
  GematriaMode,
  NightlyComboTicket,
  NightlySignalBoardResponse,
} from '../types';
import { CollapsibleBox } from './CollapsibleBox';
import {
  ActionTiersHistoricalScorecard,
  LiveInjuryMonitorStatusBar,
  SlateOperationalFourCards,
  SyncFreshnessBanner,
  renderComboSafetyGateBadge,
  renderGamePlayerStatusChips,
} from './KalshiOperationalCards';
import { ElementCell, ResultBadge, formatPrice } from './TableBadges';

interface Props {
  timeframe?: GematriaMode;
  activeChainId?: string;
  fullnameChainId?: string;
  tricodeChainId?: string;
  onSelectChainId?: (chainId: string) => void;
  targetDate: string;
  targetGameId?: string;
  onSelectTargetGame: (date: string, gameId?: string) => void;
  data: AutoRunResponse | null;
  onCopyToManualFilters: () => void;
  onSyncSheets?: () => void;
  isSyncingSheets?: boolean;
}

type ComboBasketKey = 'FULL_NAME' | 'TRICODE' | 'DUAL_3OF3';

export const AutoRunTab: React.FC<Props> = ({
  timeframe = 'FULL_NAME',
  fullnameChainId,
  tricodeChainId,
  onSelectChainId,
  targetDate,
  targetGameId,
  onSelectTargetGame,
  data,
  onCopyToManualFilters,
  onSyncSheets,
  isSyncingSheets = false,
}) => {
  const isEnsemble = Boolean(data?.is_ensemble && data?.ensemble);
  const ensMeta = data?.ensemble ?? null;

  const [nightlyBoard, setNightlyBoard] = useState<NightlySignalBoardResponse | null>(null);
  const [loadingBoard, setLoadingBoard] = useState<boolean>(false);
  const [refreshingInjuries, setRefreshingInjuries] = useState<boolean>(false);
  const [selectedComboMode, setSelectedComboMode] = useState<ComboBasketKey>(
    timeframe === 'TRICODE' ? 'TRICODE' : 'FULL_NAME'
  );

  useEffect(() => {
    setSelectedComboMode(timeframe === 'TRICODE' ? 'TRICODE' : 'FULL_NAME');
  }, [timeframe]);

  const fetchNightlyBoard = useCallback(async () => {
    if (!targetDate) return;
    setLoadingBoard(true);
    try {
      const res = await api.getNightlyBoard({
        target_date: targetDate,
        dataset_mode: timeframe,
        timeframe,
        fullname_chain_id: fullnameChainId,
        tricode_chain_id: tricodeChainId,
      });
      setNightlyBoard(res);
    } catch {
      // Non-fatal if empty dataset
    } finally {
      setLoadingBoard(false);
    }
  }, [targetDate, timeframe, fullnameChainId, tricodeChainId]);

  const handleManualRefreshInjuries = useCallback(async () => {
    setRefreshingInjuries(true);
    try {
      await api.refreshInjuriesNow({
        dataset_mode: timeframe,
        timeframe,
        target_date: targetDate || undefined,
      });
      await fetchNightlyBoard();
    } catch {
      await fetchNightlyBoard();
    } finally {
      setRefreshingInjuries(false);
    }
  }, [timeframe, targetDate, fetchNightlyBoard]);

  useEffect(() => {
    fetchNightlyBoard();
  }, [fetchNightlyBoard]);

  const appliedStepsCount = useMemo(
    () => (data?.steps || []).filter((s) => s.status === 'APPLIED').length,
    [data?.steps]
  );

  const activeBasket = nightlyBoard?.combo_baskets?.[selectedComboMode] || null;
  const effectiveSelectedGameId = targetGameId || data?.target_game_id || '';

  const renderComboTicketCard = (ticket: NightlyComboTicket | null, fallbackTitle: string) => {
    if (!ticket) {
      return (
        <div className="rounded-xl border border-dashed border-slate-300 bg-slate-50/70 p-3 text-xs text-slate-500 flex items-center justify-between">
          <span className="font-bold">{fallbackTitle}</span>
          <span>تعداد بازی‌های ۳/۳ ★ این شب برای تشکیل این کمبو کافی نیست.</span>
        </div>
      );
    }

    const outBadge =
      ticket.outcome === 'WIN'
        ? 'bg-emerald-600 text-white'
        : ticket.outcome === 'LOSS'
        ? 'bg-rose-600 text-white'
        : 'bg-sky-600 text-white';

    return (
      <div
        data-testid={`nightly-combo-ticket-${ticket.leg_count}leg`}
        className="rounded-xl border-2 border-amber-300 bg-gradient-to-br from-amber-50 via-white to-orange-50/60 p-3 shadow-xs space-y-2"
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-1.5">
            <Flame className="h-4 w-4 text-orange-600" />
            <span className="text-xs font-extrabold text-slate-900">{ticket.title}</span>
          </div>
          <div className="flex items-center gap-1.5 font-mono text-[11px]">
            <span className="rounded bg-slate-900 text-amber-300 px-2 py-0.5 font-extrabold ltr-num">
              P≈{ticket.combined_empirical_prob_pct}%
            </span>
            {ticket.breakeven_decimal_odds && (
              <span className="rounded bg-white border border-amber-300 text-amber-950 px-2 py-0.5 font-bold ltr-num">
                Fair Odds ≥ {ticket.breakeven_decimal_odds}x
              </span>
            )}
            <span className={`rounded px-2 py-0.5 font-extrabold ${outBadge}`}>
              {ticket.outcome === 'WIN'
                ? '✓ کمبو برنده'
                : ticket.outcome === 'LOSS'
                ? '✗ کمبو بازنده'
                : '⏳ PENDING'}
            </span>
          </div>
        </div>

        <div className="grid grid-cols-1 gap-1.5">
          {ticket.legs.map((leg, i) => (
            <div
              key={leg.game_id}
              onClick={() => onSelectTargetGame(targetDate, leg.game_id)}
              className="rounded-lg border border-amber-200/90 bg-white hover:bg-amber-50/50 px-2.5 py-1.5 flex flex-wrap items-center justify-between gap-2 text-xs cursor-pointer transition"
            >
              <div className="flex flex-wrap items-center gap-2">
                <span className="rounded bg-amber-400 text-slate-950 font-mono text-[10px] font-extrabold px-1.5 py-0.2">
                  پایه #{i + 1}
                </span>
                <span dir="ltr" className="font-mono font-extrabold text-slate-900">
                  {leg.matchup}
                </span>
                <span className="text-[11px] text-slate-500">{leg.arena_name}</span>
                {leg.dual_3of3_lock && (
                  <span className="rounded bg-emerald-100 border border-emerald-300 text-emerald-900 px-1.5 py-0.2 text-[10px] font-extrabold">
                    ★ قفل ۳/۳ دوتایی
                  </span>
                )}
              </div>

              <div className="flex flex-wrap items-center gap-2 font-mono text-[11px]">
                <ResultBadge dir={leg.predicted_dir} />
                <span className="font-sans font-bold text-slate-800">{leg.predicted_label_fa}</span>
                <span className="rounded bg-amber-100 border border-amber-300 text-amber-950 px-1.5 py-0.2 font-extrabold">
                  {leg.vote_label} · {leg.confidence_pct}%
                </span>
                {leg.outcome !== 'PENDING' && leg.away_score !== null && leg.home_score !== null && (
                  <span
                    className={`font-extrabold ${
                      leg.outcome === 'WIN' ? 'text-emerald-700' : 'text-rose-600'
                    }`}
                    dir="ltr"
                  >
                    {leg.away_score}-{leg.home_score} ({leg.outcome})
                  </span>
                )}
              </div>
            </div>
          ))}
        </div>
      </div>
    );
  };

  const stepsSummaryPills = data ? (
    isEnsemble && ensMeta ? (
      <>
        <span className="rounded bg-indigo-50 border border-indigo-300 text-indigo-950 px-2 py-0.5 font-extrabold">
          {ensMeta.vote_badge} · {ensMeta.pool_mode === 'aligned' ? 'Aligned' : 'Union'}
        </span>
        <span className="rounded bg-slate-900 text-amber-300 px-2 py-0.5 font-mono font-extrabold ltr-num">
          {data.final_count} بازی همزاد یکتا ({data.up_count}U/{data.down_count}D)
        </span>
      </>
    ) : (
      <>
        <span className="rounded bg-emerald-50 border border-emerald-300 text-emerald-900 px-2 py-0.5 font-bold">
          {appliedStepsCount} از {data.steps.length} پله اعمال شد
        </span>
        <span className="rounded bg-slate-900 text-amber-300 px-2 py-0.5 font-mono font-extrabold ltr-num">
          {data.final_count} بازی همزاد ({data.up_count}U/{data.down_count}D)
        </span>
      </>
    )
  ) : null;

  const twinsSummaryPills = data ? (
    <>
      <span className="rounded bg-sky-50 border border-sky-200 text-sky-900 px-2 py-0.5 font-mono font-bold ltr-num">
        N={data.final_count} ({data.up_count} UP / {data.down_count} DOWN)
      </span>
      <span
        dir="ltr"
        className={`rounded border px-2 py-0.5 font-mono font-bold ${
          data.predicted_dir === 'UP'
            ? 'bg-emerald-50 border-emerald-300 text-emerald-900'
            : 'bg-rose-50 border-rose-300 text-rose-800'
        }`}
      >
        {data.predicted_dir} {data.win_rate_pct}%
      </span>
    </>
  ) : null;

  return (
    <div className="flex flex-col gap-3">
      {/* Box 0: Nightly Signal Board & Combo Candidates (Replaces Kalshi Order Panel) */}
      <CollapsibleBox
        storageKey="tab2_nightly_signal_board"
        defaultExpanded={true}
        title={`🏀 تابلوی سیگنال‌های شب NBA (${targetDate})، مقایسه FULL_NAME در برابر TRICODE و سبد پیشنهادی کمبوی ۳/۳ ★`}
        icon={<Trophy className="h-4 w-4 text-orange-600" />}
        summaryPills={
          nightlyBoard ? (
            <>
              <span className="rounded bg-slate-900 text-amber-300 px-2 py-0.5 font-mono font-extrabold ltr-num">
                {nightlyBoard.summary.total_games} بازی در شب
              </span>
              <span className="rounded bg-emerald-600 text-white px-2 py-0.5 font-mono font-extrabold ltr-num">
                ✅ FN خالص: {nightlyBoard.summary.fullname_actionable_count ?? nightlyBoard.summary.fullname_3of3_count ?? 0} | TRI خالص:{' '}
                {nightlyBoard.summary.tricode_actionable_count ?? nightlyBoard.summary.tricode_3of3_count ?? 0}
              </span>
              <span className="rounded bg-amber-100 border border-amber-300 text-amber-950 px-2 py-0.5 font-mono font-extrabold ltr-num">
                قفل دوتایی خالص ★: {nightlyBoard.summary.dual_actionable_count ?? nightlyBoard.summary.dual_3of3_lock_count ?? 0}
              </span>
              {((nightlyBoard.summary.fullname_no_trade_count ?? 0) > 0 ||
                (nightlyBoard.summary.tricode_no_trade_count ?? 0) > 0) && (
                <span className="rounded bg-rose-50 border border-rose-300 text-rose-900 px-2 py-0.5 font-mono font-bold ltr-num">
                  ⛔ NO_TRADE (FN:{nightlyBoard.summary.fullname_no_trade_count ?? 0} / TRI:{nightlyBoard.summary.tricode_no_trade_count ?? 0})
                </span>
              )}
            </>
          ) : null
        }
        headerRight={
          <button
            type="button"
            onClick={fetchNightlyBoard}
            disabled={loadingBoard}
            className="h-7 px-2.5 rounded-md border border-orange-200 bg-orange-50 hover:bg-orange-100 text-[11px] font-bold text-orange-950 flex items-center gap-1 disabled:opacity-50"
          >
            <RefreshCw className={`h-3 w-3 ${loadingBoard ? 'animate-spin' : ''}`} />
            <span>بروزرسانی تابلوی شب</span>
          </button>
        }
        bodyClassName="p-3.5 border-t border-slate-200/80 space-y-3"
      >
        {/* R1234 + 5 Operational Kalshi Tiers + Live 5-Min Pre-Game Lineup & Injury Monitor */}
        <LiveInjuryMonitorStatusBar
          monitor={
            nightlyBoard?.live_injury_monitor ||
            nightlyBoard?.kalshi_operational_view?.live_injury_monitor
          }
          kalshiFeed={
            nightlyBoard?.kalshi_live_feed ||
            nightlyBoard?.kalshi_operational_view?.kalshi_live_feed
          }
          isRefreshing={refreshingInjuries}
          onManualRefresh={handleManualRefreshInjuries}
          onAutoCountdownElapsed={fetchNightlyBoard}
        />

        {nightlyBoard?.kalshi_operational_view && (
          <div className="space-y-2.5 pb-2 border-b border-slate-200">
            <SyncFreshnessBanner
              datasetMode={timeframe}
              syncFreshness={nightlyBoard.kalshi_operational_view.sync_freshness}
              onSyncSheets={onSyncSheets}
              isSyncingSheets={isSyncingSheets}
            />
            <SlateOperationalFourCards
              baskets={nightlyBoard.kalshi_operational_view.slate_operational_baskets}
              onSelectGame={(dt, gid) => onSelectTargetGame(dt, gid)}
            />
            <ActionTiersHistoricalScorecard
              datasetMode={timeframe}
              trainSummary={nightlyBoard.kalshi_operational_view.action_tiers_historical?.train_2022_26}
              oosSummary={nightlyBoard.kalshi_operational_view.action_tiers_historical?.season_2026_27}
              tierUGuard={nightlyBoard.kalshi_operational_view.tier_u_train_guard}
            />
          </div>
        )}

        {/* Highlighted Suggested Nightly Combo Baskets from Actionable 3/3 Games */}
        <div className="space-y-2">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-1.5 text-xs font-extrabold text-slate-900">
              <Sparkles className="h-4 w-4 text-amber-500" />
              <span>
                سبد پیشنهادی کمبوی شب منحصراً از سیگنال‌های خالص قابل معامله (Actionable ۳/۳ ★ بدون وتوی قدرت فصل):
              </span>
            </div>

            <div className="inline-flex rounded-lg border border-slate-300 bg-slate-100 p-0.5 text-[11px]">
              {(
                [
                  [
                    'FULL_NAME',
                    `🏀 کمبوی خالص FULL_NAME (${
                      nightlyBoard?.combo_baskets?.FULL_NAME?.candidates_3of3?.length ??
                      nightlyBoard?.summary.fullname_actionable_count ??
                      0
                    })`,
                  ],
                  [
                    'TRICODE',
                    `🔤 کمبوی خالص TRICODE (${
                      nightlyBoard?.combo_baskets?.TRICODE?.candidates_3of3?.length ??
                      nightlyBoard?.summary.tricode_actionable_count ??
                      0
                    })`,
                  ],
                  [
                    'DUAL_3OF3',
                    `★ کمبوی خالص قفل دوتایی (${
                      nightlyBoard?.combo_baskets?.DUAL_3OF3?.candidates_3of3?.length ??
                      nightlyBoard?.summary.dual_actionable_count ??
                      0
                    })`,
                  ],
                ] as const
              ).map(([modeKey, label]) => (
                <button
                  key={modeKey}
                  type="button"
                  data-testid={`combo-mode-pill-${modeKey}`}
                  onClick={() => setSelectedComboMode(modeKey)}
                  className={`px-2.5 py-1 rounded-md font-extrabold transition ${
                    selectedComboMode === modeKey
                      ? 'bg-slate-900 text-amber-300 shadow-2xs'
                      : 'text-slate-600 hover:text-slate-950'
                  }`}
                >
                  {label}
                </button>
              ))}
            </div>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-2.5">
            {renderComboTicketCard(
              activeBasket?.combo_2leg || null,
              `کمبوی ۲تایی پیشنهادی شب (${selectedComboMode})`
            )}
            {renderComboTicketCard(
              activeBasket?.combo_3leg || null,
              `کمبوی ۳تایی پیشنهادی شب (${selectedComboMode})`
            )}
          </div>
        </div>

        {/* All Games of Selected Date Side-by-Side Table */}
        <div
          className="rounded-xl border border-slate-200 overflow-x-auto"
          data-testid="nightly-games-board-table"
        >
          <table className="w-full text-xs text-right" dir="rtl">
            <thead className="bg-slate-100 border-b border-slate-200 text-slate-700 font-extrabold text-[11px]">
              <tr>
                <th className="px-2.5 py-2">ساعت شروع</th>
                <th className="px-2.5 py-2">مسابقه، رکورد فصل و مصدومان زنده / گیت کمبو</th>
                <th className="px-2.5 py-2">استادیوم میزبان و افق (ASC/MC)</th>
                <th className="px-2.5 py-2 text-center bg-orange-50/80 text-orange-950">
                  نام کامل FULL_NAME (رأی · گیت NO_TRADE)
                </th>
                <th className="px-2.5 py-2 text-center bg-indigo-50/80 text-indigo-950">
                  کد ۳حرفی TRICODE (رأی · گیت NO_TRADE)
                </th>
                <th className="px-2.5 py-2 text-center">مقایسه دو حالت</th>
                <th className="px-2.5 py-2 text-center">نتیجه رسمی NBA</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {(nightlyBoard?.games || []).length === 0 ? (
                <tr>
                  <td colSpan={7} className="py-6 text-center text-slate-400">
                    هیچ مسابقه‌ای در تاریخ {targetDate} یافت نشد.
                  </td>
                </tr>
              ) : (
                (nightlyBoard?.games || []).map((g) => {
                  const isSelected = g.game_id === effectiveSelectedGameId;
                  const fn = g.full_name;
                  const tr = g.tricode;
                  const pg = g.pregame;
                  return (
                    <tr
                      key={g.game_id}
                      data-testid={`nightly-game-row-${g.game_id}`}
                      onClick={() => onSelectTargetGame(g.date, g.game_id)}
                      className={`cursor-pointer transition-colors ${
                        g.dual_actionable || g.dual_3of3_lock
                          ? isSelected
                            ? 'bg-amber-100/90 ring-1 ring-inset ring-amber-400'
                            : 'bg-amber-50/55 hover:bg-amber-100/60'
                          : isSelected
                          ? 'bg-sky-50/90 ring-1 ring-inset ring-sky-400'
                          : 'bg-white hover:bg-slate-50'
                      }`}
                    >
                      <td className="px-2.5 py-2 font-mono text-[11px] whitespace-nowrap" dir="ltr">
                        <div className="font-bold text-slate-900">{g.start_time_et || '—'}</div>
                        <div className="text-[10px] text-slate-500">
                          {g.start_time_local ? `Local ${g.start_time_local}` : g.arena_tz}
                        </div>
                      </td>

                      <td className="px-2.5 py-2">
                        <div className="flex flex-wrap items-center gap-1.5" dir="ltr">
                          {isSelected && (
                            <span className="rounded bg-slate-900 text-amber-300 px-1.5 py-0.2 text-[10px] font-mono font-extrabold">
                              ★ فعال
                            </span>
                          )}
                          <span className="font-mono text-xs font-extrabold text-slate-900">
                            {g.matchup}
                          </span>
                          {g.live_injury?.combo_safety_gate &&
                            renderComboSafetyGateBadge(g.live_injury.combo_safety_gate, true)}
                        </div>
                        <div className="text-[10px] text-slate-500" dir="ltr">
                          {g.away_full_name} @ {g.home_full_name}
                        </div>
                        {pg && (
                          <div className="font-mono text-[10px] text-slate-700 mt-0.5" dir="ltr">
                            Rec: {g.away_tricode} {pg.away_record} @ {g.home_tricode} {pg.home_record}
                            {pg.win_pct_diff !== null
                              ? ` (Δ${pg.win_pct_diff >= 0 ? '+' : ''}${pg.win_pct_diff.toFixed(1)}%)`
                              : ''}
                          </div>
                        )}
                        {renderGamePlayerStatusChips(g.live_injury, 3)}
                      </td>

                      <td className="px-2.5 py-2 whitespace-nowrap">
                        <div className="flex items-center gap-1 text-[11px] font-semibold text-slate-800">
                          <MapPin className="h-3 w-3 text-orange-600 shrink-0" />
                          <span>{g.arena_name}</span>
                        </div>
                        <div className="font-mono text-[10px] text-cyan-800" dir="ltr">
                          ASC {g.asc_deg.toFixed(1)}° · MC {g.mc_deg.toFixed(1)}° ({g.arena_tz})
                        </div>
                      </td>

                      {/* FULL_NAME Mode Evaluation */}
                      <td className="px-2.5 py-2 text-center bg-orange-50/35 whitespace-nowrap">
                        {fn ? (
                          <div className="inline-flex flex-col items-center gap-0.5">
                            <div className="inline-flex items-center gap-1">
                              <ResultBadge dir={fn.predicted_dir} />
                              <span className="font-bold text-slate-900">
                                {fn.predicted_team_tricode}
                              </span>
                              <span
                                className={`rounded px-1.5 py-0.2 font-mono text-[10px] font-extrabold ${
                                  fn.is_3of3
                                    ? 'bg-amber-300 text-slate-950'
                                    : 'bg-slate-200 text-slate-700'
                                }`}
                              >
                                {fn.is_3of3 ? '3/3 ★' : '2/3'}
                              </span>
                              <span dir="ltr" className="font-mono text-[11px] font-bold text-slate-700">
                                {fn.confidence_pct}%
                              </span>
                            </div>
                            {fn.signal_gate && (
                              <span
                                className={`rounded px-1.5 py-0.2 text-[10px] font-extrabold ${
                                  fn.signal_gate.is_actionable
                                    ? 'bg-emerald-100 border border-emerald-400 text-emerald-900'
                                    : fn.signal_gate.is_mismatch_veto
                                    ? 'bg-rose-100 border border-rose-400 text-rose-900'
                                    : 'bg-slate-100 border border-slate-300 text-slate-600'
                                }`}
                              >
                                {fn.signal_gate.is_actionable
                                  ? '✅ سیگنال خالص'
                                  : fn.signal_gate.is_mismatch_veto
                                  ? '⛔ MISMATCH_VETO'
                                  : '⏸️ NO_TRADE'}
                              </span>
                            )}
                            <div dir="ltr" className="font-mono text-[10px] text-orange-900">
                              DEG: {fn.deg1}° / {fn.deg2}° / {fn.deg3}°
                            </div>
                          </div>
                        ) : (
                          '—'
                        )}
                      </td>

                      {/* TRICODE Mode Evaluation */}
                      <td className="px-2.5 py-2 text-center bg-indigo-50/35 whitespace-nowrap">
                        {tr ? (
                          <div className="inline-flex flex-col items-center gap-0.5">
                            <div className="inline-flex items-center gap-1">
                              <ResultBadge dir={tr.predicted_dir} />
                              <span className="font-bold text-slate-900">
                                {tr.predicted_team_tricode}
                              </span>
                              <span
                                className={`rounded px-1.5 py-0.2 font-mono text-[10px] font-extrabold ${
                                  tr.is_3of3
                                    ? 'bg-indigo-600 text-white'
                                    : 'bg-slate-200 text-slate-700'
                                }`}
                              >
                                {tr.is_3of3 ? '3/3 ★' : '2/3'}
                              </span>
                              <span dir="ltr" className="font-mono text-[11px] font-bold text-slate-700">
                                {tr.confidence_pct}%
                              </span>
                            </div>
                            {tr.signal_gate && (
                              <span
                                className={`rounded px-1.5 py-0.2 text-[10px] font-extrabold ${
                                  tr.signal_gate.is_actionable
                                    ? 'bg-emerald-100 border border-emerald-400 text-emerald-900'
                                    : tr.signal_gate.is_mismatch_veto
                                    ? 'bg-rose-100 border border-rose-400 text-rose-900'
                                    : 'bg-slate-100 border border-slate-300 text-slate-600'
                                }`}
                              >
                                {tr.signal_gate.is_actionable
                                  ? '✅ سیگنال خالص'
                                  : tr.signal_gate.is_mismatch_veto
                                  ? '⛔ MISMATCH_VETO'
                                  : '⏸️ NO_TRADE'}
                              </span>
                            )}
                            <div dir="ltr" className="font-mono text-[10px] text-indigo-900">
                              DEG: {tr.deg1}° / {tr.deg2}° / {tr.deg3}°
                            </div>
                          </div>
                        ) : (
                          '—'
                        )}
                      </td>

                      {/* Cross-Mode Consensus */}
                      <td className="px-2.5 py-2 text-center whitespace-nowrap">
                        {g.dual_actionable ? (
                          <span className="inline-flex items-center gap-1 rounded-full bg-emerald-600 text-white px-2.5 py-0.5 text-[10px] font-extrabold shadow-2xs">
                            ★ قفل خالص دوتایی
                          </span>
                        ) : g.dual_3of3_lock ? (
                          <span className="inline-flex items-center gap-1 rounded-full bg-amber-300 text-slate-950 px-2.5 py-0.5 text-[10px] font-extrabold">
                            ★ ۳/۳ دوتایی (فیلتر گیت)
                          </span>
                        ) : g.modes_agree ? (
                          <span className="inline-flex items-center gap-1 rounded bg-emerald-50 border border-emerald-300 text-emerald-900 px-2 py-0.5 text-[10px] font-bold">
                            ✓ هم‌جهت
                          </span>
                        ) : (
                          <span className="inline-flex items-center gap-1 rounded bg-amber-50 border border-amber-300 text-amber-900 px-2 py-0.5 text-[10px] font-bold">
                            ⚡ اختلاف دو حالت
                          </span>
                        )}
                      </td>

                      {/* Actual NBA Final Score & Verdict */}
                      <td className="px-2.5 py-2 text-center whitespace-nowrap">
                        {g.actual_dir === 'UP' || g.actual_dir === 'DOWN' ? (
                          <div className="inline-flex flex-col items-center gap-0.5">
                            <div dir="ltr" className="font-mono font-extrabold text-slate-900">
                              {g.away_tricode} {g.away_score} - {g.home_score} {g.home_tricode}
                            </div>
                            <div className="inline-flex items-center gap-1 text-[10px] font-mono font-extrabold">
                              <span
                                className={
                                  fn?.outcome === 'WIN' ? 'text-emerald-700' : 'text-rose-600'
                                }
                              >
                                FN:{fn?.outcome}
                              </span>
                              <span className="text-slate-300">|</span>
                              <span
                                className={
                                  tr?.outcome === 'WIN' ? 'text-emerald-700' : 'text-rose-600'
                                }
                              >
                                TRI:{tr?.outcome}
                              </span>
                            </div>
                          </div>
                        ) : (
                          <span className="rounded bg-sky-100 text-sky-900 border border-sky-300 px-2 py-0.5 font-mono text-[10px] font-bold">
                            PENDING ⏳
                          </span>
                        )}
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      </CollapsibleBox>

      {/* Selected Single-Game Auto-Narrowing Summary Strip */}
      <div className="flex flex-wrap items-center justify-between gap-3 p-3.5 bg-white border border-slate-200 rounded-xl shadow-xs text-xs">
        <div className="flex flex-wrap items-center gap-2">
          {isEnsemble ? (
            <GitMerge className="h-4 w-4 text-indigo-700 shrink-0" />
          ) : (
            <Zap className="h-4 w-4 text-orange-700 shrink-0" />
          )}
          <span className="text-slate-500 font-medium">کالبدشکافی مسابقه هدف ({timeframe}):</span>
          <span dir="ltr" className="font-mono font-extrabold text-slate-900">
            {data?.target_row?.matchup || '—'}
          </span>
          <span
            className={`font-mono font-extrabold px-2 py-0.5 rounded text-[11px] border ${
              isEnsemble
                ? 'bg-indigo-100 text-indigo-950 border-indigo-300'
                : 'bg-orange-50 text-orange-950 border-orange-300'
            }`}
          >
            {data?.method_badge || 'NBA-REF3-ALIGNED'}
          </span>

          <span className="inline-flex items-center gap-1 rounded bg-emerald-50 border border-emerald-200 px-2 py-0.5 text-[11px] font-bold text-emerald-900">
            <ShieldCheck className="h-3 w-3 text-emerald-600" />
            <span>Game_Date_ET &lt; {data?.target_date}</span>
          </span>

          <span className="text-slate-300">|</span>
          <span dir="ltr" className="font-mono text-emerald-700 font-extrabold">
            UP (Home) {data?.up_count ?? 0} (Δ +{(data?.avg_up ?? 0).toFixed(1)})
          </span>
          <span className="text-slate-300">/</span>
          <span dir="ltr" className="font-mono text-rose-600 font-extrabold">
            DOWN (Away) {data?.down_count ?? 0} (Δ {(data?.avg_down ?? 0).toFixed(1)})
          </span>
          <span className="text-slate-300">|</span>
          <span className="text-slate-800 font-bold">
            <b className="font-mono">{data?.final_count ?? 0}</b> بازی همزاد یکتا
          </span>

          {data && (
            <>
              <span className="text-slate-300">|</span>
              <ResultBadge dir={data.predicted_dir} showTeamRole />
              <span dir="ltr" className="font-mono font-bold text-slate-700">
                ({data.win_rate_pct}%)
              </span>
              {data.signal_gate && (
                <span
                  data-testid="tab2-target-gate-badge"
                  className={`rounded border px-2 py-0.5 text-[11px] font-extrabold ${
                    data.signal_gate.is_actionable
                      ? 'bg-emerald-100 border-emerald-400 text-emerald-950'
                      : data.signal_gate.is_mismatch_veto
                      ? 'bg-rose-100 border-rose-400 text-rose-950'
                      : 'bg-amber-100 border-amber-300 text-amber-950'
                  }`}
                >
                  {data.signal_gate.badge_fa}
                </span>
              )}
            </>
          )}
        </div>

        <button
          type="button"
          disabled={isEnsemble}
          onClick={onCopyToManualFilters}
          className="h-8 px-3 rounded-md bg-orange-600 hover:bg-orange-700 text-white text-xs font-bold flex items-center gap-1.5 shadow-2xs disabled:opacity-40 disabled:cursor-not-allowed"
        >
          <CopyCheck className="h-3.5 w-3.5" />
          <span>انتقال پله‌ها به فیلتر دستی AutoFilter</span>
        </button>
      </div>

      {data?.tie_broken_by && (
        <div className="rounded-lg border border-amber-300 bg-amber-50 px-3.5 py-2 text-xs text-amber-950 flex items-center gap-2">
          <Scale className="h-4 w-4 text-amber-700 shrink-0" />
          <span>
            <b>گره‌گشایی قطعی در زیرمجموعه بازی‌های همزاد:</b> {data.tie_broken_by} ➔ سیگنال نهایی:{' '}
            <b className="font-mono">{data.predicted_dir}</b>
          </span>
        </div>
      )}

      {/* Box 1: Progressive Narrowing Trace Table OR Ensemble Member Status Table */}
      <CollapsibleBox
        storageKey="tab2_narrowing_steps"
        title={
          isEnsemble && ensMeta
            ? `۱. وضعیت اجرای Read-Only اعضای فرمول توافقی روی ${data?.target_row?.matchup || 'مسابقه هدف'} (${ensMeta.name})`
            : `۱. مراحل باریک‌سازی پله‌به‌پله تک‌بازی (حداقل نمونه مجاز: ${data?.min_samples ?? 5} بازی)`
        }
        icon={
          isEnsemble ? (
            <GitMerge className="h-3.5 w-3.5 text-indigo-700" />
          ) : (
            <ListFilter className="h-3.5 w-3.5 text-orange-700" />
          )
        }
        summaryPills={stepsSummaryPills}
        headerRight={
          <span className="font-mono text-[11px] text-slate-400">{data?.query_ms ?? 0} ms</span>
        }
        bodyClassName="p-0 border-t border-slate-200"
      >
        {isEnsemble && ensMeta ? (
          <div className="overflow-x-auto" data-testid="tab2-ensemble-members-table">
            <table className="w-full text-xs" dir="rtl">
              <thead className="bg-slate-100 border-b border-slate-200 text-slate-600 font-bold">
                <tr>
                  <th className="px-3 py-2 text-right w-14">#</th>
                  <th className="px-3 py-2 text-right">فرمول عضو (Read-Only)</th>
                  <th className="px-3 py-2 text-right">خلاصه پله‌های اعمال‌شده عضو</th>
                  <th className="px-3 py-2 text-center w-28">تنظیمات عضو</th>
                  <th className="px-3 py-2 text-center w-36">رأی و خلوص عضو</th>
                  <th className="px-3 py-2 text-center w-32">همزادهای عضو</th>
                  <th className="px-3 py-2 text-center w-48">وضعیت در استخر نهایی</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {ensMeta.members.map((m) => {
                  const included = m.pool_status === 'INCLUDED';
                  return (
                    <tr
                      key={m.chain_id}
                      data-testid={`tab2-ensemble-member-row-${m.chain_id}`}
                      className={
                        included ? 'bg-white hover:bg-slate-50' : 'bg-rose-50/35 text-slate-500'
                      }
                    >
                      <td className="px-3 py-2 font-mono font-bold text-slate-600">
                        M{m.member_index}
                      </td>
                      <td className="px-3 py-2">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <span className="font-extrabold text-slate-900">{m.short_label}</span>
                          <span className="rounded bg-slate-900 text-amber-300 px-1.5 py-0.2 font-mono text-[10px] font-bold">
                            {m.method_badge}
                          </span>
                          {onSelectChainId && (
                            <button
                              type="button"
                              onClick={() => onSelectChainId(m.chain_id)}
                              className="px-1.5 py-0.2 rounded border border-sky-300 bg-sky-50 hover:bg-sky-100 text-sky-900 text-[10px] font-bold inline-flex items-center gap-0.5"
                            >
                              <span>پرش</span>
                              <ArrowUpLeft className="h-2.5 w-2.5" />
                            </button>
                          )}
                        </div>
                        <div className="text-[11px] text-slate-500 mt-0.5">{m.name}</div>
                      </td>
                      <td className="px-3 py-2 font-mono text-[11px] text-sky-900" dir="ltr">
                        {m.applied_preview}
                      </td>
                      <td
                        className="px-3 py-2 text-center font-mono text-[11px] text-slate-600"
                        dir="ltr"
                      >
                        min={m.min_samples} · {m.order_mode}
                      </td>
                      <td className="px-3 py-2 text-center">
                        <div className="inline-flex items-center gap-1.5">
                          <ResultBadge dir={m.predicted_dir} />
                          <span dir="ltr" className="font-mono font-extrabold text-slate-900">
                            {m.confidence_pct.toFixed(1)}%
                          </span>
                        </div>
                      </td>
                      <td
                        className="px-3 py-2 text-center font-mono font-bold text-slate-800"
                        dir="ltr"
                      >
                        {m.final_count} ({m.up_count}U/{m.down_count}D)
                      </td>
                      <td className="px-3 py-2 text-center font-bold">
                        {included ? (
                          <span
                            data-testid="member-status-included"
                            className={`inline-flex items-center gap-1 px-2 py-0.5 rounded border text-[11px] font-extrabold ${
                              m.is_aligned
                                ? 'bg-emerald-50 text-emerald-800 border-emerald-300'
                                : 'bg-amber-50 text-amber-900 border-amber-300'
                            }`}
                          >
                            <CheckCircle2 className="h-3 w-3" />
                            <span>
                              {m.is_aligned ? 'INCLUDED (هم‌سو)' : 'INCLUDED (اقلیت در Union)'}
                            </span>
                          </span>
                        ) : (
                          <span
                            data-testid="member-status-excluded"
                            className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-rose-50 text-rose-800 border border-rose-300 text-[11px] font-extrabold"
                          >
                            <XCircle className="h-3 w-3" />
                            <span>EXCLUDED_MINORITY</span>
                          </span>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-xs" dir="rtl">
              <thead className="bg-slate-100 border-b border-slate-200 text-slate-600 font-bold">
                <tr>
                  <th className="px-3 py-2 text-right w-16">مرحله</th>
                  <th className="px-3 py-2 text-right">ستون اولویت</th>
                  <th className="px-3 py-2 text-right">مقدار مسابقه هدف / بازه مقید به اکسل</th>
                  <th className="px-3 py-2 text-center w-24">بازی قبل</th>
                  <th className="px-3 py-2 text-center w-28">بازی بعد</th>
                  <th className="px-3 py-2 text-center w-40">وضعیت اعمال</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {(data?.steps || []).map((st) => {
                  const applied = st.status === 'APPLIED';
                  return (
                    <tr
                      key={st.step}
                      className={
                        applied ? 'bg-white hover:bg-slate-50' : 'bg-slate-50/60 text-slate-400'
                      }
                    >
                      <td className="px-3 py-2 font-mono font-bold text-slate-600">#{st.step}</td>
                      <td className="px-3 py-2">
                        <span dir="ltr" className="font-mono font-bold text-slate-900">
                          <span className="text-orange-700 mr-1">{st.excel_letter}:</span>
                          {st.name}
                        </span>
                        <span className="text-[11px] text-slate-500 mr-2">
                          ({st.persian_label})
                        </span>
                      </td>
                      <td className="px-3 py-2 font-mono font-bold text-sky-800" dir="ltr">
                        {st.applied_value}
                      </td>
                      <td className="px-3 py-2 text-center font-mono text-slate-600">
                        {st.before_count.toLocaleString()}
                      </td>
                      <td
                        className={`px-3 py-2 text-center font-mono font-extrabold ${
                          applied ? 'text-emerald-700' : 'text-amber-600'
                        }`}
                      >
                        {applied
                          ? st.after_count.toLocaleString()
                          : `${st.after_count.toLocaleString()} (خام: ${st.raw_candidate_count})`}
                      </td>
                      <td className="px-3 py-2 text-center font-bold">
                        {applied ? (
                          <span className="px-2 py-0.5 rounded bg-emerald-50 text-emerald-700 border border-emerald-200 text-[11px]">
                            {st.status_label}
                          </span>
                        ) : (
                          <span className="px-2 py-0.5 rounded bg-amber-50 text-amber-800 border border-amber-200 text-[11px]">
                            {st.status_label}
                          </span>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </CollapsibleBox>

      {/* Box 2: Surviving Leak-Free Historical Twin NBA Games (`Game_Date_ET < Target`) */}
      <CollapsibleBox
        storageKey="tab2_final_twins"
        title={
          <>
            ۲. استخر یکتای بازی‌های همزاد تاریخی بدون نشت داده (
            <span className="font-mono">{data?.final_count ?? 0}</span> بازی واقعی NBA قبل از{' '}
            <span className="font-mono">{data?.target_date}</span>)
          </>
        }
        icon={<Layers className="h-3.5 w-3.5 text-emerald-700" />}
        summaryPills={twinsSummaryPills}
        bodyClassName="p-0 border-t border-slate-200"
      >
        <div className="overflow-x-auto">
          <table className="w-full text-xs text-right" dir="rtl">
            <thead className="bg-slate-100 border-b border-slate-200 text-slate-600 font-mono text-[10px] font-bold uppercase">
              <tr>
                <th className="px-2.5 py-2 text-center w-12">#</th>
                <th className="px-2.5 py-2 text-right">DATE</th>
                <th className="px-2.5 py-2 text-right">MATCHUP</th>
                {isEnsemble && (
                  <th className="px-2.5 py-2 text-center bg-indigo-50 text-indigo-950">
                    OVERLAP
                  </th>
                )}
                <th className="px-2.5 py-2 text-right">DAY</th>
                <th className="px-2.5 py-2 text-center">SCORE (A-H)</th>
                <th className="px-2.5 py-2 text-center">MARGIN</th>
                <th className="px-2.5 py-2 text-center">TOTAL PTS</th>
                <th className="px-2.5 py-2 text-center">RESULT</th>
                <th className="px-2 py-2 text-center">PRIM-1..4</th>
                <th className="px-2 py-2 text-center">FINAL-1..4</th>
                <th className="px-2.5 py-2 text-center">GEO-FIG</th>
                <th className="px-2.5 py-2 text-center">BCD</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {(data?.final_rows || []).map((row) => {
                const ovCount = row.overlap_count ?? 1;
                const incTotal = ensMeta?.included_members_count ?? ensMeta?.total_members ?? 1;
                const away = row.away_score ?? row.open_price;
                const home = row.home_score ?? row.close_price;

                return (
                  <tr key={row.game_id || row.row_order} className="hover:bg-orange-50/40">
                    <td className="px-2.5 py-2 text-center text-slate-400 font-mono">
                      {row.row_order}
                    </td>
                    <td className="px-2.5 py-2 font-mono font-bold text-slate-800 whitespace-nowrap">
                      <button
                        type="button"
                        onClick={() => onSelectTargetGame(row.date, row.game_id)}
                        className="hover:text-orange-700 hover:underline"
                      >
                        {row.date}
                      </button>
                    </td>
                    <td
                      dir="ltr"
                      className="px-2.5 py-2 font-mono font-extrabold text-slate-900 whitespace-nowrap"
                    >
                      <button
                        type="button"
                        onClick={() => onSelectTargetGame(row.date, row.game_id)}
                        className="hover:text-orange-700 hover:underline"
                      >
                        {row.matchup || '—'}
                      </button>
                    </td>
                    {isEnsemble && (
                      <td className="px-2.5 py-2 text-center bg-indigo-50/40 whitespace-nowrap">
                        <span
                          data-testid="twin-overlap-badge"
                          title={(row.matched_members || []).join(' + ')}
                          className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full border font-mono text-[10px] font-extrabold ${
                            ovCount >= 3
                              ? 'bg-emerald-100 border-emerald-400 text-emerald-950'
                              : ovCount === 2
                              ? 'bg-indigo-100 border-indigo-300 text-indigo-950'
                              : 'bg-white border-slate-300 text-slate-700'
                          }`}
                        >
                          Overlap {ovCount}/{incTotal}
                        </span>
                      </td>
                    )}
                    <td className="px-2.5 py-2 font-mono text-[11px] text-slate-500 whitespace-nowrap">
                      {row.day}
                    </td>
                    <td
                      dir="ltr"
                      className="px-2.5 py-2 text-center font-mono font-bold text-slate-800 whitespace-nowrap"
                    >
                      {away !== null && home !== null
                        ? `${formatPrice(away)} - ${formatPrice(home)}`
                        : '—'}
                    </td>
                    <td
                      dir="ltr"
                      className={`px-2.5 py-2 text-center font-mono font-bold whitespace-nowrap ${
                        (row.price_change || 0) >= 0 ? 'text-emerald-700' : 'text-rose-600'
                      }`}
                    >
                      {row.price_change !== null
                        ? `${row.price_change >= 0 ? '+' : ''}${Math.round(row.price_change)}`
                        : '—'}
                    </td>
                    <td
                      dir="ltr"
                      className="px-2.5 py-2 text-center font-mono font-semibold text-slate-700 whitespace-nowrap"
                    >
                      {row.return_pct !== null ? Math.round(row.return_pct) : '—'}
                    </td>
                    <td className="px-2.5 py-2 text-center">
                      <ResultBadge dir={row.actual_dir} />
                    </td>
                    <td className="px-2 py-2 text-center whitespace-nowrap">
                      {row.prim.map((v, idx) => (
                        <span key={`ap-${idx}`} className="inline-block mx-0.5">
                          <ElementCell value={v} />
                        </span>
                      ))}
                    </td>
                    <td className="px-2 py-2 text-center whitespace-nowrap">
                      {row.final.map((v, idx) => (
                        <span key={`af-${idx}`} className="inline-block mx-0.5">
                          <ElementCell value={v} />
                        </span>
                      ))}
                    </td>
                    <td className="px-2.5 py-2 text-center font-mono font-bold tracking-widest text-violet-700">
                      {row.geo_fig || '—'}
                    </td>
                    <td
                      dir="ltr"
                      className="px-2.5 py-2 text-center font-mono font-bold text-sky-800"
                    >
                      {row.cells?.BCD_Phase || '—'}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </CollapsibleBox>
    </div>
  );
};
