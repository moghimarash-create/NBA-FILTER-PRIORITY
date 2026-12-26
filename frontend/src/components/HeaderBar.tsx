import React, { useRef } from 'react';
import {
  BarChart3,
  CalendarDays,
  ChevronDown,
  ChevronUp,
  Database,
  ExternalLink,
  FileSpreadsheet,
  Filter,
  FolderUp,
  Hash,
  RefreshCw,
  Settings,
  Sparkles,
  Trophy,
  Zap,
} from 'lucide-react';
import {
  ActiveTab,
  DatasetAudit,
  DatasetProfile,
  GematriaMode,
  PriceSyncStatus,
  PriorityChain,
} from '../types';
import { useCollapsibleGlobal } from './CollapsibleBox';

interface Props {
  timeframe: GematriaMode;
  onChangeTimeframe: (next: GematriaMode) => void;
  activeTab: ActiveTab;
  onChangeTab: (tab: ActiveTab) => void;
  includeToday: boolean;
  onToggleIncludeToday: () => void;
  onSyncSeason: () => void;
  isSyncingSeason: boolean;
  onSync?: () => void;
  isSyncing?: boolean;
  onSyncPrices?: () => void;
  isSyncingPrices?: boolean;
  priceSyncStatus?: PriceSyncStatus | null;
  onUploadFile: (file: File) => void;
  isUploading: boolean;
  onOpenSettings: () => void;
  activeProfile: DatasetProfile | null;
  audit: DatasetAudit | null;
  fullnameAudit?: DatasetAudit | null;
  tricodeAudit?: DatasetAudit | null;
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

export const HeaderBar: React.FC<Props> = ({
  timeframe,
  onChangeTimeframe,
  activeTab,
  onChangeTab,
  includeToday,
  onToggleIncludeToday,
  onSyncSeason,
  isSyncingSeason,
  onSync,
  isSyncing = false,
  onSyncPrices,
  isSyncingPrices = false,
  priceSyncStatus = null,
  onUploadFile,
  isUploading,
  onOpenSettings,
  activeProfile,
  audit,
  fullnameAudit = null,
  tricodeAudit = null,
  activeChain,
  authEnabled = false,
  onLogout,
  isLoggingOut = false,
}) => {
  const fileRef = useRef<HTMLInputElement | null>(null);
  const { allExpanded, toggleAllBoxes } = useCollapsibleGlobal();
  const isTricode = timeframe === 'TRICODE';

  const tabClass = (tab: ActiveTab) =>
    `h-8 px-3 rounded-md text-xs font-bold transition-colors border flex items-center gap-1.5 whitespace-nowrap ${
      activeTab === tab
        ? isTricode
          ? 'bg-indigo-700 text-white border-indigo-700 shadow-2xs'
          : 'bg-orange-600 text-white border-orange-600 shadow-2xs'
        : 'bg-white text-slate-700 border-slate-300 hover:bg-slate-50'
    }`;

  const chainSteps = activeChain?.steps?.filter((s) => s.enabled) || [];
  const fnAudit = fullnameAudit || (!isTricode ? audit : null);
  const trAudit = tricodeAudit || (isTricode ? audit : null);
  const fnSettled = fnAudit?.settled_rows ?? audit?.settled_rows ?? 0;
  const fnPending = fnAudit?.pending_rows ?? audit?.pending_rows ?? 0;
  const trSettled = trAudit?.settled_rows ?? audit?.settled_rows ?? 0;
  const trPending = trAudit?.pending_rows ?? audit?.pending_rows ?? 0;

  const latestSettledLabel =
    priceSyncStatus?.last_settled_date || audit?.last_settled_date || '—';
  const priceSyncHasError = priceSyncStatus?.last_status === 'ERROR';
  const priceSyncTooltip = [
    'موتور رسمی دریافت برنامه و نتایج بسکتبال NBA از فید cdn.nba.com',
    'تسویه انحصاری بازی‌های دارای gameStatus == 3 (Final با احتساب وقت اضافه OT)',
    `آخرین شب تسویه‌شده: ${latestSettledLabel}${
      priceSyncStatus?.last_settled_matchup ? ` (${priceSyncStatus.last_settled_matchup})` : ''
    }`,
    priceSyncStatus?.last_sync_et
      ? `آخرین بررسی خودکار/دستی: ${priceSyncStatus.last_sync_et}`
      : 'آماده سینک جراحی‌شده ۷ ستون نتیجه بدون دست‌زدن به ۸۷ ستون نجومی، رمل و جمتریا',
    priceSyncStatus?.last_message || '',
  ]
    .filter(Boolean)
    .join('\n');

  return (
    <header className="border-b border-orange-200/80 bg-gradient-to-b from-slate-50 to-white shadow-2xs">
      {/* Top Dual Gematria Mode Switcher Bar: FULL_NAME vs TRICODE */}
      <div className="bg-gradient-to-l from-slate-950 via-slate-900 to-indigo-950 text-slate-100 border-b border-slate-800">
        <div className="max-w-[1640px] mx-auto px-4 py-1.5 flex flex-wrap items-center justify-between gap-2">
          <div
            data-testid="header-gematria-mode-toggle"
            className="inline-flex flex-wrap items-center gap-1.5 rounded-xl bg-slate-950/90 border border-slate-700/80 p-1"
          >
            <button
              id="btn-mode-fullname"
              data-testid="btn-mode-fullname"
              type="button"
              onClick={() => onChangeTimeframe('FULL_NAME')}
              className={`px-3 py-1.5 rounded-lg text-xs font-extrabold flex items-center gap-1.5 transition-all ${
                !isTricode
                  ? 'bg-gradient-to-r from-orange-400 via-amber-300 to-yellow-200 text-slate-950 shadow-sm'
                  : 'text-slate-300 hover:text-white hover:bg-slate-800'
              }`}
            >
              <Trophy className="h-3.5 w-3.5 shrink-0" />
              <span>
                🏀 نام کامل تیم · <span className="font-mono">FULL_NAME</span> (
                <span dir="ltr" className="font-mono ltr-num">
                  {audit || fnAudit
                    ? `${fnSettled.toLocaleString()} + ${fnPending} PENDING`
                    : 'Los Angeles Lakers'}
                </span>
                )
              </span>
            </button>

            <button
              id="btn-mode-tricode"
              data-testid="btn-mode-tricode"
              type="button"
              onClick={() => onChangeTimeframe('TRICODE')}
              className={`px-3 py-1.5 rounded-lg text-xs font-extrabold flex items-center gap-1.5 transition-all ${
                isTricode
                  ? 'bg-indigo-600 text-white shadow-sm ring-1 ring-indigo-300/70'
                  : 'text-slate-300 hover:text-white hover:bg-slate-800'
              }`}
            >
              <Hash className="h-3.5 w-3.5 shrink-0" />
              <span>
                🔤 کد ۳حرفی رسمی · <span className="font-mono">TRICODE</span> (
                <span dir="ltr" className="font-mono ltr-num">
                  {audit || trAudit
                    ? `${trSettled.toLocaleString()} + ${trPending} PENDING`
                    : 'LAL · BOS'}
                </span>
                )
              </span>
            </button>
          </div>

          <div className="flex flex-wrap items-center gap-2 text-[11px] text-slate-200">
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
              <span>cdn.nba.com · Final + OT</span>
              <span className="text-emerald-400/70">·</span>
              <span>
                تسویه تا{' '}
                <b dir="ltr" className="font-mono ltr-num text-white">
                  {latestSettledLabel}
                </b>
              </span>
              {priceSyncStatus?.last_sync_et && (
                <span
                  dir="ltr"
                  className="hidden 2xl:inline font-mono text-[10px] text-emerald-300/90"
                >
                  ({priceSyncStatus.last_sync_et.slice(11, 19)} ET)
                </span>
              )}
            </span>

            <span className="hidden xl:inline-flex items-center gap-1 rounded-md bg-orange-950/90 border border-orange-500/40 px-2 py-0.5 text-orange-200 font-extrabold">
              <span dir="ltr" className="font-mono">NBA · 30 Arenas</span>
              <span>· بسکتبال NBA</span>
            </span>

            <span className="hidden 2xl:inline-flex items-center gap-1.5 rounded-md bg-slate-800/90 border border-slate-700 px-2.5 py-0.5 text-slate-200 font-semibold">
              <span>UP = برد میزبان · DOWN = برد میهمان</span>
              <span className="text-slate-500">|</span>
              <span dir="ltr" className="font-mono text-amber-300">
                Game_Date_ET &lt; Target · فاز ۱ تحقیقاتی (بدون کالشی)
              </span>
            </span>
          </div>
        </div>
      </div>

      {/* Secondary Bar: 5 Tabs + Season Sync + Results Sync + Upload + Controls */}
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
            <span>فیلتر دستی و AutoFilter (★)</span>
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
            <span>بهینه‌ساز اولویت ۹۴ ستون</span>
          </button>

          <button
            id="tab-daily-report-btn"
            data-testid="tab-daily-report-btn"
            type="button"
            onClick={() => onChangeTab('daily_report')}
            className={tabClass('daily_report')}
          >
            <BarChart3 className="h-3.5 w-3.5" />
            <span>گزارش تحلیلی و مقایسه جمتریا</span>
          </button>

          <div className="h-5 w-px bg-slate-200 mx-1 hidden md:block" />

          {/* Self-Night Inclusion Toggle (Manual Tab only; Auto/Weekly/Optimizer are always strictly Game_Date_ET < Target) */}
          <label
            htmlFor="include-today-switch"
            className="flex items-center gap-1.5 cursor-pointer select-none px-1"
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
              شمول بازی‌های همان شب
            </span>
          </label>

          <div className="h-5 w-px bg-slate-200 mx-1 hidden md:block" />

          {/* Official NBA CDN Results Sync (`gameStatus == 3`, 7-cell surgical update) */}
          {onSyncPrices && (
            <button
              id="sync-prices-btn"
              data-testid="sync-prices-btn"
              type="button"
              onClick={onSyncPrices}
              disabled={isSyncingPrices || !audit}
              title={priceSyncTooltip}
              className="h-8 px-2.5 rounded-md text-xs font-extrabold border border-emerald-300 bg-emerald-50 text-emerald-900 hover:bg-emerald-100 flex items-center gap-1.5 transition disabled:opacity-50"
            >
              <RefreshCw
                className={`h-3.5 w-3.5 text-emerald-700 ${isSyncingPrices ? 'animate-spin' : ''}`}
              />
              <span>{isSyncingPrices ? 'دریافت نتایج...' : 'همگام‌سازی نتایج NBA'}</span>
            </button>
          )}

          {/* Build / Refresh Full 94-Column NBA Season for BOTH FULL_NAME & TRICODE */}
          <button
            id="sync-nba-season-btn"
            data-testid="sync-nba-season-btn"
            type="button"
            onClick={onSyncSeason}
            disabled={isSyncingSeason}
            title="ساخت و بروزرسانی خودکار ۹۴ ستون نجومی و جمتریا از فید رسمی cdn.nba.com برای هر دو جدول FULL_NAME و TRICODE"
            className="h-8 px-2.5 rounded-md text-xs font-extrabold border border-orange-300 bg-orange-50 text-orange-950 hover:bg-orange-100 flex items-center gap-1.5 transition disabled:opacity-50"
          >
            <Database
              className={`h-3.5 w-3.5 text-orange-700 ${isSyncingSeason ? 'animate-spin' : ''}`}
            />
            <span>
              {isSyncingSeason ? 'ساخت ۹۴ ستون فصل...' : '🏀 همگام‌سازی فصل NBA'}
            </span>
          </button>

          {/* Optional Read-Only Google Sheets Sync (only if user configured a sheet URL) */}
          {activeProfile?.spreadsheet_url && onSync && (
            <button
              id="sync-sheets-btn"
              type="button"
              onClick={onSync}
              disabled={isSyncing}
              className="h-8 px-2.5 rounded-md text-xs font-semibold border border-slate-300 bg-white text-slate-800 hover:bg-slate-50 flex items-center gap-1.5 transition disabled:opacity-50"
            >
              <RefreshCw
                className={`h-3.5 w-3.5 text-sky-600 ${isSyncing ? 'animate-spin' : ''}`}
              />
              <span>{isSyncing ? 'دریافت شیت...' : 'به‌روزرسانی از شیت'}</span>
            </button>
          )}

          {/* Direct 94-Col XLSX / CSV Upload */}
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
            title={`آپلود مستقیم اکسل ۹۴ ستونی برای حالت ${timeframe}`}
            className={`h-8 px-2.5 rounded-md text-xs font-semibold border flex items-center gap-1 transition disabled:opacity-50 ${
              !audit
                ? 'border-orange-400 bg-orange-50 text-orange-950 hover:bg-orange-100 font-extrabold'
                : 'border-slate-300 bg-white text-slate-700 hover:bg-slate-50'
            }`}
          >
            <FolderUp className="h-3.5 w-3.5 text-orange-600" />
            <span className="hidden lg:inline">{isUploading ? '...' : 'آپلود اکسل (.xlsx)'}</span>
          </button>

          {/* Global Expand / Collapse All Section Boxes Toggle */}
          <button
            id="btn-toggle-all-boxes"
            data-testid="btn-toggle-all-boxes"
            type="button"
            onClick={toggleAllBoxes}
            title="باز یا بسته کردن کشویی تمام باکس‌های صفحه"
            className="h-8 px-2.5 rounded-md text-xs font-bold border border-slate-300 bg-slate-100 hover:bg-slate-200 text-slate-800 flex items-center gap-1 transition whitespace-nowrap"
          >
            {allExpanded ? (
              <>
                <span>بستن باکس‌ها ▴</span>
                <ChevronUp className="h-3.5 w-3.5 text-slate-600" />
              </>
            ) : (
              <>
                <span>باز کردن همه باکس‌ها ▾</span>
                <ChevronDown className="h-3.5 w-3.5 text-slate-600" />
              </>
            )}
          </button>

          {/* Dataset Profile Switcher & Audit Pill */}
          <button
            id="settings-header-btn"
            type="button"
            onClick={onOpenSettings}
            title={`تنظیمات پروفایل دیتاست (${activeProfile?.name || 'NBA'})`}
            className="h-8 px-2.5 rounded-md text-xs font-semibold border border-orange-200 bg-orange-50/50 hover:bg-orange-100/60 text-slate-800 flex items-center gap-1.5 transition"
          >
            <Settings className="h-3.5 w-3.5 text-orange-700" />
            <span dir="ltr" className="font-mono text-[11px] font-bold">
              NBA · {timeframe} ·{' '}
              {!audit ? 'EMPTY' : `${audit.settled_rows.toLocaleString()}+${audit.pending_rows}`}
            </span>
          </button>

          {activeProfile?.spreadsheet_url && (
            <a
              href={activeProfile.spreadsheet_url}
              target="_blank"
              rel="noopener noreferrer"
              title={`منبع Read-Only شیت گوگل: ${activeProfile.sheet_tab}`}
              className="hidden 2xl:inline-flex h-8 px-2.5 rounded-md border border-emerald-200 bg-emerald-50/70 hover:bg-emerald-100/70 text-emerald-900 text-[11px] font-semibold items-center gap-1 transition"
            >
              <FileSpreadsheet className="h-3.5 w-3.5 text-emerald-600" />
              <span dir="ltr" className="font-mono">
                {activeProfile.sheet_tab}
              </span>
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
              title="خروج امن و قفل مجدد برنامه"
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
              <span className="rounded bg-gradient-to-r from-slate-800 to-orange-700 text-orange-50 px-1.5 py-0.5 text-[10px] font-mono font-extrabold border border-orange-400/30">
                NBA Basketball
              </span>
              <span
                className={`rounded text-white px-1.5 py-0.5 text-[10px] font-mono font-bold ${
                  isTricode ? 'bg-indigo-700' : 'bg-orange-600'
                }`}
              >
                {isTricode ? '94-COL TRICODE' : '94-COL FULL_NAME'}
              </span>
            </div>
            <div className="text-[10px] font-mono text-slate-500 flex items-center gap-1 mt-0.2 flex-wrap">
              {chainSteps.length > 0 ? (
                <>
                  {chainSteps.slice(0, 5).map((st, i) => (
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
                  <span className="font-bold text-slate-800">REF-3</span>
                  <span>→</span>
                  <span>DEG1/2/3</span>
                  <span>→</span>
                  <span>ASC/MC</span>
                  <span>→</span>
                  <span className="text-orange-700 font-extrabold">MIN-5</span>
                </>
              )}
            </div>
          </div>
        </div>
      </div>
    </header>
  );
};
