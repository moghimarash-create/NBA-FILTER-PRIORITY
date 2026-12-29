import React, { useRef } from 'react';
import {
  BarChart3,
  CalendarDays,
  ChevronDown,
  ChevronUp,
  Cpu,
  ExternalLink,
  FileSpreadsheet,
  Filter,
  FolderUp,
  Hash,
  Layers,
  RefreshCw,
  Settings,
  Sparkles,
  Trophy,
  Users,
  Zap,
} from 'lucide-react';
import {
  ActiveTab,
  DATASET_MODE_META,
  DATASET_MODES_ORDER,
  DatasetAudit,
  DatasetMode,
  DatasetProfile,
  DecisionEngineMode,
  GematriaMode,
  PriceSyncStatus,
  PriorityChain,
  SheetsConfig,
} from '../types';
import { useCollapsibleGlobal } from './CollapsibleBox';

interface Props {
  timeframe: GematriaMode;
  onChangeTimeframe: (next: GematriaMode) => void;
  decisionEngineMode: DecisionEngineMode;
  onChangeDecisionEngineMode: (next: DecisionEngineMode) => void;
  activeTab: ActiveTab;
  onChangeTab: (tab: ActiveTab) => void;
  includeToday: boolean;
  onToggleIncludeToday: () => void;
  onSync: () => void;
  isSyncing?: boolean;
  sheetsConfig?: SheetsConfig | null;
  onSyncPrices?: () => void;
  isSyncingPrices?: boolean;
  priceSyncStatus?: PriceSyncStatus | null;
  onUploadFile: (file: File) => void;
  isUploading: boolean;
  onOpenSettings: () => void;
  activeProfile: DatasetProfile | null;
  audit: DatasetAudit | null;
  auditsByMode?: Partial<Record<DatasetMode, DatasetAudit | null>>;
  activeChain: PriorityChain | null;
  authEnabled?: boolean;
  onLogout?: () => void;
  isLoggingOut?: boolean;
}

const NBAPriorityFunnelLogo: React.FC = () => (
  <svg width="30" height="30" viewBox="0 0 28 28" fill="none" className="shrink-0">
    <rect
      x="1"
      y="1"
      width="26"
      height="26"
      rx="6"
      className="fill-orange-500/15 stroke-orange-500/50"
      strokeWidth="1.2"
    />
    <path
      d="M5 7h18l-6.5 7.5v5.5l-5 2v-7.5L5 7z"
      className="stroke-orange-700 fill-orange-500/20"
      strokeWidth="1.6"
      strokeLinejoin="round"
    />
    <circle cx="20.5" cy="19.5" r="2.6" className="fill-orange-500" />
  </svg>
);

function renderModeIcon(mode: DatasetMode) {
  if (mode === 'PLAYER_J1') return <Users className="h-3.5 w-3.5 shrink-0" />;
  if (mode === 'SCENARIO_C' || mode === 'SCENARIO_B')
    return <Layers className="h-3.5 w-3.5 shrink-0" />;
  if (mode === 'TRICODE') return <Hash className="h-3.5 w-3.5 shrink-0" />;
  return <Trophy className="h-3.5 w-3.5 shrink-0" />;
}

export const HeaderBar: React.FC<Props> = ({
  timeframe,
  onChangeTimeframe,
  decisionEngineMode,
  onChangeDecisionEngineMode,
  activeTab,
  onChangeTab,
  includeToday,
  onToggleIncludeToday,
  onSync,
  isSyncing = false,
  sheetsConfig = null,
  onSyncPrices,
  isSyncingPrices = false,
  priceSyncStatus = null,
  onUploadFile,
  isUploading,
  onOpenSettings,
  activeProfile,
  audit,
  auditsByMode = {},
  activeChain,
  authEnabled = false,
  onLogout,
  isLoggingOut = false,
}) => {
  const fileRef = useRef<HTMLInputElement | null>(null);
  const { allExpanded, toggleAllBoxes } = useCollapsibleGlobal();
  const modeMeta = DATASET_MODE_META[timeframe];

  const tabClass = (tab: ActiveTab) =>
    `h-8 px-3 rounded-md text-xs font-bold transition-colors border flex items-center gap-1.5 whitespace-nowrap ${
      activeTab === tab
        ? modeMeta.is_differential
          ? 'bg-emerald-700 text-white border-emerald-700 shadow-2xs'
          : timeframe === 'TRICODE'
          ? 'bg-indigo-700 text-white border-indigo-700 shadow-2xs'
          : 'bg-orange-600 text-white border-orange-600 shadow-2xs'
        : 'bg-white text-slate-700 border-slate-300 hover:bg-slate-50'
    }`;

  const chainSteps = activeChain?.steps?.filter((s) => s.enabled) || [];
  const latestSettledLabel =
    priceSyncStatus?.last_settled_date || audit?.last_settled_date || '—';
  const priceSyncHasError = priceSyncStatus?.last_status === 'ERROR';
  const priceSyncTooltip = [
    'موتور رسمی دریافت برنامه و نتایج بسکتبال NBA از فید cdn.nba.com',
    'تسویه انحصاری بازی‌های دارای gameStatus == 3 (Final با احتساب وقت اضافه OT)',
    `آخرین شب تسویه‌شده: ${latestSettledLabel}`,
    priceSyncStatus?.last_message || '',
  ]
    .filter(Boolean)
    .join('\n');

  return (
    <header className="border-b border-orange-200/80 bg-gradient-to-b from-slate-50 to-white shadow-2xs">
      {/* Top 5-Mode Dataset Switcher + 3-Engine Quick Switch + Live NBA CDN Status */}
      <div className="bg-gradient-to-l from-slate-950 via-slate-900 to-indigo-950 text-slate-100 border-b border-slate-800">
        <div className="max-w-[1640px] mx-auto px-4 py-1.5 flex flex-wrap items-center justify-between gap-2">
          <div
            data-testid="header-dataset-mode-toggle"
            className="inline-flex flex-wrap items-center gap-1 rounded-xl bg-slate-950/90 border border-slate-700/80 p-1"
          >
            {DATASET_MODES_ORDER.map((m) => {
              const meta = DATASET_MODE_META[m];
              const isSel = timeframe === m;
              const mAud = auditsByMode[m] || (isSel ? audit : null);
              return (
                <button
                  key={m}
                  id={`btn-mode-${m.toLowerCase()}`}
                  data-testid={`btn-mode-${m.toLowerCase()}`}
                  type="button"
                  onClick={() => onChangeTimeframe(m)}
                  title={`${meta.short_fa} — ${meta.subtitle_fa} (تب: ${meta.primary_tab})`}
                  className={`px-2.5 py-1.5 rounded-lg text-[11px] font-extrabold flex items-center gap-1.5 transition-all ${
                    isSel
                      ? m === 'PLAYER_J1'
                        ? 'bg-gradient-to-r from-emerald-400 via-teal-300 to-amber-200 text-slate-950 shadow-sm'
                        : meta.is_differential
                        ? 'bg-violet-600 text-white shadow-sm ring-1 ring-violet-300/70'
                        : m === 'TRICODE'
                        ? 'bg-indigo-600 text-white shadow-sm ring-1 ring-indigo-300/70'
                        : 'bg-gradient-to-r from-orange-400 via-amber-300 to-yellow-200 text-slate-950 shadow-sm'
                      : 'text-slate-300 hover:text-white hover:bg-slate-800'
                  }`}
                >
                  {renderModeIcon(m)}
                  <span className="font-mono">{meta.short_fa}</span>
                  <span className="hidden xl:inline text-[10px] opacity-90">
                    ({mAud ? `${mAud.settled_rows.toLocaleString()}+${mAud.pending_rows}` : meta.subtitle_fa})
                  </span>
                </button>
              );
            })}
          </div>

          <div className="flex flex-wrap items-center gap-2 text-[11px] text-slate-200">
            {/* Compact 3-Engine Quick Switch in Top Bar */}
            <div
              data-testid="header-engine-quick-toggle"
              className="inline-flex items-center gap-1 rounded-lg bg-slate-900 border border-slate-700 p-0.5"
            >
              <Cpu className="h-3.5 w-3.5 text-amber-300 mx-1" />
              {(
                [
                  ['HYBRID_ASTRO_FORM', 'HYBRID ★'],
                  ['PURE_ASTRO_94', 'PURE ASTRO'],
                  ['CONTROL_FORM_ONLY', 'FORM ONLY'],
                ] as const
              ).map(([em, lbl]) => (
                <button
                  key={em}
                  type="button"
                  onClick={() => onChangeDecisionEngineMode(em)}
                  className={`px-2 py-0.5 rounded text-[10px] font-mono font-extrabold transition ${
                    decisionEngineMode === em
                      ? 'bg-amber-400 text-slate-950'
                      : 'text-slate-300 hover:text-white hover:bg-slate-800'
                  }`}
                >
                  {lbl}
                </button>
              ))}
            </div>

            <span
              data-testid="price-sync-status-pill"
              title={priceSyncTooltip}
              className={`inline-flex items-center gap-1.5 rounded-md border px-2.5 py-0.5 font-bold ${
                priceSyncHasError
                  ? 'bg-rose-950/90 border-rose-500/60 text-rose-200'
                  : 'bg-emerald-950/90 border-emerald-500/50 text-emerald-200'
              }`}
            >
              <span
                className={`h-2 w-2 rounded-full ${
                  priceSyncHasError ? 'bg-rose-400' : 'bg-emerald-400 animate-pulse'
                }`}
              />
              <span>cdn.nba.com · تسویه تا</span>
              <b dir="ltr" className="font-mono ltr-num text-white">
                {latestSettledLabel}
              </b>
            </span>

            <span className="hidden 2xl:inline-flex items-center gap-1 rounded-md bg-emerald-950/90 border border-emerald-500/40 px-2 py-0.5 text-emerald-200 font-extrabold">
              <span dir="ltr" className="font-mono">NO_TRADE = 0 (100%)</span>
            </span>
          </div>
        </div>
      </div>

      {/* Secondary Bar: 5 Analytical Tabs + Unified 5-Tab Sync Button + Controls */}
      <div className="max-w-[1640px] mx-auto px-4 py-2 min-h-[56px] flex flex-wrap items-center justify-between gap-2.5">
        <div className="flex items-center gap-1.5 flex-wrap">
          <button
            id="tab-manual-btn"
            data-testid="tab-manual-btn"
            type="button"
            onClick={() => onChangeTab('manual')}
            className={tabClass('manual')}
          >
            <Filter className="h-3.5 w-3.5" />
            <span>فیلتر دستی و AutoFilter</span>
          </button>

          <button
            id="tab-auto-btn"
            data-testid="tab-auto-btn"
            type="button"
            onClick={() => onChangeTab('auto')}
            className={tabClass('auto')}
          >
            <Zap className="h-3.5 w-3.5" />
            <span>تابلوی سیگنال شب و کمبو</span>
          </button>

          <button
            id="tab-weekly-btn"
            data-testid="tab-weekly-btn"
            type="button"
            onClick={() => onChangeTab('weekly')}
            className={tabClass('weekly')}
          >
            <CalendarDays className="h-3.5 w-3.5" />
            <span>کارنامه تاریخی ۳/۳ و ۲/۳</span>
          </button>

          <button
            id="tab-optimizer-btn"
            data-testid="tab-optimizer-btn"
            type="button"
            onClick={() => onChangeTab('optimizer')}
            className={tabClass('optimizer')}
          >
            <Sparkles className="h-3.5 w-3.5" />
            <span>بهینه‌ساز بدون نشت ۹۴ ستون</span>
          </button>

          <button
            id="tab-daily-report-btn"
            data-testid="tab-daily-report-btn"
            type="button"
            onClick={() => onChangeTab('daily_report')}
            className={tabClass('daily_report')}
          >
            <BarChart3 className="h-3.5 w-3.5" />
            <span>گزارش تحلیلی و مقایسه</span>
          </button>

          <div className="h-5 w-px bg-slate-200 mx-1 hidden md:block" />

          {/* Unified Read-Only 5-Tab Google Sheets + Live NBA CDN Sync Button (Mandatory Top-Bar Button) */}
          <button
            id="sync-all-5-sheets-btn"
            data-testid="sync-sheets-btn"
            type="button"
            onClick={() => {
              const hasUrl = Boolean(
                sheetsConfig?.spreadsheet_url || activeProfile?.spreadsheet_url
              );
              if (hasUrl) onSync();
              else onOpenSettings();
            }}
            disabled={isSyncing}
            title="همگام‌سازی Read-Only هر ۵ تب ایزوله (PLAYER_J1, SCENARIO_C, SCENARIO_B, FULL_NAME, TRICODE) از Google Sheets + آشتی زنده بازی‌های Final از cdn.nba.com"
            className="h-8 px-3 rounded-md text-xs font-extrabold border border-emerald-400 bg-gradient-to-r from-emerald-600 to-teal-600 text-white hover:from-emerald-700 hover:to-teal-700 shadow-2xs flex items-center gap-1.5 transition disabled:opacity-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${isSyncing ? 'animate-spin' : ''}`} />
            <span>
              {isSyncing
                ? 'در حال همگام‌سازی ۵ تب + NBA CDN...'
                : 'همگام‌سازی هر ۵ تب از Google Sheets + نتایج زنده NBA CDN'}
            </span>
          </button>

          {/* Standalone NBA CDN Quick Results Check */}
          {onSyncPrices && (
            <button
              id="sync-prices-btn"
              data-testid="sync-prices-btn"
              type="button"
              onClick={onSyncPrices}
              disabled={isSyncingPrices || !audit}
              title={priceSyncTooltip}
              className="h-8 px-2.5 rounded-md text-xs font-bold border border-emerald-300 bg-emerald-50 text-emerald-900 hover:bg-emerald-100 flex items-center gap-1 transition disabled:opacity-50"
            >
              <RefreshCw
                className={`h-3.5 w-3.5 text-emerald-700 ${isSyncingPrices ? 'animate-spin' : ''}`}
              />
              <span className="hidden xl:inline">
                {isSyncingPrices ? 'دریافت...' : 'فقط نتایج CDN'}
              </span>
            </button>
          )}

          {/* Direct 94/113-Col XLSX / CSV Upload for Active Mode */}
          <input
            ref={fileRef}
            type="file"
            accept=".xlsx,.xlsm,.csv"
            className="hidden"
            onChange={(e) => {
              const f = e.target.files?.[0];
              if (f) onUploadFile(f);
              e.target.value = '';
            }}
          />
          <button
            id="upload-xlsx-header-btn"
            data-testid="upload-xlsx-header-btn"
            type="button"
            onClick={() => fileRef.current?.click()}
            disabled={isUploading}
            title={`آپلود مستقیم اکسل ۹۴/۱۱۳ ستونی در اسلات ایزوله حالت ${timeframe}`}
            className="h-8 px-2.5 rounded-md text-xs font-semibold border border-slate-300 bg-white text-slate-700 hover:bg-slate-50 flex items-center gap-1 transition disabled:opacity-50"
          >
            <FolderUp className="h-3.5 w-3.5 text-orange-600" />
            <span className="hidden 2xl:inline">{isUploading ? '...' : 'آپلود اکسل'}</span>
          </button>

          {/* Self-Night Inclusion Toggle (Manual Tab only) */}
          <label
            htmlFor="include-today-switch"
            className="hidden xl:flex items-center gap-1.5 cursor-pointer select-none px-1"
            title="وقتی خاموش باشد، در فیلتر دستی هم منحصراً بازی‌های شب‌های قبل از تاریخ هدف (Game_Date_ET < Target) وارد استخر می‌شوند"
          >
            <button
              id="include-today-switch"
              type="button"
              role="switch"
              aria-checked={includeToday}
              onClick={onToggleIncludeToday}
              className={`relative inline-flex h-5 w-9 shrink-0 items-center rounded-full transition-colors focus:outline-none ${
                includeToday ? 'bg-orange-600' : 'bg-slate-300'
              }`}
            >
              <span
                className={`inline-block h-4 w-4 transform rounded-full bg-white shadow transition-transform ${
                  includeToday ? '-translate-x-4' : '-translate-x-0.5'
                }`}
              />
            </button>
            <span className="text-[11px] text-slate-700 font-semibold whitespace-nowrap">
              هم‌شب (دستی)
            </span>
          </label>

          {/* Expand / Collapse All Boxes */}
          <button
            id="btn-toggle-all-boxes"
            data-testid="btn-toggle-all-boxes"
            type="button"
            onClick={toggleAllBoxes}
            className="h-8 px-2 rounded-md text-xs font-bold border border-slate-300 bg-slate-100 hover:bg-slate-200 text-slate-800 flex items-center gap-1 transition whitespace-nowrap"
          >
            {allExpanded ? (
              <>
                <span className="hidden 2xl:inline">بستن باکس‌ها</span>
                <ChevronUp className="h-3.5 w-3.5 text-slate-600" />
              </>
            ) : (
              <>
                <span className="hidden 2xl:inline">باز کردن همه</span>
                <ChevronDown className="h-3.5 w-3.5 text-slate-600" />
              </>
            )}
          </button>

          {/* Dataset Profile & 5-Tab Settings Modal Button */}
          <button
            id="settings-header-btn"
            type="button"
            onClick={onOpenSettings}
            title={`تنظیمات ۵ تب Google Sheets و پروفایل ایزوله (${activeProfile?.name || timeframe})`}
            className="h-8 px-2.5 rounded-md text-xs font-semibold border border-orange-200 bg-orange-50/50 hover:bg-orange-100/60 text-slate-800 flex items-center gap-1.5 transition"
          >
            <Settings className="h-3.5 w-3.5 text-orange-700" />
            <span dir="ltr" className="font-mono text-[11px] font-bold">
              {timeframe} ·{' '}
              {!audit ? 'EMPTY' : `${audit.settled_rows.toLocaleString()}+${audit.pending_rows}`}
            </span>
          </button>

          {activeProfile?.spreadsheet_url && (
            <a
              href={activeProfile.spreadsheet_url}
              target="_blank"
              rel="noopener noreferrer"
              title={`منبع Read-Only شیت گوگل: ${activeProfile.sheet_tab}`}
              className="hidden 2xl:inline-flex h-8 px-2 rounded-md border border-emerald-200 bg-emerald-50/70 hover:bg-emerald-100/70 text-emerald-900 text-[11px] font-semibold items-center gap-1 transition"
            >
              <FileSpreadsheet className="h-3.5 w-3.5 text-emerald-600" />
              <ExternalLink className="h-3 w-3 text-emerald-600" />
            </a>
          )}

          {authEnabled && onLogout && (
            <button
              id="logout-header-btn"
              data-testid="logout-header-btn"
              type="button"
              onClick={onLogout}
              disabled={isLoggingOut}
              className="h-8 px-2.5 rounded-md text-xs font-bold border border-orange-300 bg-orange-50 hover:bg-orange-100 text-orange-950 flex items-center gap-1 transition whitespace-nowrap disabled:opacity-50"
            >
              <span>{isLoggingOut ? '...' : '🔒 خروج'}</span>
            </button>
          )}
        </div>

        {/* Left Side Brand Logo & Live Priority Chain Trail */}
        <div className="flex items-center gap-2.5 shrink-0 mr-auto sm:mr-0" dir="ltr">
          <NBAPriorityFunnelLogo />
          <div className="flex flex-col items-start">
            <div className="flex items-center gap-1.5 flex-wrap">
              <h1 className="font-mono text-sm sm:text-base font-extrabold tracking-tight text-slate-900">
                NBA-FILTER-PRIORITY
              </h1>
              <span
                className={`rounded text-white px-1.5 py-0.5 text-[10px] font-mono font-bold ${
                  modeMeta.is_differential
                    ? 'bg-emerald-700'
                    : timeframe === 'TRICODE'
                    ? 'bg-indigo-700'
                    : 'bg-orange-600'
                }`}
              >
                {timeframe} {modeMeta.is_differential ? '· SIGN_RANGE' : '· 94-COL'}
              </span>
            </div>
            <div className="text-[10px] font-mono text-slate-500 flex items-center gap-1 mt-0.2 flex-wrap">
              {chainSteps.length > 0 ? (
                <>
                  {chainSteps.slice(0, 4).map((st, i) => (
                    <React.Fragment key={`${st.col_key}-${i}`}>
                      <span className={i === 0 ? 'font-bold text-slate-800' : ''}>
                        {st.col_key.replace('ELE-', '')}
                      </span>
                      <span>→</span>
                    </React.Fragment>
                  ))}
                  <span className="text-orange-700 font-extrabold">
                    MIN-{activeChain?.min_samples ?? 5}
                  </span>
                </>
              ) : (
                <>
                  <span className="font-bold text-slate-800">{decisionEngineMode}</span>
                  <span>→</span>
                  <span className="text-emerald-700 font-extrabold">100% COVERAGE</span>
                </>
              )}
            </div>
          </div>
        </div>
      </div>
    </header>
  );
};
