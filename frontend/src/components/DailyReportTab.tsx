import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  Award,
  BarChart3,
  Download,
  Flame,
  Layers,
  MapPin,
  RefreshCw,
  Search,
  ShieldCheck,
  Trophy,
} from 'lucide-react';
import { api } from '../api';
import {
  AnalyticsModeSummary,
  AnalyticsReportResponse,
  ComboSimulatorModeResult,
  GematriaMode,
  NBATeamAuditItem,
} from '../types';
import { CollapsibleBox } from './CollapsibleBox';

interface Props {
  fullnameChainId?: string;
  tricodeChainId?: string;
  onJumpToTargetDate: (mode: GematriaMode, date: string) => void;
  onNotify: (msg: string, isError?: boolean) => void;
}

type ComboSimTab = 'FULL_NAME' | 'TRICODE' | 'DUAL_3OF3';

export const DailyReportTab: React.FC<Props> = ({
  fullnameChainId,
  tricodeChainId,
  onJumpToTargetDate,
  onNotify,
}) => {
  const [windowKey, setWindowKey] = useState<string>('all');
  const [report, setReport] = useState<AnalyticsReportResponse | null>(null);
  const [fallbackTeams, setFallbackTeams] = useState<NBATeamAuditItem[]>([]);
  const [loading, setLoading] = useState<boolean>(false);
  const [downloading, setDownloading] = useState<boolean>(false);
  const [teamSearch, setTeamSearch] = useState<string>('');
  const [comboTab, setComboTab] = useState<ComboSimTab>('FULL_NAME');

  const fetchReport = useCallback(async () => {
    setLoading(true);
    try {
      const [rep, teamsRes] = await Promise.all([
        api.getAnalyticsReport({
          window: windowKey,
          fullname_chain_id: fullnameChainId,
          tricode_chain_id: tricodeChainId,
        }),
        api.getNBATeams().catch(() => ({ ok: true, count: 0, teams: [] })),
      ]);
      setReport(rep);
      if (teamsRes.teams && teamsRes.teams.length > 0) {
        setFallbackTeams(teamsRes.teams);
      }
    } catch (err: unknown) {
      onNotify(
        err instanceof Error ? err.message : 'خطا در بارگذاری گزارش تحلیلی مقایسه جمتریا',
        true
      );
    } finally {
      setLoading(false);
    }
  }, [windowKey, fullnameChainId, tricodeChainId, onNotify]);

  useEffect(() => {
    fetchReport();
  }, [fetchReport]);

  const handleDownloadReportXlsx = async () => {
    setDownloading(true);
    try {
      await api.downloadAnalyticsReportXlsx({
        window: windowKey,
        fullname_chain_id: fullnameChainId,
        tricode_chain_id: tricodeChainId,
      });
      onNotify('فایل اکسل ۴شیته گزارش تحلیلی و ممیزی ۳۰ تیم NBA با موفقیت دانلود شد.');
    } catch (err: unknown) {
      onNotify(err instanceof Error ? err.message : 'خطا در دانلود اکسل گزارش تحلیلی', true);
    } finally {
      setDownloading(false);
    }
  };

  const teamsList = useMemo(() => {
    const src =
      report?.teams_audit && report.teams_audit.length > 0 ? report.teams_audit : fallbackTeams;
    const q = teamSearch.trim().toLowerCase();
    if (!q) return src;
    return src.filter(
      (t) =>
        t.tricode.toLowerCase().includes(q) ||
        t.full_name.toLowerCase().includes(q) ||
        t.arena_name.toLowerCase().includes(q) ||
        t.arena_city.toLowerCase().includes(q) ||
        t.tz.toLowerCase().includes(q)
    );
  }, [report?.teams_audit, fallbackTeams, teamSearch]);

  const h2h = report?.head_to_head || null;
  const activeComboSim: ComboSimulatorModeResult | null =
    report?.combo_simulator?.[comboTab] || null;

  const renderModeCard = (
    titleFa: string,
    modeSummary: AnalyticsModeSummary,
    isLeaderOverall: boolean,
    isLeader3of3: boolean,
    accent: 'orange' | 'indigo'
  ) => {
    const borderCls =
      accent === 'orange'
        ? 'border-orange-300 bg-gradient-to-br from-orange-50/80 via-white to-amber-50/50'
        : 'border-indigo-300 bg-gradient-to-br from-indigo-50/80 via-white to-sky-50/50';

    return (
      <div
        data-testid={`analytics-mode-card-${modeSummary.gematria_mode}`}
        className={`rounded-xl border-2 p-3.5 shadow-xs space-y-2.5 ${borderCls}`}
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <div className="text-xs font-extrabold text-slate-900 flex items-center gap-1.5">
              <span>{titleFa}</span>
              {isLeaderOverall && (
                <span className="rounded bg-emerald-600 text-white px-2 py-0.5 text-[10px] font-extrabold">
                  🏆 پیشتاز کل
                </span>
              )}
              {isLeader3of3 && (
                <span className="rounded bg-amber-400 text-slate-950 px-2 py-0.5 text-[10px] font-extrabold">
                  ★ پیشتاز ۳/۳
                </span>
              )}
            </div>
            <div className="text-[11px] text-slate-500 mt-0.5">{modeSummary.chain_name}</div>
          </div>

          <div className="text-left" dir="ltr">
            <div className="font-mono text-2xl font-extrabold text-slate-950 tabular-nums">
              {modeSummary.win_rate_pct.toFixed(1)}%
            </div>
            <div className="font-mono text-[11px] text-slate-600">
              {modeSummary.wins}W / {modeSummary.losses}L (N={modeSummary.games})
            </div>
          </div>
        </div>

        <div className="grid grid-cols-2 gap-2 text-xs">
          <div className="rounded-lg border border-amber-300 bg-amber-50/80 p-2">
            <div className="text-[11px] font-extrabold text-amber-950">توافق کامل ۳/۳ ★</div>
            <div className="font-mono text-lg font-extrabold text-amber-950 mt-0.5" dir="ltr">
              {modeSummary.tier_3of3.win_rate_pct.toFixed(1)}%
            </div>
            <div className="font-mono text-[10px] text-amber-900" dir="ltr">
              {modeSummary.tier_3of3.wins}W / {modeSummary.tier_3of3.losses}L (
              {modeSummary.tier_3of3.share_pct}% بازی‌ها)
            </div>
          </div>

          <div className="rounded-lg border border-sky-200 bg-sky-50/80 p-2">
            <div className="text-[11px] font-bold text-sky-950">توافق اکثریت ۲/۳</div>
            <div className="font-mono text-lg font-extrabold text-sky-950 mt-0.5" dir="ltr">
              {modeSummary.tier_2of3.win_rate_pct.toFixed(1)}%
            </div>
            <div className="font-mono text-[10px] text-sky-900" dir="ltr">
              {modeSummary.tier_2of3.wins}W / {modeSummary.tier_2of3.losses}L (
              {modeSummary.tier_2of3.share_pct}% بازی‌ها)
            </div>
          </div>
        </div>

        <div
          className="flex flex-wrap items-center justify-between gap-2 pt-1.5 border-t border-slate-200/70 font-mono text-[11px] text-slate-700"
          dir="ltr"
        >
          <span>
            Home(UP): <b>{modeSummary.home_up.win_rate_pct}%</b> ({modeSummary.home_up.wins}/
            {modeSummary.home_up.games})
          </span>
          <span>
            Away(DN): <b>{modeSummary.away_down.win_rate_pct}%</b> ({modeSummary.away_down.wins}/
            {modeSummary.away_down.games})
          </span>
          <span>
            14D: <b>{modeSummary.last_14d_win_rate_pct}%</b> · 30D:{' '}
            <b>{modeSummary.last_30d_win_rate_pct}%</b>
          </span>
        </div>
      </div>
    );
  };

  return (
    <div className="flex flex-col gap-3">
      {/* Top Toolbar: Window Filter + Refresh + 4-Sheet Excel Export */}
      <section className="p-3.5 bg-white border border-slate-200 rounded-xl shadow-xs flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <div className="flex items-center gap-1.5 font-extrabold text-slate-900">
            <BarChart3 className="h-4 w-4 text-orange-600" />
            <span>
              گزارش تحلیلی فاز ۱: مقایسه آماری مستقیم FULL_NAME در برابر TRICODE، شبیه‌ساز کمبو و ممیزی ۳۰ تیم
            </span>
          </div>

          <span className="inline-flex items-center gap-1 rounded bg-emerald-50 border border-emerald-300 text-emerald-900 px-2 py-0.5 text-[11px] font-extrabold">
            <ShieldCheck className="h-3.5 w-3.5 text-emerald-600" />
            <span>Walk-Forward بدون نشت هم‌شب (Game_Date_ET &lt; Target)</span>
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="inline-flex rounded-md border border-slate-300 overflow-hidden text-xs">
            {(
              [
                ['14d', '۱۴ روز اخیر'],
                ['30d', '۳۰ روز اخیر'],
                ['90d', '۹۰ روز اخیر'],
                ['season_2026_27', 'فصل جاری ۲۰۲۶-۲۷'],
                ['all', 'کل ۵ فصل'],
              ] as const
            ).map(([wk, lbl]) => (
              <button
                key={wk}
                type="button"
                data-testid={`report-window-${wk}`}
                onClick={() => setWindowKey(wk)}
                className={`px-2.5 py-1 font-bold transition ${
                  windowKey === wk
                    ? 'bg-slate-900 text-amber-300'
                    : 'bg-white text-slate-600 hover:bg-slate-50'
                }`}
              >
                {lbl}
              </button>
            ))}
          </div>

          <button
            type="button"
            onClick={fetchReport}
            disabled={loading}
            className="h-8 px-2.5 rounded-md border border-slate-300 bg-white hover:bg-slate-50 text-xs font-bold text-slate-800 flex items-center gap-1 disabled:opacity-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
            <span>بروزرسانی</span>
          </button>

          <button
            id="btn-export-analytics-xlsx"
            data-testid="btn-export-analytics-xlsx"
            type="button"
            onClick={handleDownloadReportXlsx}
            disabled={downloading || !report?.has_both_modes}
            className="h-8 px-3 rounded-md bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-extrabold flex items-center gap-1.5 shadow-2xs disabled:opacity-50"
          >
            <Download className="h-3.5 w-3.5" />
            <span>{downloading ? 'در حال تولید اکسل...' : 'دانلود اکسل گزارش ۴شیته (.xlsx)'}</span>
          </button>
        </div>
      </section>

      {/* Box 1: Direct Statistical Comparison FULL_NAME vs TRICODE */}
      <CollapsibleBox
        storageKey="tab5_head_to_head"
        defaultExpanded={true}
        title="۱. مقایسه آماری مستقیم تک‌بازی: نام کامل تیم (FULL_NAME) در برابر کد ۳حرفی رسمی (TRICODE)"
        icon={<Award className="h-4 w-4 text-orange-600" />}
        summaryPills={
          h2h ? (
            <>
              <span className="rounded bg-orange-100 border border-orange-300 text-orange-950 px-2 py-0.5 font-mono font-extrabold ltr-num">
                FULL_NAME: {h2h.full_name.win_rate_pct}% (3/3: {h2h.full_name.tier_3of3.win_rate_pct}%)
              </span>
              <span className="rounded bg-indigo-100 border border-indigo-300 text-indigo-950 px-2 py-0.5 font-mono font-extrabold ltr-num">
                TRICODE: {h2h.tricode.win_rate_pct}% (3/3: {h2h.tricode.tier_3of3.win_rate_pct}%)
              </span>
              <span className="rounded bg-emerald-100 border border-emerald-300 text-emerald-950 px-2 py-0.5 font-mono font-extrabold ltr-num">
                قفل ۳/۳ دوتایی ★: {h2h.dual_3of3.win_rate_pct}% ({h2h.dual_3of3.wins}/
                {h2h.dual_3of3.games})
              </span>
            </>
          ) : null
        }
        bodyClassName="p-3.5 border-t border-slate-200/80 space-y-3"
      >
        {!h2h ? (
          <div className="py-6 text-center text-xs text-slate-500">
            برای مشاهده مقایسه آماری مستقیم، ابتدا روی دکمه «🏀 همگام‌سازی فصل NBA» در هدر کلیک کنید تا هر دو جدول ۹۴ ستونی FULL_NAME و TRICODE ساخته شوند.
          </div>
        ) : (
          <>
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-3">
              {renderModeCard(
                '🏀 حالت ۱: جمتریای نام کامل رسمی تیم (FULL_NAME · Los Angeles Lakers)',
                h2h.full_name,
                h2h.leader_overall === 'FULL_NAME',
                h2h.leader_3of3 === 'FULL_NAME',
                'orange'
              )}
              {renderModeCard(
                '🔤 حالت ۲: جمتریای کد ۳حرفی رسمی تیم (TRICODE · LAL / BOS)',
                h2h.tricode,
                h2h.leader_overall === 'TRICODE',
                h2h.leader_3of3 === 'TRICODE',
                'indigo'
              )}
            </div>

            {/* Cross-Mode Synergy & Disagreement Audit Strip */}
            <div className="grid grid-cols-1 md:grid-cols-3 gap-2.5 text-xs">
              <div className="rounded-xl border border-emerald-300 bg-emerald-50/75 p-3 flex items-center justify-between">
                <div>
                  <div className="font-extrabold text-emerald-950">
                    ★ قفل طلایی ۳/۳ دوتایی (هر دو حالت ۳/۳ و هم‌جهت)
                  </div>
                  <div className="font-mono text-[11px] text-emerald-900 mt-0.5" dir="ltr">
                    {h2h.dual_3of3.wins}W / {h2h.dual_3of3.losses}L · {h2h.dual_3of3.share_pct}% از بازی‌ها
                  </div>
                </div>
                <div className="font-mono text-2xl font-extrabold text-emerald-900" dir="ltr">
                  {h2h.dual_3of3.games > 0 ? `${h2h.dual_3of3.win_rate_pct}%` : '—'}
                </div>
              </div>

              <div className="rounded-xl border border-teal-200 bg-teal-50/75 p-3 flex items-center justify-between">
                <div>
                  <div className="font-extrabold text-teal-950">
                    ✓ هم‌جهتی دو حالت جمتریا (FULL_NAME == TRICODE)
                  </div>
                  <div className="font-mono text-[11px] text-teal-900 mt-0.5" dir="ltr">
                    {h2h.dual_agree.wins}W / {h2h.dual_agree.losses}L · {h2h.dual_agree.share_pct}% از بازی‌ها
                  </div>
                </div>
                <div className="font-mono text-2xl font-extrabold text-teal-900" dir="ltr">
                  {h2h.dual_agree.games > 0 ? `${h2h.dual_agree.win_rate_pct}%` : '—'}
                </div>
              </div>

              <div className="rounded-xl border border-amber-200 bg-amber-50/70 p-3 flex items-center justify-between">
                <div>
                  <div className="font-extrabold text-amber-950">
                    ⚡ بازی‌های دارای اختلاف رأی ({h2h.disagree.games} بازی)
                  </div>
                  <div className="font-mono text-[11px] text-amber-900 mt-0.5" dir="ltr">
                    FULL_NAME: {h2h.disagree.full_name_win_rate_pct}% ({h2h.disagree.full_name_wins}W) | TRICODE:{' '}
                    {h2h.disagree.tricode_win_rate_pct}% ({h2h.disagree.tricode_wins}W)
                  </div>
                </div>
                <div className="font-mono text-sm font-extrabold text-amber-950" dir="ltr">
                  Δ {h2h.delta_overall_pct >= 0 ? '+' : ''}
                  {h2h.delta_overall_pct}%
                </div>
              </div>
            </div>
          </>
        )}
      </CollapsibleBox>

      {/* Box 2: Nightly 2-Leg & 3-Leg Combo Simulator on 3/3 Games */}
      <CollapsibleBox
        storageKey="tab5_combo_simulator"
        defaultExpanded={true}
        title="۲. شبیه‌ساز تاریخی کمبوی ۲تایی و ۳تایی از بازی‌های توافق کامل ۳/۳ ★ هر شب"
        icon={<Flame className="h-4 w-4 text-amber-600" />}
        summaryPills={
          report?.combo_simulator ? (
            <>
              <span className="rounded bg-orange-100 border border-orange-300 text-orange-950 px-2 py-0.5 font-mono font-bold ltr-num">
                FN 2-Leg: {report.combo_simulator.FULL_NAME.top_2leg.win_rate_pct}%
              </span>
              <span className="rounded bg-indigo-100 border border-indigo-300 text-indigo-950 px-2 py-0.5 font-mono font-bold ltr-num">
                TRI 2-Leg: {report.combo_simulator.TRICODE.top_2leg.win_rate_pct}%
              </span>
              <span className="rounded bg-emerald-100 border border-emerald-300 text-emerald-950 px-2 py-0.5 font-mono font-extrabold ltr-num">
                DUAL 2-Leg: {report.combo_simulator.DUAL_3OF3.top_2leg.win_rate_pct}%
              </span>
            </>
          ) : null
        }
        bodyClassName="p-3.5 border-t border-slate-200/80 space-y-3"
      >
        {!report?.combo_simulator ? (
          <div className="py-4 text-center text-xs text-slate-500">
            داده‌ای برای شبیه‌سازی کمبو موجود نیست.
          </div>
        ) : (
          <>
            {/* Side-by-Side 3-Mode Summary Comparison Table */}
            <div className="rounded-lg border border-slate-200 overflow-x-auto">
              <table className="w-full text-xs text-right" dir="rtl">
                <thead className="bg-slate-100 border-b border-slate-200 text-slate-700 font-extrabold text-[11px]">
                  <tr>
                    <th className="px-3 py-2">مد منبع کاندیداهای ۳/۳ ★ شب</th>
                    <th className="px-2.5 py-2 text-center">کمبوی ۲تایی برتر شب (Top-2 Conf)</th>
                    <th className="px-2.5 py-2 text-center">همه جفت‌های ۲تایی شب C(k,2)</th>
                    <th className="px-2.5 py-2 text-center">کمبوی ۳تایی برتر شب (Top-3 Conf)</th>
                    <th className="px-2.5 py-2 text-center">همه سه‌تایی‌های شب C(k,3)</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {(
                    [
                      ['FULL_NAME', '🏀 جمتریای نام کامل (FULL_NAME · 3/3 ★)'],
                      ['TRICODE', '🔤 جمتریای کد ۳حرفی (TRICODE · 3/3 ★)'],
                      ['DUAL_3OF3', '★ قفل ۳/۳ دوتایی هم‌جهت (FULL_NAME ∩ TRICODE)'],
                    ] as const
                  ).map(([mKey, mLabel]) => {
                    const sim = report.combo_simulator![mKey];
                    return (
                      <tr
                        key={mKey}
                        onClick={() => setComboTab(mKey)}
                        className={`cursor-pointer ${
                          comboTab === mKey ? 'bg-amber-50/70' : 'hover:bg-slate-50'
                        }`}
                      >
                        <td className="px-3 py-2.5 font-extrabold text-slate-900">{mLabel}</td>
                        <td className="px-2.5 py-2.5 text-center font-mono" dir="ltr">
                          <b className="text-emerald-800 text-sm">{sim.top_2leg.win_rate_pct}%</b>{' '}
                          <span className="text-slate-500">
                            ({sim.top_2leg.wins}/{sim.top_2leg.eligible_nights} شب)
                          </span>
                          {sim.top_2leg.breakeven_decimal_odds && (
                            <div className="text-[10px] text-amber-900">
                              Fair ≥ {sim.top_2leg.breakeven_decimal_odds}x · Streak{' '}
                              {sim.top_2leg.max_win_streak}
                            </div>
                          )}
                        </td>
                        <td className="px-2.5 py-2.5 text-center font-mono" dir="ltr">
                          <b>{sim.all_pairs_2leg.win_rate_pct}%</b>{' '}
                          <span className="text-slate-500">
                            ({sim.all_pairs_2leg.wins}/{sim.all_pairs_2leg.total_combos})
                          </span>
                        </td>
                        <td className="px-2.5 py-2.5 text-center font-mono" dir="ltr">
                          <b className="text-indigo-900 text-sm">{sim.top_3leg.win_rate_pct}%</b>{' '}
                          <span className="text-slate-500">
                            ({sim.top_3leg.wins}/{sim.top_3leg.eligible_nights} شب)
                          </span>
                          {sim.top_3leg.breakeven_decimal_odds && (
                            <div className="text-[10px] text-indigo-800">
                              Fair ≥ {sim.top_3leg.breakeven_decimal_odds}x · Streak{' '}
                              {sim.top_3leg.max_win_streak}
                            </div>
                          )}
                        </td>
                        <td className="px-2.5 py-2.5 text-center font-mono" dir="ltr">
                          <b>{sim.all_triples_3leg.win_rate_pct}%</b>{' '}
                          <span className="text-slate-500">
                            ({sim.all_triples_3leg.wins}/{sim.all_triples_3leg.total_combos})
                          </span>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>

            {/* Recent Nightly Combo Log */}
            {activeComboSim && activeComboSim.recent_nightly_combos.length > 0 && (
              <div className="space-y-1.5">
                <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                  <span className="font-extrabold text-slate-800">
                    لاگ اخیر شب‌های دارای سبد کمبوی ۳/۳ ★ ({comboTab}) — کلیک روی تاریخ = مشاهده در تابلوی شب تب ۲:
                  </span>
                  <div className="inline-flex rounded border border-slate-300 overflow-hidden text-[11px]">
                    {(['FULL_NAME', 'TRICODE', 'DUAL_3OF3'] as const).map((mk) => (
                      <button
                        key={mk}
                        type="button"
                        onClick={() => setComboTab(mk)}
                        className={`px-2 py-0.5 font-bold ${
                          comboTab === mk ? 'bg-slate-900 text-amber-300' : 'bg-white text-slate-600'
                        }`}
                      >
                        {mk}
                      </button>
                    ))}
                  </div>
                </div>

                <div className="rounded-lg border border-slate-200 overflow-x-auto max-h-72">
                  <table className="w-full text-xs text-right" dir="rtl">
                    <thead className="bg-slate-50 border-b border-slate-200 text-slate-600 text-[10px] font-bold sticky top-0">
                      <tr>
                        <th className="px-2.5 py-1.5">تاریخ شب</th>
                        <th className="px-2 py-1.5 text-center">تعداد ۳/۳ شب</th>
                        <th className="px-2.5 py-1.5">کمبوی ۲تایی برتر شب</th>
                        <th className="px-2 py-1.5 text-center">نتیجه ۲تایی</th>
                        <th className="px-2.5 py-1.5">کمبوی ۳تایی برتر شب</th>
                        <th className="px-2 py-1.5 text-center">نتیجه ۳تایی</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {activeComboSim.recent_nightly_combos.map((nc) => (
                        <tr key={`${nc.mode}-${nc.date}`} className="hover:bg-orange-50/40">
                          <td className="px-2.5 py-1.5 font-mono font-bold text-slate-900 whitespace-nowrap">
                            <button
                              type="button"
                              onClick={() =>
                                onJumpToTargetDate(
                                  comboTab === 'TRICODE' ? 'TRICODE' : 'FULL_NAME',
                                  nc.date
                                )
                              }
                              className="hover:text-orange-700 hover:underline"
                            >
                              {nc.date}
                            </button>
                          </td>
                          <td
                            dir="ltr"
                            className="px-2 py-1.5 text-center font-mono font-bold text-slate-700"
                          >
                            {nc.wins_3of3}/{nc.count_3of3}
                          </td>
                          <td dir="ltr" className="px-2.5 py-1.5 font-mono text-[11px] text-slate-800">
                            {nc.top_2leg_summary}
                          </td>
                          <td className="px-2 py-1.5 text-center font-mono font-extrabold">
                            <span
                              className={`rounded px-1.5 py-0.2 text-[10px] ${
                                nc.top_2leg_outcome === 'WIN'
                                  ? 'bg-emerald-100 text-emerald-800'
                                  : 'bg-rose-100 text-rose-800'
                              }`}
                            >
                              {nc.top_2leg_outcome}
                            </span>
                          </td>
                          <td dir="ltr" className="px-2.5 py-1.5 font-mono text-[11px] text-slate-700">
                            {nc.top_3leg_summary || '—'}
                          </td>
                          <td className="px-2 py-1.5 text-center font-mono font-extrabold">
                            {nc.top_3leg_outcome !== 'N/A' ? (
                              <span
                                className={`rounded px-1.5 py-0.2 text-[10px] ${
                                  nc.top_3leg_outcome === 'WIN'
                                    ? 'bg-emerald-100 text-emerald-800'
                                    : 'bg-rose-100 text-rose-800'
                                }`}
                              >
                                {nc.top_3leg_outcome}
                              </span>
                            ) : (
                              <span className="text-slate-400">—</span>
                            )}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}
          </>
        )}
      </CollapsibleBox>

      {/* Box 3: Monthly Head-to-Head Comparison */}
      {(report?.monthly_comparison?.length || 0) > 0 && (
        <CollapsibleBox
          storageKey="tab5_monthly_comparison"
          defaultExpanded={false}
          title="۳. مقایسه ماه‌به‌ماه FULL_NAME در برابر TRICODE"
          icon={<Layers className="h-4 w-4 text-indigo-700" />}
          bodyClassName="p-0 border-t border-slate-200"
        >
          <div className="overflow-x-auto">
            <table className="w-full text-xs font-mono" dir="ltr">
              <thead className="bg-slate-100 border-b border-slate-200 text-slate-700 text-[10px] font-bold">
                <tr>
                  <th className="px-3 py-2 text-left">MONTH</th>
                  <th className="px-3 py-2 text-center">GAMES</th>
                  <th className="px-3 py-2 text-center text-orange-800">FULL_NAME WIN%</th>
                  <th className="px-3 py-2 text-center text-indigo-800">TRICODE WIN%</th>
                  <th className="px-3 py-2 text-center text-amber-900">FULL_NAME 3/3%</th>
                  <th className="px-3 py-2 text-center text-indigo-900">TRICODE 3/3%</th>
                  <th className="px-3 py-2 text-center text-emerald-800">DUAL 3/3 LOCK%</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {report!.monthly_comparison.map((m) => (
                  <tr key={m.month} className="hover:bg-slate-50">
                    <td className="px-3 py-1.5 font-bold text-slate-900">{m.month}</td>
                    <td className="px-3 py-1.5 text-center">{m.games}</td>
                    <td className="px-3 py-1.5 text-center font-extrabold text-orange-800">
                      {m.full_name_win_rate_pct}% ({m.full_name_wins})
                    </td>
                    <td className="px-3 py-1.5 text-center font-extrabold text-indigo-800">
                      {m.tricode_win_rate_pct}% ({m.tricode_wins})
                    </td>
                    <td className="px-3 py-1.5 text-center font-bold text-amber-900">
                      {m.full_name_3of3_games > 0
                        ? `${m.full_name_3of3_win_rate_pct}% (N=${m.full_name_3of3_games})`
                        : '—'}
                    </td>
                    <td className="px-3 py-1.5 text-center font-bold text-indigo-900">
                      {m.tricode_3of3_games > 0
                        ? `${m.tricode_3of3_win_rate_pct}% (N=${m.tricode_3of3_games})`
                        : '—'}
                    </td>
                    <td className="px-3 py-1.5 text-center font-extrabold text-emerald-800">
                      {m.dual_3of3_games > 0
                        ? `${m.dual_3of3_win_rate_pct}% (N=${m.dual_3of3_games})`
                        : '—'}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </CollapsibleBox>
      )}

      {/* Box 4: 30-Team Locked Reference & Accuracy Audit Table */}
      <CollapsibleBox
        storageKey="tab5_30_teams_audit"
        defaultExpanded={true}
        title="۴. جدول مرجع قفل‌شده ممیزی ۳۰ تیم NBA، استادیوم خانگی، مختصات (Lat/Lon)، تایم‌زون IANA و جمتریای دوتایی"
        icon={<Trophy className="h-4 w-4 text-emerald-700" />}
        summaryPills={
          <span className="rounded bg-slate-900 text-amber-300 px-2 py-0.5 font-mono font-extrabold ltr-num">
            {teamsList.length} / 30 NBA Teams
          </span>
        }
        bodyClassName="p-3.5 border-t border-slate-200/80 space-y-2.5"
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="relative w-72">
            <Search className="h-3.5 w-3.5 text-slate-400 absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none" />
            <input
              data-testid="teams-audit-search"
              dir="ltr"
              type="text"
              value={teamSearch}
              onChange={(e) => setTeamSearch(e.target.value)}
              placeholder="Search team, arena, city or TZ (LAC, Intuit)..."
              className="h-8 w-full rounded-md border border-slate-300 bg-white pl-8 pr-2.5 text-xs font-mono text-slate-800 focus:outline-none focus:ring-1 focus:ring-orange-600"
            />
          </div>
          <span className="text-[11px] text-slate-500">
            تمامی محاسبات طالع (ASC)، وسط‌السماء (MC) و ساعات سیاره‌ای محلی بر اساس مختصات و تایم‌زون استادیوم میزبان زیر قفل شده‌اند.
          </span>
        </div>

        <div
          className="rounded-lg border border-slate-200 overflow-x-auto"
          data-testid="teams-30-audit-table"
        >
          <table className="w-full text-xs text-left font-mono" dir="ltr">
            <thead className="bg-slate-100 border-b border-slate-200 text-slate-700 text-[10px] font-extrabold uppercase">
              <tr>
                <th className="px-2.5 py-2">TRICODE</th>
                <th className="px-2.5 py-2">FULL_NAME (LOCKED)</th>
                <th className="px-2.5 py-2">HOME ARENA & CITY</th>
                <th className="px-2.5 py-2 text-center">LAT / LON</th>
                <th className="px-2.5 py-2">IANA TIMEZONE</th>
                <th className="px-2.5 py-2 text-center bg-orange-50 text-orange-950">
                  FULL GEM (DEG1)
                </th>
                <th className="px-2.5 py-2 text-center bg-indigo-50 text-indigo-950">
                  TRI GEM (DEG1)
                </th>
                <th className="px-2.5 py-2 text-center">GAMES</th>
                <th className="px-2.5 py-2 text-center text-orange-800">FN WIN%</th>
                <th className="px-2.5 py-2 text-center text-indigo-800">TRI WIN%</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {teamsList.map((t) => (
                <tr key={t.tricode} className="hover:bg-slate-50">
                  <td className="px-2.5 py-2 font-extrabold text-slate-950">{t.tricode}</td>
                  <td className="px-2.5 py-2 font-sans font-bold text-slate-900 whitespace-nowrap">
                    {t.full_name}
                  </td>
                  <td className="px-2.5 py-2 font-sans text-slate-700 whitespace-nowrap">
                    <span className="inline-flex items-center gap-1">
                      <MapPin className="h-3 w-3 text-orange-600 shrink-0" />
                      <b>{t.arena_name}</b>
                      <span className="text-slate-400">
                        ({t.arena_city}, {t.arena_state})
                      </span>
                    </span>
                  </td>
                  <td className="px-2.5 py-2 text-center text-[11px] text-slate-600 whitespace-nowrap">
                    {t.lat.toFixed(4)}, {t.lon.toFixed(4)}
                  </td>
                  <td className="px-2.5 py-2 text-[11px] font-bold text-cyan-800 whitespace-nowrap">
                    {t.tz}
                  </td>
                  <td className="px-2.5 py-2 text-center font-extrabold text-orange-900 bg-orange-50/40 whitespace-nowrap">
                    {t.full_name_gem} ({t.full_name_deg}°)
                  </td>
                  <td className="px-2.5 py-2 text-center font-extrabold text-indigo-900 bg-indigo-50/40 whitespace-nowrap">
                    {t.tricode_gem} ({t.tricode_deg}°)
                  </td>
                  <td className="px-2.5 py-2 text-center text-slate-700">
                    {t.settled_games ?? 0}
                  </td>
                  <td className="px-2.5 py-2 text-center font-extrabold text-orange-800">
                    {t.settled_games ? `${t.full_name_win_rate_pct}%` : '—'}
                  </td>
                  <td className="px-2.5 py-2 text-center font-extrabold text-indigo-800">
                    {t.settled_games ? `${t.tricode_win_rate_pct}%` : '—'}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </CollapsibleBox>
    </div>
  );
};
