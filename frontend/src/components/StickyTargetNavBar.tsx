import React, { useMemo, useState } from 'react';
import { CalendarCheck2, Compass, FastForward, MapPin, Search, Star, Trophy } from 'lucide-react';
import { AutoRunResponse, DatasetAudit, GematriaMode, NBAGameSummary } from '../types';
import { FormulaConsensusBadge } from './FormulaConsensusBadge';
import { formatPrice } from './TableBadges';

interface Props {
  timeframe?: GematriaMode;
  audit: DatasetAudit | null;
  targetDate: string;
  onChangeTargetDate: (nextDate: string) => void;
  targetGameId?: string;
  onChangeTargetGameId?: (nextGameId: string) => void;
  liveAuto: AutoRunResponse | null;
  activeChainId?: string | null;
  onSelectChainId?: (chainId: string) => void;
}

const DAY_FA: Record<string, string> = {
  MONDAY: 'دوشنبه (MON)',
  TUESDAY: 'سه‌شنبه (TUE)',
  WEDNESDAY: 'چهارشنبه (WED)',
  THURSDAY: 'پنجشنبه (THU)',
  FRIDAY: 'جمعه (FRI)',
  SATURDAY: 'شنبه (SAT)',
  SUNDAY: 'یکشنبه (SUN)',
};

export const StickyTargetNavBar: React.FC<Props> = ({
  timeframe = 'FULL_NAME',
  audit,
  targetDate,
  onChangeTargetDate,
  targetGameId = '',
  onChangeTargetGameId,
  liveAuto,
  activeChainId,
  onSelectChainId,
}) => {
  const [jumpQuery, setJumpQuery] = useState<string>('');
  const isTricode = timeframe === 'TRICODE';

  const dates = useMemo(() => audit?.dates || [], [audit?.dates]);
  const curIdx = dates.findIndex((d) => d.date === targetDate);

  const gamesOnDate: NBAGameSummary[] = useMemo(() => {
    const fromAudit = audit?.games_by_date?.[targetDate];
    if (fromAudit && fromAudit.length > 0) return fromAudit;
    return liveAuto?.games_on_date || [];
  }, [audit?.games_by_date, targetDate, liveAuto?.games_on_date]);

  const effectiveGameId =
    targetGameId && gamesOnDate.some((g) => g.game_id === targetGameId)
      ? targetGameId
      : liveAuto?.target_game_id || gamesOnDate[0]?.game_id || '';

  const curGameIdx = gamesOnDate.findIndex((g) => g.game_id === effectiveGameId);

  const stepDateBy = (delta: number) => {
    if (!dates.length) return;
    const base = curIdx >= 0 ? curIdx : dates.length - 1;
    const nxt = Math.max(0, Math.min(dates.length - 1, base + delta));
    onChangeTargetDate(dates[nxt].date);
  };

  const stepGameBy = (delta: number) => {
    if (!gamesOnDate.length || !onChangeTargetGameId) return;
    const base = curGameIdx >= 0 ? curGameIdx : 0;
    const nxt = Math.max(0, Math.min(gamesOnDate.length - 1, base + delta));
    onChangeTargetGameId(gamesOnDate[nxt].game_id);
  };

  const matchedJump = useMemo(() => {
    const q = jumpQuery.trim().toLowerCase();
    if (!q) return null;
    // Match date directly first
    const byDate = dates.find(
      (d) => d.date.toLowerCase().includes(q) || d.weekday.toLowerCase().includes(q)
    );
    if (byDate) return { date: byDate.date, game_id: '' };

    // Match team tricode / matchup across games_by_date (most recent first)
    const map = audit?.games_by_date || {};
    const sortedDates = Object.keys(map).sort().reverse();
    for (const dt of sortedDates) {
      const g = (map[dt] || []).find(
        (item) =>
          item.matchup.toLowerCase().includes(q) ||
          item.away_full_name.toLowerCase().includes(q) ||
          item.home_full_name.toLowerCase().includes(q) ||
          item.game_id.toLowerCase().includes(q)
      );
      if (g) return { date: dt, game_id: g.game_id, label: `${dt} · ${g.matchup}` };
    }
    return null;
  }, [jumpQuery, dates, audit?.games_by_date]);

  const applyJump = () => {
    if (!matchedJump) return;
    onChangeTargetDate(matchedJump.date);
    if (matchedJump.game_id && onChangeTargetGameId) {
      onChangeTargetGameId(matchedJump.game_id);
    }
    setJumpQuery('');
  };

  const handleJumpEnter = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'Enter' && matchedJump) {
      applyJump();
    }
  };

  const tRow = liveAuto?.target_row;
  const selectedGame = gamesOnDate.find((g) => g.game_id === effectiveGameId) || null;
  const dayLabel = tRow?.day ? DAY_FA[tRow.day] || tRow.day : '';
  const bcdVal = tRow?.cells?.BCD_Phase || '';
  const matchupLabel = tRow?.matchup || selectedGame?.matchup || '';
  const arenaLabel = tRow?.arena_name || selectedGame?.arena_name || '';
  const arenaTz = tRow?.arena_tz || selectedGame?.arena_tz || '';
  const startEt = tRow?.start_time_et || selectedGame?.start_time_et || '';
  const deg1 = tRow?.deg1 ?? selectedGame?.deg1;
  const deg2 = tRow?.deg2 ?? selectedGame?.deg2;
  const deg3 = tRow?.deg3 ?? selectedGame?.deg3;
  const ascDeg = tRow?.asc_deg ?? selectedGame?.asc_deg;
  const mcDeg = tRow?.mc_deg ?? selectedGame?.mc_deg;
  const awayScore = tRow?.away_score ?? tRow?.open_price ?? selectedGame?.away_score ?? null;
  const homeScore = tRow?.home_score ?? tRow?.close_price ?? selectedGame?.home_score ?? null;
  const awayTri = tRow?.away_tricode || selectedGame?.away_tricode || 'AWAY';
  const homeTri = tRow?.home_tricode || selectedGame?.home_tricode || 'HOME';

  const lastSettled = audit?.last_settled_date;
  const firstPending = audit?.first_pending_date;
  const minDate = audit?.min_date || '2020-10-01';
  const maxDate = audit?.max_date || '2028-06-30';

  return (
    <section
      id="sticky-target-nav-bar"
      data-testid="sticky-target-nav-bar"
      className={`sticky top-1.5 z-30 rounded-xl border text-slate-100 px-3 py-2 shadow-md backdrop-blur-md space-y-1.5 ${
        isTricode ? 'border-indigo-500/70 bg-slate-900/95' : 'border-orange-500/65 bg-slate-900/95'
      }`}
    >
      {/* Row 1: Date Steppers + Last Settled / First Pending + Date Input + Multi-Game Matchup Selector + Quick Search */}
      <div className="flex flex-wrap items-center gap-1.5">
        <div className="inline-flex items-center rounded-md border border-slate-700 bg-slate-800/90 p-0.5 gap-0.5">
          <button
            id="btn-step-prev-week"
            type="button"
            onClick={() => stepDateBy(-7)}
            disabled={curIdx <= 0}
            className="h-7 px-2 rounded text-[11px] font-bold text-slate-200 hover:bg-slate-700 hover:text-amber-300 disabled:opacity-35 whitespace-nowrap"
            title="۷ شب بازی قبل"
          >
            ⏪ ۷ شب قبل
          </button>

          <button
            id="btn-step-prev-day"
            type="button"
            onClick={() => stepDateBy(-1)}
            disabled={curIdx <= 0}
            className="h-7 px-2 rounded text-[11px] font-bold text-slate-100 hover:bg-slate-700 hover:text-amber-300 border-x border-slate-700/80 disabled:opacity-35 whitespace-nowrap"
          >
            ◀ شب قبل
          </button>

          <button
            id="btn-step-next-day"
            type="button"
            onClick={() => stepDateBy(1)}
            disabled={curIdx === -1 || curIdx >= dates.length - 1}
            className="h-7 px-2 rounded text-[11px] font-bold text-slate-100 hover:bg-slate-700 hover:text-amber-300 border-l border-slate-700/80 disabled:opacity-35 whitespace-nowrap"
          >
            شب بعد ▶
          </button>

          <button
            id="btn-step-next-week"
            type="button"
            onClick={() => stepDateBy(7)}
            disabled={curIdx === -1 || curIdx >= dates.length - 1}
            className="h-7 px-2 rounded text-[11px] font-bold text-slate-200 hover:bg-slate-700 hover:text-amber-300 disabled:opacity-35 whitespace-nowrap"
            title="۷ شب بازی بعد"
          >
            ۷ شب بعد ⏩
          </button>
        </div>

        {lastSettled && (
          <button
            id="btn-jump-last-settled"
            type="button"
            onClick={() => onChangeTargetDate(lastSettled)}
            className={`h-7 px-2.5 rounded-md text-[11px] font-bold flex items-center gap-1 border transition-colors whitespace-nowrap ${
              targetDate === lastSettled
                ? 'bg-orange-400 text-slate-950 border-orange-300'
                : 'bg-slate-800 hover:bg-slate-700 text-orange-300 border-orange-500/50'
            }`}
          >
            <CalendarCheck2 className="h-3.5 w-3.5" />
            <span>آخرین شب تسویه</span>
            <span dir="ltr" className="font-mono text-[10px] hidden sm:inline">
              {lastSettled}
            </span>
          </button>
        )}

        {firstPending && (
          <button
            id="btn-jump-first-pending"
            type="button"
            onClick={() => onChangeTargetDate(firstPending)}
            className={`h-7 px-2.5 rounded-md text-[11px] font-bold flex items-center gap-1 border transition-colors whitespace-nowrap ${
              targetDate === firstPending
                ? 'bg-sky-400 text-slate-950 border-sky-300'
                : 'bg-slate-800 hover:bg-slate-700 text-sky-300 border-sky-500/50'
            }`}
          >
            <FastForward className="h-3.5 w-3.5" />
            <span>اولین شب PENDING</span>
            <span dir="ltr" className="font-mono text-[10px] hidden sm:inline">
              {firstPending}
            </span>
          </button>
        )}

        {/* Exact Target Date Input */}
        <div className="flex items-center gap-1">
          <span className="text-[11px] font-bold text-amber-300 flex items-center gap-0.5">
            <Star className="h-3 w-3 fill-amber-400 text-amber-400" />
            <span>تاریخ هدف:</span>
          </span>
          <input
            id="global-target-date-picker"
            dir="ltr"
            type="date"
            min={minDate}
            max={maxDate}
            value={targetDate}
            onChange={(e) => e.target.value && onChangeTargetDate(e.target.value)}
            className="h-7 rounded-md border border-orange-400/70 bg-slate-800 px-2 text-[11px] font-mono font-bold text-amber-100 focus:outline-none focus:ring-1 focus:ring-orange-400"
          />
        </div>

        {/* Multi-Game Target Matchup Selector (`AWAY @ HOME`) */}
        {gamesOnDate.length > 0 && onChangeTargetGameId && (
          <div className="inline-flex items-center gap-1 rounded-md border border-amber-400/60 bg-slate-800/95 px-1.5 py-0.5">
            <Trophy className="h-3.5 w-3.5 text-amber-400 shrink-0" />
            <span className="text-[11px] font-bold text-amber-200 whitespace-nowrap">
              مسابقه هدف ({gamesOnDate.length}):
            </span>
            <button
              type="button"
              onClick={() => stepGameBy(-1)}
              disabled={curGameIdx <= 0}
              title="بازی قبلی همین شب"
              className="h-6 px-1.5 rounded bg-slate-700/80 hover:bg-slate-600 text-[10px] font-bold text-slate-100 disabled:opacity-30"
            >
              ◀
            </button>
            <select
              id="target-game-select"
              data-testid="target-game-select"
              dir="ltr"
              value={effectiveGameId}
              onChange={(e) => onChangeTargetGameId(e.target.value)}
              className="h-6 rounded bg-slate-900 border border-slate-600 px-2 font-mono text-[11px] font-extrabold text-white focus:outline-none focus:border-amber-400 max-w-[260px]"
            >
              {gamesOnDate.map((g, idx) => {
                const scoreTxt =
                  g.actual_dir === 'UP' || g.actual_dir === 'DOWN'
                    ? `${g.away_score ?? 0}-${g.home_score ?? 0} (${g.actual_dir})`
                    : g.start_time_et || 'PENDING';
                return (
                  <option key={g.game_id} value={g.game_id}>
                    #{idx + 1} {g.matchup} · {scoreTxt}
                  </option>
                );
              })}
            </select>
            <button
              type="button"
              onClick={() => stepGameBy(1)}
              disabled={curGameIdx === -1 || curGameIdx >= gamesOnDate.length - 1}
              title="بازی بعدی همین شب"
              className="h-6 px-1.5 rounded bg-slate-700/80 hover:bg-slate-600 text-[10px] font-bold text-slate-100 disabled:opacity-30"
            >
              ▶
            </button>
          </div>
        )}

        {/* Quick Date or Team Jump Search */}
        <div className="relative w-[170px] sm:w-[200px]">
          <Search className="h-3 w-3 text-amber-400 absolute left-2 top-1/2 -translate-y-1/2 pointer-events-none" />
          <input
            id="input-target-quick-jump"
            dir="ltr"
            type="text"
            value={jumpQuery}
            onChange={(e) => setJumpQuery(e.target.value)}
            onKeyDown={handleJumpEnter}
            placeholder="پرش تاریخ یا تیم (LAL @ BOS) ↵"
            className="h-7 w-full rounded-md border border-slate-600 bg-slate-800/90 pl-7 pr-2 text-[11px] font-mono text-slate-100 placeholder:text-slate-400 focus:outline-none focus:ring-1 focus:ring-amber-400"
          />
        </div>

        {matchedJump && (
          <button
            type="button"
            onClick={applyJump}
            className="h-7 px-2 rounded-md bg-amber-400 hover:bg-amber-300 text-slate-950 text-[11px] font-mono font-extrabold"
          >
            پرش به {matchedJump.label || matchedJump.date}
          </button>
        )}
      </div>

      {/* Row 2: Selected NBA Game Astrological, Gematria & Signal Summary Strip */}
      {liveAuto && (
        <div
          data-testid="sticky-live-target-badge"
          className="flex flex-wrap items-center justify-between gap-2 pt-1 border-t border-slate-800 text-[11px] font-mono"
        >
          <div className="flex flex-wrap items-center gap-1.5">
            <span
              dir="ltr"
              className="inline-flex items-center gap-1 rounded bg-orange-400/20 border border-orange-400/45 px-2 py-0.5 font-bold text-amber-200"
            >
              ★ {liveAuto.target_date}
              {startEt ? ` · ${startEt}` : ''}
            </span>

            {matchupLabel && (
              <span
                dir="ltr"
                data-testid="sticky-target-matchup"
                className="rounded bg-amber-400 text-slate-950 px-2 py-0.5 font-extrabold"
              >
                🏀 {matchupLabel}
              </span>
            )}

            {arenaLabel && (
              <span
                dir="ltr"
                className="inline-flex items-center gap-1 rounded bg-slate-800 border border-slate-700 px-2 py-0.5 text-slate-200 font-sans font-semibold"
                title={arenaTz ? `Timezone: ${arenaTz}` : undefined}
              >
                <MapPin className="h-3 w-3 text-orange-400 shrink-0" />
                <span>{arenaLabel}</span>
                {arenaTz && <span className="font-mono text-[10px] text-slate-400">({arenaTz})</span>}
              </span>
            )}

            {dayLabel && (
              <span className="rounded bg-slate-800 border border-slate-700 px-2 py-0.5 font-sans font-bold text-slate-200">
                {dayLabel}
              </span>
            )}

            {deg1 !== undefined && deg2 !== undefined && deg3 !== undefined && (
              <span
                dir="ltr"
                data-testid="sticky-gematria-degrees"
                className={`rounded border px-2 py-0.5 font-extrabold ${
                  isTricode
                    ? 'bg-indigo-950/90 border-indigo-400/50 text-indigo-200'
                    : 'bg-orange-950/90 border-orange-400/50 text-orange-200'
                }`}
                title={`حالت جمتریا: ${timeframe} | DEG1=Home (${homeTri}), DEG2=Away (${awayTri}), DEG3=(Home+Away) mod 360`}
              >
                {timeframe}: DEG1={deg1}° · DEG2={deg2}° · DEG3={deg3}°
              </span>
            )}

            {(ascDeg !== undefined || mcDeg !== undefined) && (
              <span
                dir="ltr"
                className="inline-flex items-center gap-1 rounded bg-slate-800 border border-slate-700 px-2 py-0.5 text-cyan-200 font-bold"
              >
                <Compass className="h-3 w-3 text-cyan-400" />
                <span>
                  ASC {ascDeg !== undefined ? `${ascDeg.toFixed(1)}°` : '—'} · MC{' '}
                  {mcDeg !== undefined ? `${mcDeg.toFixed(1)}°` : '—'}
                </span>
              </span>
            )}

            {tRow?.geo_fig && (
              <span
                dir="ltr"
                className="rounded bg-slate-800 border border-slate-700 px-2 py-0.5 text-fuchsia-300 tracking-widest font-bold"
              >
                GEO: {tRow.geo_fig}
              </span>
            )}

            {bcdVal && (
              <span
                dir="ltr"
                className="rounded bg-slate-800 border border-slate-700 px-2 py-0.5 text-sky-300 font-bold"
              >
                BCD: {bcdVal}
              </span>
            )}

            {/* Live Smart Narrowing Signal Pill (UP = Home Win, DOWN = Away Win) */}
            <div
              dir="ltr"
              className="inline-flex items-center gap-1.5 rounded bg-slate-800/90 border border-slate-700 px-2.5 py-0.5"
            >
              <span
                className={`rounded px-1.5 py-0.2 text-[10px] font-extrabold font-sans ${
                  liveAuto.predicted_dir === 'UP'
                    ? 'bg-emerald-500 text-slate-950'
                    : 'bg-rose-500 text-white'
                }`}
              >
                {liveAuto.predicted_dir === 'UP'
                  ? `UP · برد میزبان (${homeTri})`
                  : `DOWN · برد میهمان (${awayTri})`}
              </span>
              <span className="font-bold text-slate-100">{liveAuto.win_rate_pct}%</span>
              <span className="text-slate-400">
                (N={liveAuto.final_count}: {liveAuto.up_count}U/{liveAuto.down_count}D)
              </span>
            </div>

            {/* Final Score Badge (when settled) */}
            {awayScore !== null && homeScore !== null && liveAuto.outcome !== 'PENDING' && (
              <span
                dir="ltr"
                className="rounded bg-slate-800 border border-slate-600 px-2 py-0.5 font-extrabold text-white tabular-nums"
                title="نتیجه نهایی رسمی NBA (Away - Home)"
              >
                {awayTri} {formatPrice(awayScore)} - {formatPrice(homeScore)} {homeTri}
              </span>
            )}

            <span
              data-testid="sticky-live-outcome"
              className={`rounded px-2 py-0.5 text-[10px] font-extrabold ${
                liveAuto.outcome === 'WIN'
                  ? 'bg-emerald-500/25 text-emerald-200 border border-emerald-400/50'
                  : liveAuto.outcome === 'LOSS'
                  ? 'bg-rose-500/25 text-rose-200 border border-rose-400/50'
                  : 'bg-sky-500/25 text-sky-200 border border-sky-400/50'
              }`}
            >
              {liveAuto.outcome === 'PENDING'
                ? 'PENDING ⏳ (بازی آینده)'
                : liveAuto.outcome === 'WIN'
                ? `WIN ✓ (${liveAuto.actual_dir})`
                : `LOSS ✗ (${liveAuto.actual_dir})`}
            </span>

            {liveAuto.signal_gate && (
              <span
                data-testid="sticky-signal-gate-badge"
                className={`rounded px-2 py-0.5 text-[10px] font-sans font-extrabold border ${
                  liveAuto.signal_gate.is_actionable
                    ? 'bg-emerald-500/25 text-emerald-200 border-emerald-400/60'
                    : liveAuto.signal_gate.is_mismatch_veto
                    ? 'bg-rose-600/35 text-rose-100 border-rose-400/70'
                    : 'bg-amber-500/25 text-amber-200 border-amber-400/60'
                }`}
              >
                {liveAuto.signal_gate.badge_fa}
              </span>
            )}

            {liveAuto.pregame_team_strength && (
              <span
                dir="ltr"
                data-testid="sticky-pregame-record-badge"
                className="rounded bg-slate-800 border border-slate-700 px-2 py-0.5 text-[10px] font-mono font-bold text-slate-200"
                title="رکورد فصل جاری دو تیم پیش از این مسابقه (Game_Date_ET < Target درون همین فصل)"
              >
                Pre-Game: {awayTri} {liveAuto.pregame_team_strength.away_record}
                {liveAuto.pregame_team_strength.away_win_pct !== null
                  ? ` (${liveAuto.pregame_team_strength.away_win_pct.toFixed(0)}%)`
                  : ''}{' '}
                @ {homeTri} {liveAuto.pregame_team_strength.home_record}
                {liveAuto.pregame_team_strength.home_win_pct !== null
                  ? ` (${liveAuto.pregame_team_strength.home_win_pct.toFixed(0)}%)`
                  : ''}
                {liveAuto.pregame_team_strength.win_pct_diff !== null
                  ? ` · Δ${liveAuto.pregame_team_strength.win_pct_diff >= 0 ? '+' : ''}${liveAuto.pregame_team_strength.win_pct_diff.toFixed(1)}%`
                  : ''}
              </span>
            )}

            {liveAuto.formula_consensus && (
              <FormulaConsensusBadge
                consensus={liveAuto.formula_consensus}
                activeChainId={activeChainId}
                onSelectChainId={onSelectChainId}
                variant="dark"
              />
            )}
          </div>

          <span className="text-[10px] text-slate-400 font-sans">
            شب #{curIdx >= 0 ? curIdx + 1 : '—'} از {dates.length.toLocaleString()} شب فصل · بازی{' '}
            {curGameIdx >= 0 ? curGameIdx + 1 : 1}/{Math.max(1, gamesOnDate.length)}
          </span>
        </div>
      )}
    </section>
  );
};
