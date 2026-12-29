import React, { useEffect, useState } from 'react';
import { Check, Database, FileSpreadsheet, Plus, RefreshCw, Save, Trash2, X } from 'lucide-react';
import {
  CORE_LOCKED_PROFILE_IDS,
  DATASET_MODE_META,
  DATASET_MODES_ORDER,
  DatasetMode,
  DatasetProfile,
  GematriaMode,
  SheetsConfig,
} from '../types';

interface Props {
  isOpen: boolean;
  onClose: () => void;
  profiles: DatasetProfile[];
  activeProfileId: string;
  hasServiceAccountEnv: boolean;
  sheetsConfig: SheetsConfig | null;
  isSyncingSheets?: boolean;
  onSaveSheetsConfig: (payload: {
    spreadsheet_url: string;
    player_j1_tab: string;
    scenario_c_tab: string;
    scenario_b_tab: string;
    fullname_tab: string;
    tricode_tab: string;
    sync_now: boolean;
  }) => Promise<void>;
  onSwitchProfile: (id: string) => void;
  onCreateProfile: (payload: {
    name: string;
    symbol: string;
    spreadsheet_url: string;
    sheet_tab: string;
    gematria_mode: GematriaMode;
    auto_sync: boolean;
  }) => Promise<void>;
  onDeleteProfile: (id: string) => Promise<void>;
}

export const ProfileSettingsModal: React.FC<Props> = ({
  isOpen,
  onClose,
  profiles,
  activeProfileId,
  hasServiceAccountEnv,
  sheetsConfig,
  isSyncingSheets = false,
  onSaveSheetsConfig,
  onSwitchProfile,
  onCreateProfile,
  onDeleteProfile,
}) => {
  const [wbUrl, setWbUrl] = useState(sheetsConfig?.spreadsheet_url || '');
  const [pj1Tab, setPj1Tab] = useState(
    sheetsConfig?.player_j1_tab || DATASET_MODE_META.PLAYER_J1.primary_tab
  );
  const [scTab, setScTab] = useState(
    sheetsConfig?.scenario_c_tab || DATASET_MODE_META.SCENARIO_C.primary_tab
  );
  const [sbTab, setSbTab] = useState(
    sheetsConfig?.scenario_b_tab || DATASET_MODE_META.SCENARIO_B.primary_tab
  );
  const [fnTab, setFnTab] = useState(
    sheetsConfig?.fullname_tab || DATASET_MODE_META.FULL_NAME.primary_tab
  );
  const [trTab, setTrTab] = useState(
    sheetsConfig?.tricode_tab || DATASET_MODE_META.TRICODE.primary_tab
  );
  const [savingSheets, setSavingSheets] = useState(false);

  const [name, setName] = useState('');
  const [gematriaMode, setGematriaMode] = useState<DatasetMode>('PLAYER_J1');
  const [sheetUrl, setSheetUrl] = useState('');
  const [sheetTab, setSheetTab] = useState('');
  const [autoSync, setAutoSync] = useState(false);
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    if (isOpen) {
      setWbUrl(sheetsConfig?.spreadsheet_url || '');
      setPj1Tab(sheetsConfig?.player_j1_tab || DATASET_MODE_META.PLAYER_J1.primary_tab);
      setScTab(sheetsConfig?.scenario_c_tab || DATASET_MODE_META.SCENARIO_C.primary_tab);
      setSbTab(sheetsConfig?.scenario_b_tab || DATASET_MODE_META.SCENARIO_B.primary_tab);
      setFnTab(sheetsConfig?.fullname_tab || DATASET_MODE_META.FULL_NAME.primary_tab);
      setTrTab(sheetsConfig?.tricode_tab || DATASET_MODE_META.TRICODE.primary_tab);
    }
  }, [isOpen, sheetsConfig]);

  if (!isOpen) return null;

  const handleSaveSheets = async (syncNow: boolean) => {
    setSavingSheets(true);
    try {
      await onSaveSheetsConfig({
        spreadsheet_url: wbUrl.trim(),
        player_j1_tab: pj1Tab.trim() || DATASET_MODE_META.PLAYER_J1.primary_tab,
        scenario_c_tab: scTab.trim() || DATASET_MODE_META.SCENARIO_C.primary_tab,
        scenario_b_tab: sbTab.trim() || DATASET_MODE_META.SCENARIO_B.primary_tab,
        fullname_tab: fnTab.trim() || DATASET_MODE_META.FULL_NAME.primary_tab,
        tricode_tab: trTab.trim() || DATASET_MODE_META.TRICODE.primary_tab,
        sync_now: syncNow,
      });
      if (syncNow) {
        onClose();
      }
    } finally {
      setSavingSheets(false);
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!name.trim()) return;
    setSubmitting(true);
    try {
      await onCreateProfile({
        name: name.trim(),
        symbol: 'NBA',
        spreadsheet_url: sheetUrl.trim(),
        sheet_tab: sheetTab.trim(),
        gematria_mode: gematriaMode,
        auto_sync: autoSync && Boolean(sheetUrl.trim()),
      });
      setName('');
      setSheetUrl('');
      setSheetTab('');
    } finally {
      setSubmitting(false);
    }
  };

  const busySheets = savingSheets || isSyncingSheets;

  return (
    <div
      dir="rtl"
      data-testid="sheets-settings-modal"
      className="fixed inset-0 z-50 bg-slate-900/45 backdrop-blur-[2px] flex items-center justify-center p-4"
    >
      <div className="w-full max-w-3xl bg-white border border-slate-200 rounded-xl shadow-xl overflow-hidden text-slate-900">
        <div className="px-5 py-3.5 bg-slate-50 border-b border-slate-200 flex items-center justify-between">
          <div className="flex items-center gap-2">
            <FileSpreadsheet className="w-4 h-4 text-emerald-700" />
            <h3 className="text-sm font-extrabold text-slate-900">
              تنظیمات Read-Only هر ۵ تب آپلودر Google Sheets و ۵ اسلات ایزوله در /app/data
            </h3>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1 rounded-lg hover:bg-slate-200/70 text-slate-500"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="p-5 space-y-4 max-h-[82vh] overflow-y-auto">
          <div className="rounded-xl p-4 bg-gradient-to-br from-emerald-50/75 via-white to-sky-50/50 border border-emerald-300 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
              <div className="font-extrabold text-slate-900 flex items-center gap-1.5">
                <Database className="w-4 h-4 text-emerald-700" />
                <span>اتصال ۱۰۰٪ Read-Only به ۵ تب شیت ۵ فصله NBA (/app/data/sheets_config.json)</span>
              </div>
              <span
                className={`px-2 py-0.5 rounded font-mono font-bold ltr-num text-[11px] ${
                  hasServiceAccountEnv
                    ? 'bg-emerald-100 text-emerald-900 border border-emerald-300'
                    : 'bg-amber-100 text-amber-950 border border-amber-300'
                }`}
              >
                {hasServiceAccountEnv
                  ? 'GOOGLE_SERVICE_ACCOUNT_JSON: ACTIVE ✓'
                  : 'GOOGLE_SERVICE_ACCOUNT_JSON: NOT SET'}
              </span>
            </div>

            <div className="space-y-1.5">
              <label className="block text-[11px] font-bold text-slate-700">
                آدرس یا شناسه گوگل‌شیت ۵ فصله (Google Sheet URL / ID):
              </label>
              <input
                id="input-sheets-config-url"
                data-testid="input-sheets-config-url"
                type="text"
                dir="ltr"
                value={wbUrl}
                onChange={(e) => setWbUrl(e.target.value)}
                placeholder="https://docs.google.com/spreadsheets/d/.../edit"
                className="w-full px-3 py-2 rounded-lg bg-white border border-slate-300 text-xs font-mono ltr-num focus:outline-none focus:ring-2 focus:ring-emerald-600"
              />
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2.5">
              <div className="space-y-1">
                <label className="block text-[11px] font-extrabold text-emerald-800">
                  ۱. PLAYER_J1 ★ (فالبک: NBA_94COL_PLAYER_J1):
                </label>
                <input
                  id="input-sheets-player-j1-tab"
                  type="text"
                  dir="ltr"
                  value={pj1Tab}
                  onChange={(e) => setPj1Tab(e.target.value)}
                  className="w-full px-2.5 py-1.5 rounded-lg bg-white border border-emerald-400 text-xs font-mono font-bold ltr-num"
                />
              </div>

              <div className="space-y-1">
                <label className="block text-[11px] font-bold text-violet-800">
                  ۲. SCENARIO_C (تیم+استادیوم+ASC/DSC):
                </label>
                <input
                  id="input-sheets-scenario-c-tab"
                  type="text"
                  dir="ltr"
                  value={scTab}
                  onChange={(e) => setScTab(e.target.value)}
                  className="w-full px-2.5 py-1.5 rounded-lg bg-white border border-violet-300 text-xs font-mono font-bold ltr-num"
                />
              </div>

              <div className="space-y-1">
                <label className="block text-[11px] font-bold text-purple-800">
                  ۳. SCENARIO_B (تیم+استادیوم بدون افق):
                </label>
                <input
                  id="input-sheets-scenario-b-tab"
                  type="text"
                  dir="ltr"
                  value={sbTab}
                  onChange={(e) => setSbTab(e.target.value)}
                  className="w-full px-2.5 py-1.5 rounded-lg bg-white border border-purple-300 text-xs font-mono font-bold ltr-num"
                />
              </div>

              <div className="space-y-1">
                <label className="block text-[11px] font-bold text-orange-800">
                  ۴. FULL_NAME (نام کامل تک‌لایه):
                </label>
                <input
                  id="input-sheets-fullname-tab"
                  type="text"
                  dir="ltr"
                  value={fnTab}
                  onChange={(e) => setFnTab(e.target.value)}
                  className="w-full px-2.5 py-1.5 rounded-lg bg-white border border-orange-300 text-xs font-mono font-bold ltr-num"
                />
              </div>

              <div className="space-y-1">
                <label className="block text-[11px] font-bold text-indigo-800">
                  ۵. TRICODE (کد ۳حرفی تک‌لایه):
                </label>
                <input
                  id="input-sheets-tricode-tab"
                  type="text"
                  dir="ltr"
                  value={trTab}
                  onChange={(e) => setTrTab(e.target.value)}
                  className="w-full px-2.5 py-1.5 rounded-lg bg-white border border-indigo-300 text-xs font-mono font-bold ltr-num"
                />
              </div>
            </div>

            {sheetsConfig?.last_synced_at && (
              <div className="text-[11px] text-emerald-800 font-mono" dir="ltr">
                Last Synced: {sheetsConfig.last_synced_at} ({sheetsConfig.last_sync_source || 'gsheet'})
              </div>
            )}

            <div className="flex flex-wrap items-center justify-end gap-2 pt-1">
              <button
                id="btn-save-sheets-config-only"
                data-testid="btn-save-sheets-config-only"
                type="button"
                disabled={busySheets}
                onClick={() => handleSaveSheets(false)}
                className="px-3 py-1.5 rounded-lg border border-slate-300 bg-white hover:bg-slate-50 text-xs font-bold text-slate-800 flex items-center gap-1.5 disabled:opacity-50"
              >
                <Save className="w-3.5 h-3.5 text-slate-600" />
                <span>ذخیره تنظیمات ۵ تب</span>
              </button>

              <button
                id="btn-save-and-sync-sheets"
                data-testid="btn-save-and-sync-sheets"
                type="button"
                disabled={busySheets || !wbUrl.trim()}
                onClick={() => handleSaveSheets(true)}
                className="px-3.5 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-extrabold flex items-center gap-1.5 shadow-2xs disabled:opacity-50"
              >
                <RefreshCw className={`w-3.5 h-3.5 ${busySheets ? 'animate-spin' : ''}`} />
                <span>
                  {busySheets
                    ? 'در حال همگام‌سازی هر ۵ تب...'
                    : 'ذخیره و همگام‌سازی هر ۵ تب از Google Sheets'}
                </span>
              </button>
            </div>
          </div>

          <div className="space-y-2">
            {profiles.map((p) => {
              const isActive = p.id === activeProfileId;
              const isLockedCore = CORE_LOCKED_PROFILE_IDS.includes(p.id);
              const modeBadge = p.dataset_mode || p.gematria_mode || 'PLAYER_J1';
              return (
                <div
                  key={p.id}
                  className={`rounded-lg p-3 border flex flex-wrap items-center justify-between gap-2 ${
                    isActive ? 'bg-emerald-50/70 border-emerald-400' : 'bg-white border-slate-200'
                  }`}
                >
                  <div className="space-y-0.5 min-w-0">
                    <div className="flex items-center gap-2 flex-wrap">
                      <span className="text-xs font-bold text-slate-800">{p.name}</span>
                      <span className="text-[10px] px-1.5 py-0.5 rounded bg-slate-900 text-amber-300 font-mono font-bold">
                        {modeBadge}
                      </span>
                      <span
                        className={`text-[10px] px-1.5 py-0.5 rounded font-bold ${
                          p.has_parquet
                            ? 'bg-emerald-100 text-emerald-800'
                            : 'bg-amber-100 text-amber-900'
                        }`}
                      >
                        {p.has_parquet ? 'Parquet ایزوله آماده ✓' : 'خالی — آماده سینک یا آپلود'}
                      </span>
                    </div>
                    <div className="text-[11px] text-slate-500 ltr-num truncate max-w-xl">
                      Tab: <span className="font-mono text-slate-700">{p.sheet_tab || '—'}</span> · Fallback:{' '}
                      <span className="font-mono text-slate-600">{p.fallback_tab || '—'}</span> · Source:{' '}
                      <span className="text-orange-700 font-medium">
                        {p.last_sync_source || 'Clean Empty Boot'}
                      </span>
                    </div>
                  </div>

                  <div className="flex items-center gap-1.5">
                    {isActive ? (
                      <span className="px-2.5 py-1 rounded bg-emerald-600 text-white font-semibold text-xs flex items-center gap-1">
                        <Check className="w-3.5 h-3.5" />
                        <span>فعال</span>
                      </span>
                    ) : (
                      <button
                        type="button"
                        onClick={() => onSwitchProfile(p.id)}
                        className="px-2.5 py-1 rounded bg-white hover:bg-slate-50 border border-slate-300 text-xs font-medium text-slate-700"
                      >
                        انتخاب
                      </button>
                    )}

                    {!isLockedCore && !p.is_default && (
                      <button
                        type="button"
                        onClick={() => onDeleteProfile(p.id)}
                        className="p-1.5 rounded hover:bg-red-50 text-slate-400 hover:text-red-600"
                      >
                        <Trash2 className="w-4 h-4" />
                      </button>
                    )}
                  </div>
                </div>
              );
            })}
          </div>

          <form onSubmit={handleSubmit} className="space-y-3 pt-3 border-t border-slate-200">
            <h4 className="text-xs font-bold text-slate-700">
              افزودن پروفایل سفارشی تحقیقاتی NBA (ایزوله در /app/data/datasets/):
            </h4>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <input
                type="text"
                required
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="نام نمایشی (مثلاً NBA Custom J1 Test)"
                className="w-full px-3 py-2 rounded-lg bg-white border border-slate-300 text-xs"
              />
              <select
                value={gematriaMode}
                onChange={(e) => setGematriaMode(e.target.value as DatasetMode)}
                className="w-full px-3 py-2 rounded-lg bg-white border border-slate-300 text-xs font-bold"
              >
                {DATASET_MODES_ORDER.map((m) => (
                  <option key={m} value={m}>
                    {DATASET_MODE_META[m].short_fa} — {DATASET_MODE_META[m].subtitle_fa}
                  </option>
                ))}
              </select>
            </div>
            <input
              type="text"
              value={sheetUrl}
              onChange={(e) => setSheetUrl(e.target.value)}
              placeholder="Google Sheet URL / Spreadsheet ID (اختیاری)"
              className="w-full px-3 py-2 rounded-lg bg-white border border-slate-300 text-xs ltr-num"
            />
            <input
              type="text"
              value={sheetTab}
              onChange={(e) => setSheetTab(e.target.value)}
              placeholder="Sheet Tab Name (اختیاری)"
              className="w-full px-3 py-2 rounded-lg bg-white border border-slate-300 text-xs ltr-num"
            />
            <label className="flex items-center gap-2 text-xs text-slate-600 cursor-pointer">
              <input
                type="checkbox"
                checked={autoSync}
                onChange={(e) => setAutoSync(e.target.checked)}
                className="accent-emerald-600"
              />
              <span>در صورت وارد کردن آدرس شیت، بلافاصله Sync Read-Only انجام شود</span>
            </label>
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={onClose}
                className="px-3.5 py-1.5 rounded-lg border border-slate-300 text-xs font-medium text-slate-600 hover:bg-slate-50"
              >
                بستن
              </button>
              <button
                type="submit"
                disabled={submitting}
                className="px-3.5 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-semibold flex items-center gap-1 disabled:opacity-50"
              >
                <Plus className="w-3.5 h-3.5" />
                <span>افزودن پروفایل</span>
              </button>
            </div>
          </form>
        </div>
      </div>
    </div>
  );
};
