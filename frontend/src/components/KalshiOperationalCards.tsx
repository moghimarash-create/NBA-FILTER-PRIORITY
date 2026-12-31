import React, { useEffect, useState } from 'react';
import {
  Activity,
  AlertTriangle,
  Award,
  Ban,
  CheckCircle2,
  Clock,
  Flame,
  Layers,
  Lock,
  Radio,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  Zap,
} from 'lucide-react';
import {
  ActionTierKey,
  ActionTierWindowSummary,
  ComboLegRole,
  ComboSafetyGateInfo,
  DatasetMode,
  GameActionTierInfo,
  GameDecisionCard,
  GameLiveInjuryOverlay,
  KalshiLiveFeedHeader,
  LiveInjuryMonitorHeader,
  LiveInjuryPlayerChip,
  SlateOperationalBaskets,
  SyncFreshnessMeta,
  TierUTrainGuardSummary,
} from '../types';

export const ACTION_TIER_KEYS_ORDER: readonly ActionTierKey[] = [
  'COMBO_CORE',
  'COMBO_PLUS',
  'TIER_H',
  'TIER_U',
  'TIER_X',
];

export function formatSyncTimestamp(iso?: string | null): string {
  if (!iso) return 'ثبت نشده (نیاز به همگام‌سازی شیت)';
  try {
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return iso;
    return `${iso.slice(0, 19).replace('T', ' ')} UTC`;
  } catch {
    return iso;
  }
}

export function renderComboRoleBadge(role?: ComboLegRole | string | null) {
  if (!role) return null;
  if (role === 'ANCHOR_H') {
    return (
      <span
        data-testid="combo-role-anchor-h"
        className="inline-flex items-center gap-0.5 rounded bg-violet-700 text-white font-mono text-[10px] font-extrabold px-1.5 py-0.5 shadow-2xs whitespace-nowrap"
      >
        <span>ANCHOR_H ★</span>
      </span>
    );
  }
  if (role === 'VALUE_PLUS') {
    return (
      <span
        data-testid="combo-role-value-plus"
        className="inline-flex items-center gap-0.5 rounded bg-indigo-600 text-amber-200 font-mono text-[10px] font-extrabold px-1.5 py-0.5 shadow-2xs whitespace-nowrap"
      >
        <span>VALUE_PLUS ★</span>
      </span>
    );
  }
  if (role === 'COMBO_CORE') {
    return (
      <span className="inline-flex items-center gap-0.5 rounded bg-emerald-600 text-white font-mono text-[10px] font-extrabold px-1.5 py-0.5 whitespace-nowrap">
        <span>CORE ★</span>
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-0.5 rounded bg-sky-100 border border-sky-300 text-sky-950 font-mono text-[10px] font-extrabold px-1.5 py-0.5 whitespace-nowrap">
      <span>PLUS</span>
    </span>
  );
}

export function renderKalshiMarketStrip(g: GameDecisionCard, compact = false) {
  if (g.actual_dir !== 'PENDING') return null;
  const km = g.kalshi_market;
  const baseFair = g.fair_cents;
  const adjFair = g.fair_adj_cents ?? baseFair;
  const hasInjAdj = Boolean(g.has_injury_adjustment && adjFair !== baseFair);
  const logitDelta = g.injury_logit_delta_selected ?? 0;
  const liveCents = km?.available ? km.kalshi_live_cents : null;
  const edgeCents = km?.available ? km.edge_cents : null;
  const isVeto = Boolean(km?.market_sanity_veto);

  return (
    <div
      data-testid={`kalshi-market-strip-${g.game_id}`}
      className="flex flex-wrap items-center gap-1 font-mono text-[10px] ltr-num"
      dir="ltr"
    >
      <span className="rounded bg-slate-100 border border-slate-300 text-slate-800 px-1.5 py-0.2 font-bold">
        Fair: {baseFair}¢
      </span>
      <span
        title={
          g.has_injury_adjustment
            ? `Injury-Adjusted Fair ¢ (ΔLogit: ${logitDelta >= 0 ? '+' : ''}${logitDelta.toFixed(2)})`
            : 'Injury-Adjusted Fair ¢ (بدون غایب تازه ستاره)'
        }
        className={`rounded border px-1.5 py-0.2 font-extrabold ${
          hasInjAdj
            ? logitDelta < 0
              ? 'bg-rose-50 border-rose-300 text-rose-900'
              : 'bg-emerald-50 border-emerald-300 text-emerald-900'
            : 'bg-amber-50 border-amber-200 text-amber-950'
        }`}
      >
        Adj: {adjFair}¢
        {g.has_injury_adjustment
          ? ` (${logitDelta >= 0 ? '+' : ''}${logitDelta.toFixed(2)}L)`
          : ''}
      </span>

      {liveCents !== null ? (
        <>
          <span className="rounded bg-slate-900 text-cyan-300 px-1.5 py-0.2 font-extrabold">
            Kalshi: {liveCents}¢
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
        !compact && (
          <span className="rounded bg-slate-100 border border-slate-200 text-slate-500 px-1.5 py-0.2">
            Kalshi: —
          </span>
        )
      )}

      {isVeto && (
        <span
          dir="rtl"
          data-testid={`market-sanity-veto-${g.game_id}`}
          title={km?.veto_reason_fa || 'Market Sanity Veto (>12¢ below Base Fair ¢)'}
          className="rounded bg-rose-600 text-white px-1.5 py-0.2 font-sans text-[10px] font-extrabold shadow-2xs"
        >
          {km?.veto_badge_fa || '⚠️ شکاف منفی بازار (>12¢)'}
        </span>
      )}
    </div>
  );
}

export function renderActionTierBadge(info?: GameActionTierInfo | null) {
  if (!info) return null;
  const key = info.action_tier_key;
  if (key === 'COMBO_CORE') {
    return (
      <span className="inline-flex items-center gap-1 rounded-md bg-emerald-600 text-white px-2 py-0.5 text-[11px] font-extrabold shadow-2xs whitespace-nowrap">
        <Award className="h-3 w-3" />
        <span>COMBO_CORE ★</span>
      </span>
    );
  }
  if (key === 'COMBO_PLUS') {
    return (
      <span className="inline-flex items-center gap-1 rounded-md bg-sky-100 border border-sky-300 text-sky-950 px-2 py-0.5 text-[11px] font-extrabold whitespace-nowrap">
        <Layers className="h-3 w-3 text-sky-700" />
        <span>COMBO_PLUS</span>
      </span>
    );
  }
  if (key === 'TIER_H') {
    return (
      <span className="inline-flex items-center gap-1 rounded-md bg-violet-100 border border-violet-300 text-violet-950 px-2 py-0.5 text-[11px] font-extrabold whitespace-nowrap">
        <ShieldAlert className="h-3 w-3 text-violet-700" />
        <span>TIER_H · غول فرم</span>
      </span>
    );
  }
  if (key === 'TIER_U') {
    return (
      <span className="inline-flex items-center gap-1 rounded-md bg-amber-400 text-slate-950 px-2 py-0.5 text-[11px] font-extrabold shadow-2xs whitespace-nowrap">
        <Zap className="h-3 w-3 text-amber-950" />
        <span>TIER_U ★ معکوس</span>
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1 rounded-md bg-slate-200 border border-slate-300 text-slate-700 px-2 py-0.5 text-[11px] font-bold whitespace-nowrap">
      <Ban className="h-3 w-3 text-slate-500" />
      <span>TIER_X · پرهیز</span>
    </span>
  );
}

export function renderComboSafetyGateBadge(
  gate?: ComboSafetyGateInfo | null,
  compact = false
) {
  if (!gate) return null;
  const st = gate.gate_status;
  if (st === 'STAR_OUT_ALERT') {
    const stars = gate.selected_team_fresh_star_outs.join(', ');
    return (
      <div
        data-testid="combo-safety-gate-star-out"
        title={gate.reason_fa}
        className="inline-flex flex-col items-start gap-0.5"
      >
        <span className="inline-flex items-center gap-1 rounded-md bg-rose-600 text-white px-2 py-0.5 text-[10px] font-extrabold shadow-2xs whitespace-nowrap">
          <AlertTriangle className="h-3 w-3 shrink-0" />
          <span>
            STAR_OUT_ALERT · غیبت تازه ستاره ({gate.selected_team_tricode}
            {stars ? `: ${stars}` : ''})
          </span>
        </span>
        {!compact && (
          <span className="text-[10px] font-extrabold text-rose-800">
            ⚠️ هشدار: نیاز به بروزرسانی پایپ‌لاین و همگام‌سازی مجدد شیت!
          </span>
        )}
      </div>
    );
  }

  if (st === 'HOLD_GTD') {
    const gtds = gate.selected_team_key_gtds.join(', ');
    return (
      <div
        data-testid="combo-safety-gate-hold-gtd"
        title={gate.reason_fa}
        className="inline-flex flex-col items-start gap-0.5"
      >
        <span className="inline-flex items-center gap-1 rounded-md bg-amber-300/95 border border-amber-500 text-slate-950 px-2 py-0.5 text-[10px] font-extrabold whitespace-nowrap">
          <Clock className="h-3 w-3 text-amber-900 shrink-0" />
          <span>
            HOLD_GTD ({gate.selected_team_tricode}
            {gtds ? `: ${gtds}` : ''})
          </span>
        </span>
        <span
          dir="ltr"
          className="text-[10px] font-mono font-extrabold text-amber-950 bg-amber-50 border border-amber-200 rounded px-1.5 py-0.2"
        >
          30m Deadline: {gate.deadline_et} / {gate.deadline_pst}
        </span>
      </div>
    );
  }

  const selFresh15g = gate.selected_team_fresh_star_outs_15g || [];
  return (
    <div
      data-testid="combo-safety-gate-ready"
      title={gate.reason_fa}
      className="inline-flex flex-col items-start gap-0.5"
    >
      <span
        className={`inline-flex items-center gap-1 rounded-md px-2 py-0.5 text-[10px] font-extrabold whitespace-nowrap ${
          gate.lineup_locked
            ? 'bg-emerald-600 text-white shadow-2xs'
            : 'bg-emerald-100 border border-emerald-400 text-emerald-950'
        }`}
      >
        <ShieldCheck className="h-3 w-3 shrink-0" />
        <span>
          {gate.lineup_locked
            ? `READY ✓ · LINEUP_LOCKED (${gate.selected_team_tricode})`
            : `READY · گزارش تمیز (${gate.selected_team_tricode})`}
        </span>
      </span>
      {selFresh15g.length > 0 && (
        <span className="text-[10px] font-extrabold text-rose-700 bg-rose-50 border border-rose-200 rounded px-1.5 py-0.2">
          FRESH_STAR_OUT فرم: {selFresh15g.join(', ')} (−0.28L)
        </span>
      )}
      {!compact && !gate.lineup_locked && (
        <span dir="ltr" className="text-[10px] font-mono text-slate-500">
          Lock: {gate.deadline_et} / {gate.deadline_pst}
        </span>
      )}
    </div>
  );
}

function renderSinglePlayerChip(chip: LiveInjuryPlayerChip, idx: number) {
  const ct = chip.chip_type;
  let cls = 'bg-slate-100 border-slate-300 text-slate-700';
  let tag: string = ct;
  if (ct === 'OUT') {
    if (chip.is_long_term_out) {
      cls = 'bg-slate-100 border-slate-300 text-slate-600';
      tag =
        typeof chip.consecutive_missed_games === 'number'
          ? `LONG_OUT·${chip.consecutive_missed_games}g·فرم`
          : 'LONG_OUT·فرم';
    } else if (chip.is_fresh_star_out || chip.is_fresh_since_sheet_sync) {
      cls = 'bg-rose-600 border-rose-700 text-white';
      tag = chip.is_fresh_star_out ? 'FRESH_OUT⚡' : 'OUT⚡';
    } else {
      cls = 'bg-rose-50 border-rose-300 text-rose-900';
      tag = 'OUT';
    }
  } else if (ct === 'GTD') {
    cls = 'bg-amber-100 border-amber-400 text-amber-950';
    tag = 'GTD';
  } else if (ct === 'PROBABLE') {
    cls = 'bg-sky-50 border-sky-300 text-sky-900';
    tag = 'PROB';
  } else if (ct === 'ACTIVE') {
    cls = 'bg-emerald-50 border-emerald-300 text-emerald-900';
    tag = 'ACTIVE';
  }

  const absInfo = chip.absence_label_fa ? ` · ${chip.absence_label_fa}` : '';
  return (
    <span
      key={`${chip.team_tricode}-${chip.player_name}-${idx}`}
      dir="ltr"
      title={`${chip.team_tricode} · ${chip.player_name} (${chip.raw_status}${absInfo}) — ${chip.reason} [${chip.source}]`}
      className={`inline-flex items-center gap-0.5 rounded border px-1.5 py-0.2 font-mono text-[10px] font-bold whitespace-nowrap ${cls}`}
    >
      <span className="opacity-80">{chip.team_tricode}:</span>
      <span>{chip.is_star_player ? `★${chip.player_name}` : chip.player_name}</span>
      <span className="font-extrabold">({tag})</span>
    </span>
  );
}

export function renderGamePlayerStatusChips(
  liveInjury?: GameLiveInjuryOverlay | null,
  maxPerSide = 3
) {
  if (!liveInjury) return null;
  const awayChips = (liveInjury.away_chips || []).slice(0, maxPerSide);
  const homeChips = (liveInjury.home_chips || []).slice(0, maxPerSide);
  const combined = [...awayChips, ...homeChips];
  if (combined.length === 0) return null;

  return (
    <div
      data-testid="game-live-player-chips"
      className="flex flex-wrap items-center gap-1 mt-1"
    >
      {combined.map((ch, idx) => renderSinglePlayerChip(ch, idx))}
    </div>
  );
}

interface LiveMonitorBarProps {
  monitor?: LiveInjuryMonitorHeader | null;
  kalshiFeed?: KalshiLiveFeedHeader | null;
  isRefreshing?: boolean;
  onManualRefresh?: () => void;
  onAutoCountdownElapsed?: () => void;
}

export const LiveInjuryMonitorStatusBar: React.FC<LiveMonitorBarProps> = ({
  monitor,
  kalshiFeed,
  isRefreshing = false,
  onManualRefresh,
  onAutoCountdownElapsed,
}) => {
  const [remainingSec, setRemainingSec] = useState<number | null>(null);

  useEffect(() => {
    const nextIso = monitor?.next_auto_check_at_utc;
    if (!nextIso) {
      setRemainingSec(null);
      return;
    }
    const targetMs = new Date(nextIso).getTime();
    if (Number.isNaN(targetMs)) {
      setRemainingSec(null);
      return;
    }

    let fired = false;
    const tick = () => {
      const diffSec = Math.max(0, Math.round((targetMs - Date.now()) / 1000));
      setRemainingSec(diffSec);
      if (diffSec === 0 && !fired) {
        fired = true;
        onAutoCountdownElapsed?.();
      }
    };
    tick();
    const timer = window.setInterval(tick, 1000);
    return () => window.clearInterval(timer);
  }, [monitor?.next_auto_check_at_utc, onAutoCountdownElapsed]);

  const formatCountdown = (sec: number | null): string => {
    if (sec === null) return '—:—';
    const mm = Math.floor(sec / 60);
    const ss = sec % 60;
    return `${String(mm).padStart(2, '0')}:${String(ss).padStart(2, '0')}`;
  };

  const isFast5m = monitor?.poll_mode === 'FAST_5M_PREGAME';
  const pdfMeta = monitor?.sources?.nba_official_pdf;
  const cdnMeta = monitor?.sources?.cdn_boxscore;
  const espnMeta = monitor?.sources?.espn_json;
  const sum = monitor?.summary;

  return (
    <div
      data-testid="live-injury-monitor-status-bar"
      className="rounded-xl border-2 border-indigo-300/90 bg-gradient-to-l from-slate-950 via-slate-900 to-indigo-950 text-slate-100 px-3.5 py-2.5 flex flex-wrap items-center justify-between gap-2.5 shadow-2xs"
    >
      <div className="flex flex-wrap items-center gap-2 text-xs">
        <span
          className={`inline-flex items-center gap-1.5 rounded-md px-2 py-0.5 text-[11px] font-extrabold ${
            isFast5m
              ? 'bg-emerald-500 text-slate-950'
              : 'bg-indigo-500/30 border border-indigo-400/60 text-indigo-200'
          }`}
        >
          <Radio className={`h-3.5 w-3.5 ${isFast5m ? 'animate-pulse' : ''}`} />
          <span>
            {isFast5m
              ? 'پایشگر زنده ۵ دقیقه‌ای فعال (<150m تا شروع)'
              : 'پایشگر خودکار ۳۰ دقیقه‌ای مصدومان و ترکیب NBA'}
          </span>
        </span>

        <span
          dir="ltr"
          className="inline-flex items-center gap-1 rounded bg-slate-800 border border-slate-700 px-2 py-0.5 font-mono text-[11px] text-amber-300 font-bold"
        >
          <Clock className="h-3 w-3 text-amber-400" />
          <span>
            Last Poll:{' '}
            {monitor?.last_checked_at_et
              ? `${monitor.last_checked_at_et.slice(11)} / ${(monitor.last_checked_at_pst || '').slice(11)}`
              : 'در انتظار اولین استعلام'}
          </span>
        </span>

        <span
          dir="ltr"
          data-testid="injury-monitor-countdown"
          className="inline-flex items-center gap-1 rounded bg-indigo-950 border border-indigo-500/60 px-2 py-0.5 font-mono text-[11px] text-cyan-300 font-extrabold"
        >
          <Activity className="h-3 w-3 text-cyan-400" />
          <span>Next Auto: {formatCountdown(remainingSec)}</span>
        </span>

        {kalshiFeed && (
          <span
            dir="ltr"
            data-testid="kalshi-live-feed-pill"
            className={`rounded border px-2 py-0.5 font-mono text-[10px] font-extrabold ${
              kalshiFeed.available
                ? 'bg-cyan-950 border-cyan-500/70 text-cyan-200'
                : 'bg-slate-800 border-slate-600 text-slate-300'
            }`}
          >
            Kalshi Live (2m):{' '}
            {kalshiFeed.available
              ? `OK · ${kalshiFeed.markets_count ?? 0} mkts`
              : kalshiFeed.status || 'Fallback'}
          </span>
        )}

        {sum && sum.monitored_pending_games > 0 && (
          <div className="inline-flex flex-wrap items-center gap-1 text-[10px] font-mono font-extrabold">
            <span className="rounded bg-emerald-600/90 text-white px-1.5 py-0.5">
              READY: {sum.ready_count}
            </span>
            <span className="rounded bg-amber-400 text-slate-950 px-1.5 py-0.5">
              HOLD_GTD: {sum.hold_gtd_count}
            </span>
            {sum.star_out_alert_count > 0 && (
              <span className="rounded bg-rose-600 text-white px-1.5 py-0.5">
                STAR_OUT: {sum.star_out_alert_count}
              </span>
            )}
            <span className="rounded bg-slate-800 border border-slate-600 text-slate-200 px-1.5 py-0.5">
              LOCKED(35m): {sum.lineup_locked_count}/{sum.monitored_pending_games}
            </span>
          </div>
        )}

        {pdfMeta && (
          <span
            dir="ltr"
            className="rounded bg-slate-800/90 border border-slate-700 px-1.5 py-0.5 font-mono text-[10px] text-slate-300"
            title={pdfMeta.pdf_url || 'NBA Official Referee Injury PDF'}
          >
            PDF: {pdfMeta.status === 'OK' ? pdfMeta.report_slot_et || 'OK' : 'Fallback'} · CDN:{' '}
            {cdnMeta?.lineup_locked_games ?? 0} Locked · ESPN:{' '}
            {espnMeta?.status === 'OK' ? 'OK' : 'Fallback'}
          </span>
        )}
      </div>

      {onManualRefresh && (
        <button
          type="button"
          data-testid="btn-manual-injury-refresh"
          onClick={onManualRefresh}
          disabled={isRefreshing}
          className="h-7 px-3 rounded-lg bg-gradient-to-r from-amber-400 to-orange-400 hover:from-amber-300 hover:to-orange-300 text-slate-950 text-[11px] font-extrabold inline-flex items-center gap-1.5 shadow-sm transition disabled:opacity-50"
        >
          <RefreshCw className={`h-3 w-3 ${isRefreshing ? 'animate-spin' : ''}`} />
          <span>
            {isRefreshing
              ? 'در حال استعلام ۳ منبع زنده...'
              : 'استعلام فوری مصدومان و لیست ۳۰ دقیقه‌ای NBA'}
          </span>
        </button>
      )}
    </div>
  );
};

interface FreshnessBannerProps {
  datasetMode: DatasetMode;
  syncFreshness?: SyncFreshnessMeta | null;
  onSyncSheets?: () => void;
  isSyncingSheets?: boolean;
}

export const SyncFreshnessBanner: React.FC<FreshnessBannerProps> = ({
  datasetMode,
  syncFreshness,
  onSyncSheets,
  isSyncingSheets = false,
}) => {
  const tsText = formatSyncTimestamp(syncFreshness?.last_synced_at);
  const reminder =
    syncFreshness?.pre_tipoff_reminder_fa ||
    '۳۰ تا ۴۵ دقیقه پیش از شروع مسابقات، ابتدا راستر/مصدومان را در پایپ‌لاین بروزرسانی و سپس سینک شیت را بزنید';

  return (
    <div
      data-testid="sync-freshness-injury-banner"
      className="rounded-xl border border-amber-300/90 bg-gradient-to-l from-amber-50/90 via-white to-emerald-50/60 px-3 py-2 flex flex-wrap items-center justify-between gap-2.5"
    >
      <div className="flex flex-wrap items-center gap-2 text-xs">
        <span className="inline-flex items-center gap-1 rounded-md bg-slate-900 text-amber-300 px-2 py-0.5 font-mono text-[11px] font-extrabold">
          <Clock className="h-3 w-3" />
          <span dir="ltr">Last Sync ({datasetMode}): {tsText}</span>
        </span>
        {syncFreshness?.sheet_tab && (
          <span
            dir="ltr"
            className="rounded bg-slate-100 border border-slate-200 px-1.5 py-0.5 font-mono text-[10px] text-slate-600"
          >
            {syncFreshness.sheet_tab}
          </span>
        )}
        <span className="text-[11px] font-extrabold text-amber-950 flex items-center gap-1">
          <AlertTriangle className="h-3.5 w-3.5 text-orange-600 shrink-0" />
          <span>{reminder}</span>
        </span>
      </div>

      {onSyncSheets && (
        <button
          type="button"
          data-testid="btn-desk-sync-sheets"
          onClick={onSyncSheets}
          disabled={isSyncingSheets}
          className="h-7 px-3 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white text-[11px] font-extrabold inline-flex items-center gap-1.5 shadow-2xs transition disabled:opacity-50"
        >
          <RefreshCw className={`h-3 w-3 ${isSyncingSheets ? 'animate-spin' : ''}`} />
          <span>{isSyncingSheets ? 'در حال همگام‌سازی شیت...' : 'سینک شیت Google Sheets + نتایج NBA'}</span>
        </button>
      )}
    </div>
  );
};

interface FourCardsProps {
  baskets?: SlateOperationalBaskets | null;
  onSelectGame?: (date: string, gameId: string) => void;
}

export const SlateOperationalFourCards: React.FC<FourCardsProps> = ({
  baskets,
  onSelectGame,
}) => {
  if (!baskets) return null;
  const { combo_basket, tier_h_basket, tier_u_basket, tier_x_basket } = baskets;
  const splitCombos = combo_basket.split_combos;
  const heldList = combo_basket.held_or_vetoed_games || [];

  return (
    <div
      data-testid="kalshi-operational-4cards"
      className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-4 gap-2.5"
    >
      {/* Card 1: Tonight's Upgraded Kalshi Combo Basket (CORE ★ + ANCHOR_H ★ + VALUE_PLUS ★) */}
      <div
        data-testid="op-card-combo-basket"
        className="rounded-xl border-2 border-emerald-300 bg-gradient-to-br from-emerald-50/90 via-white to-sky-50/50 p-3 flex flex-col justify-between gap-2 shadow-2xs"
      >
        <div className="space-y-1.5">
          <div className="flex items-center justify-between gap-1.5">
            <span className="text-xs font-extrabold text-emerald-950 flex items-center gap-1">
              <Sparkles className="h-3.5 w-3.5 text-emerald-700 shrink-0" />
              <span>سبد کمبوی امشب Kalshi</span>
            </span>
            <span className="rounded bg-emerald-600 text-white font-mono text-[10px] font-extrabold px-1.5 py-0.5 ltr-num">
              Anchors:{combo_basket.core_count} + Value:{combo_basket.plus_count}
            </span>
          </div>
          <div className="text-[10px] text-slate-600 font-semibold leading-snug">
            پایه‌های تمیز <b className="font-mono">READY</b>: <b className="font-mono">CORE ★ / ANCHOR_H ★</b> تا سقف{' '}
            <b className="font-mono">Fair_Adj ¢</b> · <b className="font-mono">VALUE_PLUS ★</b> (≥68% و ≤{' '}
            <b className="font-mono">Fair_Adj−4¢</b>)
          </div>

          {/* Balanced Independent Split Combos (2+2 or 3+2) when 4 or 5 legs qualify */}
          {splitCombos && splitCombos.combos.length === 2 && (
            <div
              data-testid="split-combos-banner"
              className="rounded-lg border-2 border-amber-400 bg-gradient-to-r from-amber-50 via-white to-emerald-50 p-2 space-y-1.5"
            >
              <div className="flex items-center justify-between gap-1 text-[10px] font-extrabold text-amber-950">
                <span>⚡ {splitCombos.title_fa}</span>
                <span dir="ltr" className="rounded bg-slate-900 text-amber-300 font-mono px-1.5 py-0.2">
                  Split {splitCombos.mode}
                </span>
              </div>
              {splitCombos.combos.map((sc) => (
                <div
                  key={sc.combo_id || sc.title_fa}
                  className="rounded border border-amber-200 bg-white px-2 py-1 text-[10px] space-y-0.5"
                >
                  <div className="flex items-center justify-between gap-1 font-extrabold text-slate-900">
                    <span>{sc.title_fa}</span>
                    <span dir="ltr" className="font-mono text-emerald-800">
                      Fair {sc.combined_fair_prob_pct}% ({sc.combined_fair_cents}¢)
                      {sc.combined_kalshi_cents != null
                        ? ` · Kalshi ${sc.combined_kalshi_cents}¢ (${
                            (sc.combined_edge_cents ?? 0) >= 0 ? '+' : ''
                          }${sc.combined_edge_cents ?? 0}¢)`
                        : ''}
                    </span>
                  </div>
                  <div dir="ltr" className="font-mono text-[10px] text-slate-700">
                    {sc.legs
                      .map(
                        (lg) =>
                          `${lg.recommended_team_tricode}${
                            lg.kalshi_live_cents != null ? `@${lg.kalshi_live_cents}¢` : `(${lg.fair_cents}¢)`
                          }`
                      )
                      .join(' + ')}
                  </div>
                </div>
              ))}
            </div>
          )}

          {combo_basket.total_count === 0 ? (
            <div className="rounded-lg border border-dashed border-emerald-200 bg-white/80 p-2 text-[11px] text-slate-500">
              در این لحظه هیچ پایه کمبوی تاییدشده (READY با قیمت مجاز Kalshi و بدون شکاف بازار) فعال نیست.
            </div>
          ) : (
            <div className="space-y-1.5">
              {combo_basket.core_games.map((g) => {
                const role = g.combo_leg_role || 'COMBO_CORE';
                const recTeam = g.action_tier?.recommended_team_tricode || g.predicted_team_tricode;
                const effFair = g.fair_adj_cents ?? g.fair_cents;
                return (
                  <div
                    key={g.game_id}
                    onClick={() => onSelectGame?.(g.date, g.game_id)}
                    className={`rounded-lg border bg-white px-2 py-1.5 space-y-1 text-[11px] cursor-pointer transition ${
                      role === 'ANCHOR_H'
                        ? 'border-violet-300 hover:bg-violet-50/50'
                        : 'border-emerald-300 hover:bg-emerald-50/60'
                    }`}
                  >
                    <div className="flex items-center justify-between gap-1.5">
                      <div className="flex items-center gap-1">
                        {renderComboRoleBadge(role)}
                        <span dir="ltr" className="font-mono font-extrabold text-slate-900">
                          {g.matchup}
                        </span>
                      </div>
                      <div dir="ltr" className="font-mono font-extrabold text-emerald-900">
                        {recTeam} · Adj {effFair}¢
                      </div>
                    </div>
                    {renderKalshiMarketStrip(g, true)}
                    {g.live_injury && (
                      <div className="pt-0.5 border-t border-emerald-100">
                        {renderComboSafetyGateBadge(g.live_injury.combo_safety_gate, true)}
                        {renderGamePlayerStatusChips(g.live_injury, 2)}
                      </div>
                    )}
                  </div>
                );
              })}
              {combo_basket.plus_games.map((g) => {
                const role = g.combo_leg_role || 'COMBO_PLUS';
                const effFair = g.fair_adj_cents ?? g.fair_cents;
                const maxEntry = Math.max(1, effFair - 4);
                return (
                  <div
                    key={g.game_id}
                    onClick={() => onSelectGame?.(g.date, g.game_id)}
                    className={`rounded-lg border bg-white px-2 py-1.5 space-y-1 text-[11px] cursor-pointer transition ${
                      role === 'VALUE_PLUS'
                        ? 'border-indigo-300 hover:bg-indigo-50/50'
                        : 'border-sky-200 hover:bg-sky-50/60'
                    }`}
                  >
                    <div className="flex items-center justify-between gap-1.5">
                      <div className="flex items-center gap-1">
                        {renderComboRoleBadge(role)}
                        <span dir="ltr" className="font-mono font-bold text-slate-800">
                          {g.matchup}
                        </span>
                      </div>
                      <div dir="ltr" className="font-mono text-[10px] font-extrabold text-indigo-950">
                        {g.action_tier?.recommended_team_tricode || g.predicted_team_tricode} · ≤{maxEntry}¢
                      </div>
                    </div>
                    {renderKalshiMarketStrip(g, true)}
                    {g.live_injury && (
                      <div className="pt-0.5 border-t border-sky-100">
                        {renderComboSafetyGateBadge(g.live_injury.combo_safety_gate, true)}
                        {renderGamePlayerStatusChips(g.live_injury, 2)}
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          )}

          {heldList.length > 0 && (
            <div className="rounded-lg border border-amber-200 bg-amber-50/70 p-1.5 space-y-1 text-[10px]">
              <div className="font-extrabold text-amber-950">
                کاندیداهای خارج‌شده از کمبوی خودکار ({heldList.length}):
              </div>
              {heldList.slice(0, 4).map((hg) => (
                <div
                  key={hg.game_id}
                  className={`flex items-center justify-between gap-1 rounded px-1.5 py-0.5 ${
                    hg.market_sanity_veto
                      ? 'bg-rose-100 text-rose-950 font-extrabold'
                      : 'bg-white/90 text-slate-700'
                  }`}
                >
                  <span dir="ltr" className="font-mono font-bold shrink-0">
                    {hg.matchup} ({hg.recommended_team_tricode})
                  </span>
                  <span className="truncate text-[9.5px]">{hg.reason_fa}</span>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="pt-1.5 border-t border-emerald-200/80 flex flex-col gap-1 text-[10px] font-mono ltr-num">
          {combo_basket.core_2leg ? (
            <div className="rounded bg-slate-900 text-amber-300 px-2 py-1 flex items-center justify-between">
              <span>2-Leg Fair_Adj:</span>
              <span className="font-extrabold">
                {combo_basket.core_2leg.combined_fair_prob_pct}% ({combo_basket.core_2leg.combined_fair_cents}¢
                {combo_basket.core_2leg.combined_kalshi_cents != null
                  ? ` vs Kalshi ${combo_basket.core_2leg.combined_kalshi_cents}¢`
                  : ` · ${combo_basket.core_2leg.breakeven_decimal_odds}x`}
                )
              </span>
            </div>
          ) : (
            <div className="text-slate-500 font-sans">کمبوی ۲تایی نیاز به حداقل ۲ پایه تاییدشده دارد.</div>
          )}
          {combo_basket.core_3leg && (
            <div className="rounded bg-emerald-950 text-emerald-200 px-2 py-1 flex items-center justify-between">
              <span>3-Leg Fair_Adj:</span>
              <span className="font-extrabold">
                {combo_basket.core_3leg.combined_fair_prob_pct}% ({combo_basket.core_3leg.combined_fair_cents}¢
                {combo_basket.core_3leg.combined_kalshi_cents != null
                  ? ` vs Kalshi ${combo_basket.core_3leg.combined_kalshi_cents}¢`
                  : ` · ${combo_basket.core_3leg.breakeven_decimal_odds}x`}
                )
              </span>
            </div>
          )}
        </div>
      </div>

      {/* Card 2: Heavy Form Favorite (TIER_H — Contrarian Forbidden!) */}
      <div
        data-testid="op-card-tier-h"
        className="rounded-xl border-2 border-violet-300 bg-gradient-to-br from-violet-50/90 via-white to-indigo-50/40 p-3 flex flex-col justify-between gap-2 shadow-2xs"
      >
        <div className="space-y-1.5">
          <div className="flex items-center justify-between gap-1.5">
            <span className="text-xs font-extrabold text-violet-950 flex items-center gap-1">
              <Flame className="h-3.5 w-3.5 text-violet-700 shrink-0" />
              <span>تک‌بازی غول فرم (TIER_H)</span>
            </span>
            <span className="rounded bg-rose-600 text-white text-[10px] font-extrabold px-1.5 py-0.5">
              معکوس ممنوع! ({tier_h_basket.count})
            </span>
          </div>
          <div className="text-[10px] text-slate-600 font-semibold">
            واگرا (<b className="font-mono">Form ≠ Astro</b>) در <b className="font-mono">Tier 1 ★</b>؛ در صورت{' '}
            <b className="font-mono">READY</b> و <b className="font-mono">Kalshi ≤ Fair_Adj</b> به{' '}
            <b className="font-mono">ANCHOR_H ★</b> ارتقا می‌یابد.
          </div>

          {tier_h_basket.count === 0 ? (
            <div className="rounded-lg border border-dashed border-violet-200 bg-white/80 p-2 text-[11px] text-slate-500">
              امشب مسابقه TIER_H خارج از سبد کمبو وجود ندارد.
            </div>
          ) : (
            <div className="space-y-1.5">
              {tier_h_basket.games.map((g) => (
                <div
                  key={g.game_id}
                  onClick={() => onSelectGame?.(g.date, g.game_id)}
                  className="rounded-lg border border-violet-200 bg-white hover:bg-violet-50/60 px-2 py-1.5 space-y-1 text-[11px] cursor-pointer transition"
                >
                  <div className="flex items-center justify-between gap-1.5">
                    <span dir="ltr" className="font-mono font-extrabold text-slate-900">
                      {g.matchup}
                    </span>
                    <div className="flex items-center gap-1 font-mono text-[10px]" dir="ltr">
                      <span className="font-extrabold text-violet-900">
                        {g.action_tier?.recommended_team_tricode || g.predicted_team_tricode} (
                        {g.fair_adj_cents ?? g.fair_cents}¢)
                      </span>
                      <span className="rounded bg-rose-100 border border-rose-300 text-rose-900 px-1 font-sans font-extrabold">
                        معکوس ممنوع
                      </span>
                    </div>
                  </div>
                  {renderKalshiMarketStrip(g, true)}
                  {g.live_injury && (
                    <div className="pt-0.5 border-t border-violet-100">
                      {renderComboSafetyGateBadge(g.live_injury.combo_safety_gate, true)}
                      {renderGamePlayerStatusChips(g.live_injury, 2)}
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>
        <div className="pt-1 border-t border-violet-200/70 text-[10px] text-violet-900 font-bold">
          ⚠️ هرگز علیه تیم محبوب فرم در Tier 1 ★ پوزیشن معکوس نگیرید.
        </div>
      </div>

      {/* Card 3: Contrarian Astrological Underdog Hunt (TIER_U ★) */}
      <div
        data-testid="op-card-tier-u"
        className="rounded-xl border-2 border-amber-300 bg-gradient-to-br from-amber-50/90 via-white to-orange-50/40 p-3 flex flex-col justify-between gap-2 shadow-2xs"
      >
        <div className="space-y-1.5">
          <div className="flex items-center justify-between gap-1.5">
            <span className="text-xs font-extrabold text-amber-950 flex items-center gap-1">
              <Zap className="h-3.5 w-3.5 text-amber-600 shrink-0" />
              <span>شکار آندرداگ نجومی (TIER_U ★)</span>
            </span>
            <span
              className={`rounded text-[10px] font-extrabold px-1.5 py-0.5 ${
                tier_u_basket.is_guard_active
                  ? 'bg-amber-400 text-slate-950'
                  : 'bg-slate-200 text-slate-700'
              }`}
            >
              {tier_u_basket.is_guard_active
                ? `فعال (${tier_u_basket.count})`
                : 'قفل گارد Train'}
            </span>
          </div>
          <div className="text-[10px] text-slate-600 font-semibold">
            {tier_u_basket.gold_active && !tier_u_basket.silver_active
              ? 'گارد ۴ فصل Train: فقط U-GOLD ★ (۳/۳، Form<65%، N≥23، Purity<70%) فعال · U-SILVER → TIER_X'
              : tier_u_basket.is_guard_active
              ? 'تک‌بازی معکوس تاییدشده در گارد ۴ فصل Train'
              : 'گارد ۴ فصل Train: در این تب غیرفعال (انتقال خودکار به TIER_X)'}
          </div>

          {tier_u_basket.count === 0 ? (
            <div className="rounded-lg border border-dashed border-amber-200 bg-white/80 p-2 text-[11px] text-slate-500">
              {tier_u_basket.is_guard_active
                ? 'امشب هیچ مسابقه واجد شرایط شکار شگفتی U-GOLD ★ وجود ندارد.'
                : 'سیگنال معکوس در این حالت توسط گارد ۴ فصل Train صادر نمی‌شود.'}
            </div>
          ) : (
            <div className="space-y-1.5">
              {tier_u_basket.games.map((g: GameDecisionCard) => {
                const at = g.action_tier;
                return (
                  <div
                    key={g.game_id}
                    onClick={() => onSelectGame?.(g.date, g.game_id)}
                    className="rounded-lg border border-amber-300 bg-white hover:bg-amber-50/70 px-2 py-1.5 space-y-1 text-[11px] cursor-pointer transition"
                  >
                    <div className="flex items-center justify-between gap-1">
                      <span dir="ltr" className="font-mono font-extrabold text-slate-900">
                        {g.matchup}
                      </span>
                      <span
                        dir="ltr"
                        className="rounded bg-amber-400 text-slate-950 px-1.5 py-0.2 font-mono text-[10px] font-extrabold"
                      >
                        معکوس: {at?.contrarian_team_tricode} ({at?.upset_prob_pct}%)
                      </span>
                    </div>
                    <div className="flex items-center justify-between text-[10px] font-mono text-amber-950" dir="ltr">
                      <span>Upset Fair: {at?.upset_fair_cents}¢</span>
                      <span className="font-extrabold text-emerald-800">
                        Max Buy ≤ {at?.max_buy_cents}¢
                      </span>
                    </div>
                    {renderKalshiMarketStrip(g, true)}
                    {g.live_injury && (
                      <div className="pt-0.5 border-t border-amber-100">
                        {renderComboSafetyGateBadge(g.live_injury.combo_safety_gate, true)}
                        {renderGamePlayerStatusChips(g.live_injury, 2)}
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </div>
        <div className="pt-1 border-t border-amber-200/80 text-[10px] text-amber-950 font-extrabold">
          ⚡ فقط تک‌بازی تا سقف <span className="font-mono">Upset Fair − 4¢</span> — وارد کمبو نشود!
        </div>
      </div>

      {/* Card 4: Dead Zone / Skip / Held Gate in Kalshi (TIER_X) */}
      <div
        data-testid="op-card-tier-x"
        className="rounded-xl border-2 border-slate-300 bg-gradient-to-br from-slate-100/90 via-white to-slate-50 p-3 flex flex-col justify-between gap-2 shadow-2xs"
      >
        <div className="space-y-1.5">
          <div className="flex items-center justify-between gap-1.5">
            <span className="text-xs font-extrabold text-slate-800 flex items-center gap-1">
              <Ban className="h-3.5 w-3.5 text-slate-600 shrink-0" />
              <span>پرهیز / انتظار گیت (TIER_X)</span>
            </span>
            <span className="rounded bg-slate-700 text-white font-mono text-[10px] font-extrabold px-1.5 py-0.5 ltr-num">
              Skip/Hold: {tier_x_basket.count}
            </span>
          </div>
          <div className="text-[10px] text-slate-600 font-semibold">
            پیش‌بینی آماری ۱۰۰٪ پوشش مدل حفظ می‌شود، اما در Kalshi وارد کمبوی خودکار نمی‌شود.
          </div>

          {tier_x_basket.count === 0 ? (
            <div className="rounded-lg border border-dashed border-slate-200 bg-white/80 p-2 text-[11px] text-slate-500">
              امشب هیچ مسابقه‌ای در منطقه پرهیز TIER_X نیست.
            </div>
          ) : (
            <div className="space-y-1.5">
              {tier_x_basket.games.map((g) => (
                <div
                  key={g.game_id}
                  onClick={() => onSelectGame?.(g.date, g.game_id)}
                  className="rounded-lg border border-slate-200 bg-white hover:bg-slate-50 px-2 py-1.5 space-y-1 text-[11px] cursor-pointer transition"
                >
                  <div className="flex items-center justify-between gap-1.5">
                    <span dir="ltr" className="font-mono font-bold text-slate-800">
                      {g.matchup}
                    </span>
                    <span className="text-[10px] text-slate-500 font-semibold truncate max-w-[165px]">
                      {g.combo_hold_reason_fa
                        ? g.combo_hold_reason_fa
                        : `Skip · مدل: ${g.predicted_team_tricode} (${g.tier_short_fa})`}
                    </span>
                  </div>
                  {renderKalshiMarketStrip(g, true)}
                  {g.live_injury && (
                    <div className="pt-0.5 border-t border-slate-100">
                      {renderComboSafetyGateBadge(g.live_injury.combo_safety_gate, true)}
                      {renderGamePlayerStatusChips(g.live_injury, 2)}
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>
        <div className="pt-1 border-t border-slate-200 text-[10px] text-slate-600 font-semibold">
          حذف تله‌های UP≥70%، شکاف منفی بازار (&gt;12¢)، بازی‌های Tier 3 و GTD باز.
        </div>
      </div>
    </div>
  );
};

interface HistoricalScorecardProps {
  datasetMode: DatasetMode;
  trainSummary?: ActionTierWindowSummary | null;
  oosSummary?: ActionTierWindowSummary | null;
  tierUGuard?: TierUTrainGuardSummary | null;
}

export const ActionTiersHistoricalScorecard: React.FC<HistoricalScorecardProps> = ({
  datasetMode,
  trainSummary,
  oosSummary,
  tierUGuard,
}) => {
  if (!trainSummary || !oosSummary) return null;

  const th065 = tierUGuard?.thresholds_audit?.theta_065;

  return (
    <div
      data-testid="action-tiers-historical-scorecard"
      className="rounded-xl border border-slate-200 bg-white overflow-hidden"
    >
      <div className="bg-slate-900 text-slate-100 px-3 py-2 flex flex-wrap items-center justify-between gap-2 text-xs">
        <div className="flex items-center gap-1.5 font-extrabold">
          <Lock className="h-3.5 w-3.5 text-amber-400" />
          <span>
            کارنامه تاریخی ۵ تایر عملیاتی Kalshi (Action_Tier) · افراز ۱۰۰٪ مسابقات ({datasetMode})
          </span>
        </div>
        <div className="flex flex-wrap items-center gap-1.5 text-[10px] font-mono">
          <span className="rounded bg-emerald-600 text-white px-2 py-0.5 font-extrabold ltr-num">
            Train Sum: {trainSummary.tier_sum_check}/{trainSummary.n_settled} (100%)
          </span>
          <span className="rounded bg-indigo-600 text-white px-2 py-0.5 font-extrabold ltr-num">
            Blind OOS Sum: {oosSummary.tier_sum_check}/{oosSummary.n_settled} (100%)
          </span>
        </div>
      </div>

      {tierUGuard && (
        <div className="bg-amber-50/80 border-b border-amber-200 px-3 py-1.5 flex flex-wrap items-center justify-between gap-2 text-[11px]">
          <div className="font-extrabold text-amber-950 flex items-center gap-1.5">
            <CheckCircle2 className="h-3.5 w-3.5 text-emerald-700 shrink-0" />
            <span>{tierUGuard.verdict_fa}</span>
          </div>
          {th065 && (
            <div dir="ltr" className="font-mono text-[10px] text-slate-700">
              θ=0.65 Train: U-GOLD N={th065.TIER_U_GOLD.train.n} ({th065.TIER_U_GOLD.train.actual_upset_win_pct}% vs Exp{' '}
              {th065.TIER_U_GOLD.train.expected_underdog_win_pct}%, Edge {th065.TIER_U_GOLD.train.edge_pct >= 0 ? '+' : ''}
              {th065.TIER_U_GOLD.train.edge_pct}%) | OOS U-GOLD: {th065.TIER_U_GOLD.oos.wins}W-{th065.TIER_U_GOLD.oos.losses}L (
              {th065.TIER_U_GOLD.oos.actual_upset_win_pct}%)
            </div>
          )}
        </div>
      )}

      <div className="overflow-x-auto">
        <table className="w-full text-xs border-collapse">
          <thead>
            <tr className="bg-slate-100 text-slate-800 text-[11px] border-b border-slate-200">
              <th className="py-2 px-3 text-right font-extrabold border-l border-slate-200">
                تایر عملیاتی Kalshi (Action_Tier)
              </th>
              <th className="py-2 px-2.5 text-right font-extrabold border-l border-slate-200">
                نقش معاملاتی و جهت مبنا
              </th>
              <th className="py-2 px-2.5 text-center font-extrabold border-l border-slate-200 bg-slate-50">
                ۴ فصل آموزش Train (&lt; 2026-10-01)
                <div className="text-[10px] font-normal text-slate-500 font-mono" dir="ltr">
                  N={trainSummary.n_settled} · {trainSummary.unique_nights} شب
                </div>
              </th>
              <th className="py-2 px-2.5 text-center font-extrabold border-l border-slate-200 bg-indigo-50/60">
                تست کور Blind OOS 2026-27
                <div className="text-[10px] font-normal text-indigo-700 font-mono" dir="ltr">
                  N={oosSummary.n_settled} · {oosSummary.unique_nights} شب
                </div>
              </th>
              <th className="py-2 px-2.5 text-center font-extrabold">
                میانگین بازی در شب
                <div className="text-[10px] font-normal text-slate-500">Train / OOS</div>
              </th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-200">
            {ACTION_TIER_KEYS_ORDER.map((akey) => {
              const trRow = trainSummary.tiers[akey];
              const oosRow = oosSummary.tiers[akey];
              if (!trRow || !oosRow) return null;
              return (
                <tr key={akey} className="hover:bg-slate-50/80 transition-colors">
                  <td className="py-2 px-3 border-l border-slate-200 font-extrabold text-slate-900 whitespace-nowrap">
                    {trRow.short_fa}
                  </td>
                  <td className="py-2 px-2.5 border-l border-slate-200 text-[11px] text-slate-700">
                    <div className="font-semibold">{trRow.kalshi_role_fa}</div>
                    <div className="text-[10px] text-slate-500">
                      {akey === 'TIER_U'
                        ? 'محاسبه برد/باخت بر اساس تیم معکوس (Contrarian = Pure_Astro_Dir)'
                        : akey === 'TIER_X'
                        ? 'عدم ورود در Kalshi (عدد جدول = دقت پایه مدل در منطقه پرنویز)'
                        : 'محاسبه برد/باخت بر اساس جهت اصلی مدل R1234'}
                    </div>
                  </td>
                  <td className="py-2 px-2.5 text-center border-l border-slate-200 font-mono ltr-num bg-slate-50/40">
                    {trRow.total > 0 ? (
                      <>
                        <div className="font-extrabold text-slate-900">{trRow.win_rate_pct.toFixed(2)}%</div>
                        <div className="text-[11px] text-slate-600">
                          {trRow.wins}W-{trRow.losses}L · N={trRow.total} ({trRow.share_pct}%)
                        </div>
                      </>
                    ) : (
                      <span className="text-slate-400">N=0 (غیرفعال)</span>
                    )}
                  </td>
                  <td className="py-2 px-2.5 text-center border-l border-slate-200 font-mono ltr-num bg-indigo-50/25">
                    {oosRow.total > 0 ? (
                      <>
                        <div className="font-extrabold text-indigo-950">{oosRow.win_rate_pct.toFixed(2)}%</div>
                        <div className="text-[11px] text-indigo-900 font-bold">
                          {oosRow.wins}W-{oosRow.losses}L · N={oosRow.total} ({oosRow.share_pct}%)
                        </div>
                      </>
                    ) : (
                      <span className="text-slate-400">N=0</span>
                    )}
                  </td>
                  <td className="py-2 px-2.5 text-center font-mono ltr-num text-[11px] font-bold text-slate-700">
                    {trRow.avg_per_night.toFixed(2)} / {oosRow.avg_per_night.toFixed(2)}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
};
