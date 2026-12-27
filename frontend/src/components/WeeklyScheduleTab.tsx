import React, { useEffect, useMemo, useState } from 'react';
import {
  CalendarDays,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Clock,
  Filter,
  History,
  Layers,
  MapPin,
  ShieldCheck,
  XCircle,
} from 'lucide-react';
import { api } from '../api';
import {
  AutoRunResponse,
  GematriaMode,
  PriorityChain,
  WeekBlock,
  WeeklyDayItem,
  WeeklyScheduleResponse,
} from '../types';
import { CollapsibleBox } from './CollapsibleBox';
import { ElementCell, ResultBadge, formatPrice } from './TableBadges';

interface Props {
  profileId: string;
  timeframe?: GematriaMode;
  windowRange: string;
  onChangeWindowRange: (w: string) => void;
  includePending52: boolean;
  onTogglePending52: () => void;
  minSamples: number;
  activeChain: PriorityChain | null;
  data: WeeklyScheduleResponse | null;
  onJumpToManualWithGame: (date: string, gameId?: string) => void;
}

type TierFilter = 'ALL' | 'ACTIONABLE' | 'NO_TRADE' | '3/3' | '2/3';

export const WeeklyScheduleTab: React.FC<Props> = ({
  profileId,
  timeframe = 'FULL_NAME',
  windowRange,
  onChangeWindowRange,
  includePending52,
  onTogglePending52,
  minSamples,
  activeChain,
  data,
  onJumpToManualWithGame,
}) => {
  const isTricode = timeframe === 'TRICODE';
  const [tierFilter, setTierFilter] = useState<TierFilter>('ALL');
  const [expandedGameKey, setExpandedGameKey] = useState<string | null>(null);
  const [drillCache, setDrillCache] = useState<Record<string, AutoRunResponse>>({});
  const [loadingGameKey, setLoadingGameKey] = useState<string | null>(null);

  useEffect(() => {
    setDrillCache({});
    setExpandedGameKey(null);
  }, [activeChain, minSamples, timeframe]);

  const handleToggleGameInline = async (item: WeeklyDayItem) => {
    const key = item.game_id || item.date;
    if (expandedGameKey === key) {
      setExpandedGameKey(null);
      return;
    }
    setExpandedGameKey(key);
    if (drillCache[key]) return;

    setLoadingGameKey(key);
    try {
      const res = await api.runAutoNarrowing({
        profile_id: profileId,
        chain_id: activeChain?.id,
        timeframe,
        target_date: item.date,
        target_game_id: item.game_id,
        include_today: false,
        min_samples: minSamples,
        max_cap: activeChain?.max_cap ?? null,
        order_mode: activeChain?.order_mode || 'priority',
        steps: activeChain?.is_ensemble ? undefined : activeChain?.steps,
        method_badge: activeChain?.method_badge,
      });
      setDrillCache((prev) => ({ ...prev, [key]: res }));
    } finally {
      setLoadingGameKey(null);
    }
  };

  const summary = data?.summary;
  const tier3 = summary?.tier_3of3;
  const tier2 = summary?.tier_2of3;
  const actSig = summary?.actionable_signals;
  const ntSig = summary?.no_trade_signals;
  const monthly = data?.monthly_breakdown || [];
  const pendingCount = summary?.pending_games ?? summary?.pending_days ?? 0;

  const pendingWeekBlocks = useMemo(
    () => (data?.weeks || []).filter((wk) => wk.pending_days > 0),
    [data?.weeks]
  );

  const settledWeekBlocks = useMemo(
    () => (data?.weeks || []).filter((wk) => wk.settled_days > 0),
    [data?.weeks]
  );

  const windowPills = [
    { id: '14d', label: '۱۴ روز اخیر' },
    { id: '30d', label: '۳۰ روز اخیر' },
    { id: '90d', label: '۹۰ روز اخیر' },
    { id: 'train_2022_26', label: '۴ فصل Train ۲۲-۲۶' },
    { id: 'season_2026_27', label: 'فصل جاری ۲۰۲۶-۲۷' },
    { id: 'all', label: 'کل ۵ فصل' },
  ];

  const matchesTierFilter = (d: WeeklyDayItem): boolean => {
    if (tierFilter === 'ALL') return true;
    if (tierFilter === 'ACTIONABLE') return Boolean(d.signal_gate ? d.signal_gate.is_actionable : d.is_unanimous_3of3);
    if (tierFilter === 'NO_TRADE') return Boolean(d.signal_gate ? !d.signal_gate.is_actionable : !d.is_unanimous_3of3);
    if (tierFilter === '3/3') return Boolean(d.is_unanimous_3of3 || d.consensus_tier === '3/3');
    return !d.is_unanimous_3of3 && d.consensus_tier !== '3/3';
  };

  const renderWeekCard = (wk: WeekBlock, filterMode: 'pending_only' | 'settled_only' | 'all') => {
    const baseDays =
      filterMode === 'pending_only'
        ? wk.days.filter((d) => d.outcome === 'PENDING')
        : filterMode === 'settled_only'
        ? wk.days.filter((d) => d.outcome !== 'PENDING')
        : wk.days;
    const visibleDays = baseDays.filter(matchesTierFilter);
    if (visibleDays.length === 0) return null;

    const isPendingSection =
      filterMode === 'pending_only' || (wk.settled_days === 0 && wk.pending_days > 0);
    const wr = wk.win_rate_pct;

    return (
      <div
        key={`${filterMode}-${wk.week_monday}`}
        className="bg-white border border-slate-200 rounded-xl shadow-xs overflow-hidden"
      >
        <div className="px-4 py-2.5 bg-slate-50 border-b border-slate-200 flex flex-wrap items-center justify-between gap-2 text-xs">
          <div className="flex flex-wrap items-center gap-2.5">
            <span className="px-2 py-0.5 rounded bg-slate-900 text-amber-300 font-bold text-[11px]">
              هفته {wk.week_number}
            </span>
            <span dir="ltr" className="font-mono font-bold text-slate-800">
              {wk.week_monday} → {wk.week_friday}
            </span>
            <span className="text-emerald-800 bg-emerald-50 border border-emerald-200 rounded px-2 py-0.2 text-[10px] font-bold">
              {visibleDays.length} مسابقه NBA
            </span>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {isPendingSection ? (
              <span className="px-2.5 py-0.5 rounded bg-sky-100 text-sky-900 border border-sky-300 font-bold text-[11px]">
                برنامه آینده ({visibleDays.length} بازی PENDING)
              </span>
            ) : (
              <>
                {(wk.actionable_games ?? 0) > 0 && (
                  <span className="px-2 py-0.5 rounded bg-emerald-600 text-white font-mono text-[11px] font-extrabold">
                    ✅ خالص: {wk.actionable_wins}/{wk.actionable_games} ({wk.actionable_win_rate_pct}%)
                  </span>
                )}
                <span
                  className={`px-2.5 py-0.5 rounded font-mono font-extrabold ${
                    (wr || 0) >= 70
                      ? 'bg-emerald-600 text-white shadow-2xs'
                      : (wr || 0) >= 58
                      ? 'bg-emerald-100 text-emerald-900 border border-emerald-300'
                      : 'bg-amber-50 text-amber-900 border border-amber-200'
                  }`}
                >
                  کل: {wk.wins}/{wk.settled_days} ({wr}%)
                </span>
                {(wk.games_3of3 ?? 0) > 0 && (
                  <span className="px-2 py-0.5 rounded bg-amber-100 text-amber-950 border border-amber-300 font-mono text-[11px] font-extrabold">
                    3/3 ★: {wk.wins_3of3}/{wk.games_3of3} ({wk.win_rate_3of3_pct}%)
                  </span>
                )}
                {(wk.no_trade_games ?? 0) > 0 && (
                  <span className="px-2 py-0.5 rounded bg-rose-50 text-rose-900 border border-rose-200 font-mono text-[11px] font-bold">
                    ⛔ NO_TRADE: {wk.no_trade_games}
                  </span>
                )}
              </>
            )}
          </div>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-xs text-right" dir="rtl">
            <thead className="bg-slate-50/70 border-b border-slate-100 text-slate-500 text-[10px] font-bold">
              <tr>
                <th className="px-3 py-2">تاریخ و ساعت (کلیک = کالبدشکافی همزادها)</th>
                <th className="px-2.5 py-2">مسابقه و رکورد فصل پیش از بازی</th>
                <th className="px-2.5 py-2">استادیوم و DEG1/2/3</th>
                <th className="px-2.5 py-2 text-center">پیش‌بینی</th>
                <th className="px-2.5 py-2 text-center">توافق و گیت NO_TRADE</th>
                <th className="px-2.5 py-2 text-center">امتیاز نهایی (A-H)</th>
                <th className="px-2.5 py-2 text-center">نتیجه</th>
                <th className="px-2.5 py-2 text-center">همزادها (UP/DN)</th>
                <th className="px-3 py-2">مسیر باریک‌سازی</th>
                <th className="px-2.5 py-2 text-center">عملیات</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {visibleDays.map((d) => {
                const key = d.game_id || d.date;
                const isExpanded = expandedGameKey === key;
                const detail = drillCache[key];
                const is3of3 = Boolean(d.is_unanimous_3of3 || d.consensus_tier === '3/3');
                const gate = d.signal_gate;
                const pg = d.pregame;
                const away = d.away_score ?? d.open_price;
                const home = d.home_score ?? d.close_price;

                return (
                  <React.Fragment key={`${filterMode}-${key}`}>
                    <tr
                      onClick={() => handleToggleGameInline(d)}
                      className={`cursor-pointer transition-colors ${
                        isExpanded
                          ? 'bg-orange-50/80'
                          : gate?.is_actionable
                          ? 'bg-emerald-50/30 hover:bg-emerald-50/65'
                          : is3of3
                          ? 'bg-amber-50/25 hover:bg-amber-50/60'
                          : 'hover:bg-slate-50'
                      }`}
                    >
                      <td className="px-3 py-2 font-mono font-bold text-slate-900 whitespace-nowrap">
                        <span className="inline-flex items-center gap-1" dir="ltr">
                          {isExpanded ? (
                            <ChevronUp className="h-3.5 w-3.5 text-orange-700" />
                          ) : (
                            <ChevronDown className="h-3.5 w-3.5 text-slate-400" />
                          )}
                          <span>{d.date}</span>
                          {d.start_time_et && (
                            <span className="text-[10px] text-slate-500">({d.start_time_et})</span>
                          )}
                        </span>
                      </td>

                      <td className="px-2.5 py-2 whitespace-nowrap" dir="ltr">
                        <div className="font-mono font-extrabold text-slate-900">{d.matchup}</div>
                        <div className="text-[10px] text-slate-500">
                          {d.away_full_name} @ {d.home_full_name}
                        </div>
                        {pg && (
                          <div className="font-mono text-[10px] text-slate-700">
                            {d.away_tricode} {pg.away_record} @ {d.home_tricode} {pg.home_record}
                            {pg.win_pct_diff !== null
                              ? ` (Δ${pg.win_pct_diff >= 0 ? '+' : ''}${pg.win_pct_diff.toFixed(1)}%)`
                              : ''}
                          </div>
                        )}
                      </td>

                      <td className="px-2.5 py-2 whitespace-nowrap">
                        <div className="inline-flex items-center gap-1 text-[11px] text-slate-700 font-semibold">
                          <MapPin className="h-3 w-3 text-orange-600 shrink-0" />
                          <span>{d.arena_name}</span>
                        </div>
                        <div dir="ltr" className="font-mono text-[10px] text-slate-500">
                          DEG: {d.deg1}° / {d.deg2}° / {d.deg3}°
                        </div>
                      </td>

                      <td className="px-2.5 py-2 text-center whitespace-nowrap">
                        <div className="inline-flex items-center gap-1">
                          <ResultBadge dir={d.predicted_dir} />
                          <span className="font-mono font-extrabold text-slate-900">
                            {d.predicted_team_tricode ||
                              (d.predicted_dir === 'UP' ? d.home_tricode : d.away_tricode)}
                          </span>
                        </div>
                      </td>

                      <td className="px-2.5 py-2 text-center whitespace-nowrap">
                        <div className="inline-flex flex-col items-center gap-0.5">
                          <span
                            className={`rounded px-2 py-0.5 font-mono text-[10px] font-extrabold ${
                              is3of3
                                ? 'bg-amber-300 text-slate-950'
                                : 'bg-slate-200 text-slate-700'
                            }`}
                          >
                            {is3of3 ? '3/3 ★ کامل' : `2/3 (${d.vote_label || 'اکثریت'})`}
                          </span>
                          {gate && (
                            <span
                              className={`rounded px-1.5 py-0.2 text-[10px] font-extrabold ${
                                gate.is_actionable
                                  ? 'bg-emerald-100 border border-emerald-400 text-emerald-900'
                                  : gate.is_mismatch_veto
                                  ? 'bg-rose-100 border border-rose-400 text-rose-900'
                                  : 'bg-slate-100 border border-slate-300 text-slate-600'
                              }`}
                            >
                              {gate.is_actionable
                                ? '✅ Actionable'
                                : gate.is_mismatch_veto
                                ? '⛔ MISMATCH_VETO'
                                : '⏸️ NO_TRADE'}
                            </span>
                          )}
                        </div>
                      </td>

                      <td
                        dir="ltr"
                        className="px-2.5 py-2 text-center font-mono font-bold text-slate-800 whitespace-nowrap"
                      >
                        {away !== null && away !== undefined && home !== null && home !== undefined
                          ? `${formatPrice(away)} - ${formatPrice(home)}`
                          : '—'}
                      </td>

                      <td className="px-2.5 py-2 text-center whitespace-nowrap">
                        {d.outcome === 'WIN' && (
                          <span className="inline-flex items-center gap-1 text-emerald-700 font-mono font-extrabold text-[11px]">
                            <CheckCircle2 className="h-3.5 w-3.5" /> WIN
                          </span>
                        )}
                        {d.outcome === 'LOSS' && (
                          <span className="inline-flex items-center gap-1 text-rose-600 font-mono font-extrabold text-[11px]">
                            <XCircle className="h-3.5 w-3.5" /> LOSS
                          </span>
                        )}
                        {d.outcome === 'PENDING' && (
                          <span className="inline-flex items-center gap-1 text-sky-700 font-mono font-bold text-[11px]">
                            <Clock className="h-3.5 w-3.5" /> PENDING
                          </span>
                        )}
                      </td>

                      <td
                        className="px-2.5 py-2 text-center font-mono whitespace-nowrap"
                        dir="ltr"
                      >
                        <b className="text-slate-900">{d.final_count}</b>{' '}
                        <span className="text-[11px] text-slate-500">
                          ({d.up_count}U/{d.down_count}D · {d.confidence_pct}%)
                        </span>
                      </td>

                      <td
                        dir="ltr"
                        className="px-3 py-2 font-mono text-[11px] text-slate-600 max-w-xs truncate"
                        title={d.applied_preview}
                      >
                        {d.applied_preview || '—'}
                      </td>

                      <td
                        className="px-2.5 py-2 text-center whitespace-nowrap"
                        onClick={(e) => e.stopPropagation()}
                      >
                        <button
                          type="button"
                          onClick={() => onJumpToManualWithGame(d.date, d.game_id)}
                          className="px-2 py-1 rounded border border-orange-300 bg-orange-50 hover:bg-orange-100 text-orange-950 text-[11px] font-bold inline-flex items-center gap-1"
                        >
                          <Filter className="h-3 w-3" />
                          <span>فیلتر دستی ★</span>
                        </button>
                      </td>
                    </tr>

                    {isExpanded && (
                      <tr className="bg-slate-50/95">
                        <td colSpan={10} className="p-3 border-b-2 border-amber-300 space-y-3">
                          {loadingGameKey === key && !detail ? (
                            <div className="py-4 text-center text-xs text-slate-500">
                              در حال استخراج همزادهای تاریخی بدون نشت داده برای {d.matchup} ({d.date})...
                            </div>
                          ) : detail ? (
                            <div className="space-y-2.5">
                              <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
                                <span className="font-extrabold text-slate-800">
                                  {detail.is_ensemble
                                    ? `آرای اعضای فرمول توافقی (${d.matchup}):`
                                    : `مسیر پله‌به‌پله (${d.matchup}):`}
                                </span>
                                {detail.is_ensemble && detail.ensemble
                                  ? detail.ensemble.members.map((m) => (
                                      <span
                                        key={m.chain_id}
                                        className={`px-2 py-0.5 rounded border font-bold ${
                                          m.pool_status === 'INCLUDED'
                                            ? 'bg-emerald-50 border-emerald-300 text-emerald-900'
                                            : 'bg-slate-100 border-slate-200 text-slate-500'
                                        }`}
                                      >
                                        {m.short_label}: {m.predicted_dir} ({m.confidence_pct}% · N=
                                        {m.final_count})
                                      </span>
                                    ))
                                  : detail.steps.map((s) => (
                                      <span
                                        key={s.step}
                                        dir="ltr"
                                        className={`px-2 py-0.5 rounded border font-mono ${
                                          s.status === 'APPLIED'
                                            ? 'bg-emerald-50 border-emerald-300 text-emerald-900 font-bold'
                                            : 'bg-white border-slate-200 text-slate-400 line-through'
                                        }`}
                                      >
                                        #{s.step} {s.excel_letter}:{s.name}={s.applied_value} (
                                        {s.before_count}➔{s.after_count})
                                      </span>
                                    ))}
                              </div>

                              <div className="rounded-lg border border-slate-200 bg-white overflow-x-auto max-h-64">
                                <table className="w-full text-[11px] text-right" dir="rtl">
                                  <thead className="bg-slate-100 border-b border-slate-200 font-mono text-[10px] text-slate-600 sticky top-0">
                                    <tr>
                                      <th className="px-2 py-1.5 text-center">#</th>
                                      <th className="px-2 py-1.5">DATE</th>
                                      <th className="px-2 py-1.5">MATCHUP</th>
                                      <th className="px-2 py-1.5 text-center">SCORE (A-H)</th>
                                      <th className="px-2 py-1.5 text-center">MARGIN</th>
                                      <th className="px-2 py-1.5 text-center">RESULT</th>
                                      <th className="px-2 py-1.5 text-center">PRIM-1..4</th>
                                      <th className="px-2 py-1.5 text-center">FINAL-1..4</th>
                                      <th className="px-2 py-1.5 text-center">GEO-FIG</th>
                                      <th className="px-2 py-1.5 text-center">BCD</th>
                                    </tr>
                                  </thead>
                                  <tbody className="divide-y divide-slate-100">
                                    {detail.final_rows.map((r) => (
                                      <tr key={r.game_id || r.row_order} className="hover:bg-slate-50">
                                        <td className="px-2 py-1 text-center font-mono text-slate-400">
                                          {r.row_order}
                                        </td>
                                        <td className="px-2 py-1 font-mono font-bold text-slate-800">
                                          {r.date}
                                        </td>
                                        <td
                                          dir="ltr"
                                          className="px-2 py-1 font-mono font-bold text-slate-800"
                                        >
                                          {r.matchup || '—'}
                                        </td>
                                        <td
                                          dir="ltr"
                                          className="px-2 py-1 text-center font-mono font-semibold"
                                        >
                                          {formatPrice(r.open_price)} - {formatPrice(r.close_price)}
                                        </td>
                                        <td
                                          dir="ltr"
                                          className={`px-2 py-1 text-center font-mono font-bold ${
                                            (r.price_change || 0) >= 0
                                              ? 'text-emerald-700'
                                              : 'text-rose-600'
                                          }`}
                                        >
                                          {r.price_change !== null
                                            ? `${r.price_change >= 0 ? '+' : ''}${Math.round(
                                                r.price_change
                                              )}`
                                            : '—'}
                                        </td>
                                        <td className="px-2 py-1 text-center">
                                          <ResultBadge dir={r.actual_dir} />
                                        </td>
                                        <td className="px-2 py-1 text-center whitespace-nowrap">
                                          {r.prim.map((v, i) => (
                                            <span key={i} className="inline-block mx-0.5">
                                              <ElementCell value={v} />
                                            </span>
                                          ))}
                                        </td>
                                        <td className="px-2 py-1 text-center whitespace-nowrap">
                                          {r.final.map((v, i) => (
                                            <span key={i} className="inline-block mx-0.5">
                                              <ElementCell value={v} />
                                            </span>
                                          ))}
                                        </td>
                                        <td className="px-2 py-1 text-center font-mono font-bold text-violet-700">
                                          {r.geo_fig}
                                        </td>
                                        <td
                                          dir="ltr"
                                          className="px-2 py-1 text-center font-mono font-bold text-sky-800"
                                        >
                                          {r.cells?.BCD_Phase || '—'}
                                        </td>
                                      </tr>
                                    ))}
                                  </tbody>
                                </table>
                              </div>
                            </div>
                          ) : null}
                        </td>
                      </tr>
                    )}
                  </React.Fragment>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>
    );
  };

  return (
    <div className="flex flex-col gap-3">
      {/* Top Controls & Actionable / NO_TRADE / 3/3 / 2/3 Tier Filter Bar */}
      <section className="p-3.5 bg-white border border-slate-200 rounded-xl shadow-xs space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <div className="flex items-center gap-1.5 font-extrabold text-slate-900">
              <CalendarDays className={`h-4 w-4 ${isTricode ? 'text-indigo-700' : 'text-orange-600'}`} />
              <span>
                کارنامه تاریخی مسابقات NBA به تفکیک سیگنال خالص (Actionable)، گیت NO_TRADE، ۳/۳ ★ و ۲/۳ ({timeframe})
              </span>
            </div>

            <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-emerald-50 text-emerald-800 border border-emerald-300 font-extrabold text-[11px]">
              <ShieldCheck className="h-3.5 w-3.5 text-emerald-600" />
              <span>Walk-Forward (Game_Date_ET &lt; Target)</span>
            </span>

            {actSig && (
              <span className="px-2.5 py-0.5 rounded bg-emerald-600 text-white font-mono font-extrabold">
                ✅ Actionable: {actSig.wins}/{actSig.games} ({actSig.win_rate_pct}%)
              </span>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {/* Tier Filter Pills: ALL vs ACTIONABLE vs NO_TRADE vs 3/3 vs 2/3 */}
            <div className="inline-flex rounded-md border border-slate-300 overflow-hidden text-xs">
              {(
                [
                  ['ALL', 'همه بازی‌ها'],
                  ['ACTIONABLE', '✅ سیگنال خالص'],
                  ['NO_TRADE', '⛔ NO_TRADE'],
                  ['3/3', 'فقط ۳/۳ ★'],
                  ['2/3', 'فقط ۲/۳'],
                ] as const
              ).map(([tfKey, lbl]) => (
                <button
                  key={tfKey}
                  type="button"
                  data-testid={`weekly-tier-filter-${tfKey}`}
                  onClick={() => setTierFilter(tfKey)}
                  className={`px-2.5 py-1 font-extrabold transition ${
                    tierFilter === tfKey
                      ? 'bg-amber-400 text-slate-950'
                      : 'bg-white text-slate-600 hover:bg-slate-50'
                  }`}
                >
                  {lbl}
                </button>
              ))}
            </div>

            <div className="flex rounded-md border border-slate-300 overflow-hidden text-xs">
              {windowPills.map((w) => (
                <button
                  key={w.id}
                  id={`weekly-window-${w.id}`}
                  type="button"
                  onClick={() => onChangeWindowRange(w.id)}
                  className={`px-2.5 py-1 font-bold transition ${
                    windowRange === w.id
                      ? isTricode
                        ? 'bg-indigo-700 text-white'
                        : 'bg-orange-600 text-white'
                      : 'bg-white text-slate-600 hover:bg-slate-50'
                  }`}
                >
                  {w.label}
                </button>
              ))}
            </div>

            <label className="flex items-center gap-1.5 text-xs font-semibold text-slate-700 cursor-pointer bg-slate-50 border border-slate-200 rounded-md px-2.5 py-1">
              <input
                type="checkbox"
                checked={includePending52}
                onChange={onTogglePending52}
                className="accent-orange-600"
              />
              <span>بازی‌های آینده PENDING ({pendingCount})</span>
            </label>
          </div>
        </div>

        {/* Direct Actionable vs NO_TRADE vs 3/3 vs 2/3 vs Raw Total Scorecard Strip */}
        {summary && (
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-2.5 pt-1">
            <div
              data-testid="weekly-kpi-actionable"
              className="rounded-lg border-2 border-emerald-400 bg-emerald-50/85 px-3 py-2 flex items-center justify-between"
            >
              <div>
                <div className="text-xs font-extrabold text-emerald-950">
                  ✅ سیگنال خالص (Actionable)
                </div>
                <div className="text-[11px] font-mono text-emerald-900" dir="ltr">
                  {actSig?.wins ?? 0}W / {actSig?.losses ?? 0}L (N={actSig?.games ?? 0} ·{' '}
                  {actSig?.coverage_pct ?? 0}%)
                </div>
              </div>
              <div className="font-mono text-xl font-extrabold text-emerald-900">
                {actSig && actSig.games > 0 ? `${actSig.win_rate_pct}%` : '—'}
              </div>
            </div>

            <div
              data-testid="weekly-kpi-notrade"
              className="rounded-lg border border-rose-300 bg-rose-50/75 px-3 py-2 flex items-center justify-between"
            >
              <div>
                <div className="text-xs font-extrabold text-rose-950">
                  ⛔ گیت NO_TRADE / وتو
                </div>
                <div className="text-[11px] text-rose-900">
                  دفع <b className="font-mono">{ntSig?.avoided_losses ?? 0}</b> باخت | وتو:{' '}
                  <b className="font-mono">{ntSig?.mismatch_veto_games ?? 0}</b>
                </div>
              </div>
              <div className="font-mono text-xl font-extrabold text-rose-800">
                {ntSig?.games ?? 0}
              </div>
            </div>

            <div className="rounded-lg border border-amber-300 bg-amber-50/80 px-3 py-2 flex items-center justify-between">
              <div>
                <div className="text-xs font-extrabold text-amber-950">
                  توافق کامل ۳/۳ ★
                </div>
                <div className="text-[11px] font-mono text-amber-900" dir="ltr">
                  {tier3?.wins ?? 0}W / {tier3?.losses ?? 0}L (N={tier3?.games ?? 0})
                </div>
              </div>
              <div className="font-mono text-xl font-extrabold text-amber-950">
                {tier3 && tier3.games > 0 ? `${tier3.win_rate_pct}%` : '—'}
              </div>
            </div>

            <div className="rounded-lg border border-sky-200 bg-sky-50/80 px-3 py-2 flex items-center justify-between">
              <div>
                <div className="text-xs font-extrabold text-sky-950">توافق اکثریت ۲/۳</div>
                <div className="text-[11px] font-mono text-sky-900" dir="ltr">
                  {tier2?.wins ?? 0}W / {tier2?.losses ?? 0}L (N={tier2?.games ?? 0})
                </div>
              </div>
              <div className="font-mono text-xl font-extrabold text-sky-900">
                {tier2 && tier2.games > 0 ? `${tier2.win_rate_pct}%` : '—'}
              </div>
            </div>

            <div className="rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 flex items-center justify-between">
              <div>
                <div className="text-xs font-extrabold text-slate-900">کل خام تسویه‌شده</div>
                <div className="text-[11px] font-mono text-slate-600" dir="ltr">
                  {summary.settled_wins}W / {summary.settled_losses}L (N={summary.settled_days})
                </div>
              </div>
              <div className="font-mono text-xl font-extrabold text-slate-900">
                {summary.overall_win_rate_pct}%
              </div>
            </div>
          </div>
        )}
      </section>

      {/* Box 1: Month-by-Month Rollup */}
      {monthly.length > 0 && (
        <CollapsibleBox
          storageKey="tab3_monthly_rollup"
          defaultExpanded={false}
          bodyClassName="p-0 border-t border-slate-200"
          icon={<Layers className="h-4 w-4 text-indigo-700" />}
          title={`خلاصه کارنامه ماه‌به‌ماه به تفکیک ۳/۳ و ۲/۳ (${monthly.length} ماه)`}
          summaryPills={
            <span className="px-2 py-0.5 rounded bg-slate-100 text-slate-700 border border-slate-200 font-mono font-bold ltr-num">
              {monthly[0]?.month} .. {monthly[monthly.length - 1]?.month}
            </span>
          }
        >
          <div className="overflow-x-auto">
            <table className="w-full text-xs font-mono" dir="ltr">
              <thead className="bg-slate-100 border-b border-slate-200 text-slate-600 text-[10px] font-bold">
                <tr>
                  <th className="px-3 py-2 text-left">MONTH</th>
                  <th className="px-3 py-2 text-center">GAMES</th>
                  <th className="px-3 py-2 text-center text-emerald-700">WIN</th>
                  <th className="px-3 py-2 text-center text-rose-600">LOSS</th>
                  <th className="px-3 py-2 text-center">OVERALL WIN %</th>
                  <th className="px-3 py-2 text-center text-amber-800">3/3 ★ WIN %</th>
                  <th className="px-3 py-2 text-center text-sky-800">2/3 WIN %</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {monthly.map((m) => (
                  <tr key={m.month} className="hover:bg-slate-50">
                    <td className="px-3 py-1.5 font-bold text-slate-900">{m.month}</td>
                    <td className="px-3 py-1.5 text-center">{m.days}</td>
                    <td className="px-3 py-1.5 text-center font-bold text-emerald-700">{m.wins}</td>
                    <td className="px-3 py-1.5 text-center font-bold text-rose-600">{m.losses}</td>
                    <td className="px-3 py-1.5 text-center font-extrabold text-slate-900">
                      {m.win_rate_pct}%
                    </td>
                    <td className="px-3 py-1.5 text-center font-bold text-amber-900">
                      {m.games_3of3 ? `${m.win_rate_3of3_pct}% (${m.wins_3of3}/${m.games_3of3})` : '—'}
                    </td>
                    <td className="px-3 py-1.5 text-center font-bold text-sky-900">
                      {m.games_2of3 ? `${m.win_rate_2of3_pct}% (${m.wins_2of3}/${m.games_2of3})` : '—'}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </CollapsibleBox>
      )}

      {/* Box 2: Upcoming PENDING Games */}
      {includePending52 && pendingWeekBlocks.length > 0 && (
        <CollapsibleBox
          storageKey="tab3_pending_schedule"
          defaultExpanded={true}
          className="rounded-xl border border-sky-200 bg-sky-50/35 shadow-xs overflow-hidden"
          headerClassName="px-3.5 py-2.5 bg-sky-50/90 hover:bg-sky-100/70 transition-colors"
          bodyClassName="p-3 border-t border-sky-200/80 space-y-3"
          icon={<Clock className="h-4 w-4 text-sky-700" />}
          title={`برنامه بازی‌های آینده PENDING فصل NBA (${timeframe})`}
          summaryPills={
            summary ? (
              <>
                <span className="px-2 py-0.5 rounded bg-sky-100 text-sky-950 border border-sky-300 font-mono font-bold ltr-num">
                  {summary.pending_up} Home(UP) / {summary.pending_down} Away(DOWN)
                </span>
                <span className="px-2 py-0.5 rounded bg-amber-100 text-amber-950 border border-amber-300 font-mono font-bold ltr-num">
                  3/3 آینده: {tier3?.pending_games ?? 0}
                </span>
              </>
            ) : null
          }
        >
          {pendingWeekBlocks.map((wk) => renderWeekCard(wk, 'pending_only'))}
        </CollapsibleBox>
      )}

      {/* Box 3: Historical Settled Scorecard Table */}
      <CollapsibleBox
        storageKey="tab3_settled_history"
        defaultExpanded={true}
        bodyClassName="p-3 border-t border-slate-200/80 space-y-3 bg-slate-50/40"
        icon={<History className="h-4 w-4 text-emerald-700" />}
        title={`کارنامه تاریخی بازی‌های تسویه‌شده NBA (${timeframe} · Walk-Forward بدون نشت داده)`}
        summaryPills={
          summary ? (
            <span className="px-2 py-0.5 rounded bg-slate-900 text-amber-300 font-mono font-extrabold ltr-num">
              {summary.settled_wins}/{summary.settled_days} WIN ({summary.overall_win_rate_pct}%)
            </span>
          ) : null
        }
      >
        {settledWeekBlocks.map((wk) =>
          renderWeekCard(wk, includePending52 ? 'settled_only' : 'all')
        )}
      </CollapsibleBox>
    </div>
  );
};
