import React, { useState } from 'react';
import { Check, Database, Plus, Trash2, X } from 'lucide-react';
import { DatasetProfile, GematriaMode } from '../types';

interface Props {
  isOpen: boolean;
  onClose: () => void;
  profiles: DatasetProfile[];
  activeProfileId: string;
  hasServiceAccountEnv: boolean;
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
  onSwitchProfile,
  onCreateProfile,
  onDeleteProfile,
}) => {
  const [name, setName] = useState('');
  const [gematriaMode, setGematriaMode] = useState<GematriaMode>('FULL_NAME');
  const [sheetUrl, setSheetUrl] = useState('');
  const [sheetTab, setSheetTab] = useState('');
  const [autoSync, setAutoSync] = useState(false);
  const [submitting, setSubmitting] = useState(false);

  if (!isOpen) return null;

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

  return (
    <div
      dir="rtl"
      className="fixed inset-0 z-50 bg-slate-900/40 backdrop-blur-[2px] flex items-center justify-center p-4"
    >
      <div className="w-full max-w-2xl bg-white border border-slate-200 rounded-xl shadow-xl overflow-hidden text-slate-900">
        <div className="px-5 py-3.5 bg-slate-50 border-b border-slate-200 flex items-center justify-between">
          <div className="flex items-center gap-2">
            <Database className="w-4 h-4 text-orange-600" />
            <h3 className="text-sm font-bold text-slate-800">
              مدیریت جداول ۹۴ ستونی بسکتبال NBA (FULL_NAME و TRICODE روی /app/data)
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

        <div className="p-5 space-y-4 max-h-[80vh] overflow-y-auto">
          <div className="rounded-lg p-3 bg-slate-50 border border-slate-200 text-xs flex flex-wrap items-center justify-between gap-2">
            <span className="text-slate-600">
              ورودی داده NBA:{' '}
              <strong className="text-orange-700">
                ساخت خودکار فصل از فید رسمی cdn.nba.com یا آپلود مستقیم اکسل ۹۴ ستونی (.xlsx / .csv)
              </strong>
            </span>
            <span
              className={`px-2 py-0.5 rounded font-semibold ltr-num text-[11px] ${
                hasServiceAccountEnv
                  ? 'bg-emerald-100 text-emerald-800'
                  : 'bg-orange-100 text-orange-900'
              }`}
            >
              {hasServiceAccountEnv
                ? 'GOOGLE_SERVICE_ACCOUNT_JSON: ACTIVE'
                : 'NBA CDN + Parquet /app/data'}
            </span>
          </div>

          <div className="space-y-2">
            {profiles.map((p) => {
              const isActive = p.id === activeProfileId;
              const isLockedCore = p.id === 'nba_fullname' || p.id === 'nba_tricode';
              return (
                <div
                  key={p.id}
                  className={`rounded-lg p-3 border flex flex-wrap items-center justify-between gap-2 ${
                    isActive
                      ? 'bg-orange-50/70 border-orange-300'
                      : 'bg-white border-slate-200'
                  }`}
                >
                  <div className="space-y-0.5 min-w-0">
                    <div className="flex items-center gap-2 flex-wrap">
                      <span className="text-xs font-bold text-slate-800">{p.name}</span>
                      <span className="text-[10px] px-1.5 py-0.5 rounded bg-slate-900 text-amber-300 font-mono font-bold">
                        {p.gematria_mode || (p.id.includes('tricode') ? 'TRICODE' : 'FULL_NAME')}
                      </span>
                      <span
                        className={`text-[10px] px-1.5 py-0.5 rounded font-bold ${
                          p.has_parquet
                            ? 'bg-emerald-100 text-emerald-800'
                            : 'bg-amber-100 text-amber-900'
                        }`}
                      >
                        {p.has_parquet ? 'Parquet آماده' : 'خالی — آماده همگام‌سازی فصل یا آپلود اکسل'}
                      </span>
                    </div>
                    <div className="text-[11px] text-slate-500 ltr-num truncate max-w-md">
                      Source:{' '}
                      <span className="text-orange-700 font-medium">
                        {p.last_sync_source || 'Clean Empty Boot'}
                      </span>
                    </div>
                  </div>

                  <div className="flex items-center gap-1.5">
                    {isActive ? (
                      <span className="px-2.5 py-1 rounded bg-orange-600 text-white font-semibold text-xs flex items-center gap-1">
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
              افزودن پروفایل سفارشی تحقیقاتی NBA (۹۴ ستونی):
            </h4>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <input
                type="text"
                required
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="نام نمایشی (مثلاً NBA Custom 94-Col)"
                className="w-full px-3 py-2 rounded-lg bg-white border border-slate-300 text-xs focus:outline-none focus:ring-1 focus:ring-orange-500"
              />
              <select
                value={gematriaMode}
                onChange={(e) => setGematriaMode(e.target.value as GematriaMode)}
                className="w-full px-3 py-2 rounded-lg bg-white border border-slate-300 text-xs font-bold focus:outline-none focus:ring-1 focus:ring-orange-500"
              >
                <option value="FULL_NAME">حالت جمتریا: FULL_NAME (نام کامل تیم)</option>
                <option value="TRICODE">حالت جمتریا: TRICODE (کد ۳حرفی)</option>
              </select>
            </div>
            <input
              type="text"
              value={sheetUrl}
              onChange={(e) => setSheetUrl(e.target.value)}
              placeholder="Google Sheet URL / Spreadsheet ID (اختیاری)"
              className="w-full px-3 py-2 rounded-lg bg-white border border-slate-300 text-xs ltr-num focus:outline-none focus:ring-1 focus:ring-orange-500"
            />
            <input
              type="text"
              value={sheetTab}
              onChange={(e) => setSheetTab(e.target.value)}
              placeholder="Sheet Tab Name (اختیاری)"
              className="w-full px-3 py-2 rounded-lg bg-white border border-slate-300 text-xs ltr-num focus:outline-none focus:ring-1 focus:ring-orange-500"
            />
            <label className="flex items-center gap-2 text-xs text-slate-600 cursor-pointer">
              <input
                type="checkbox"
                checked={autoSync}
                onChange={(e) => setAutoSync(e.target.checked)}
                className="accent-orange-600"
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
                className="px-3.5 py-1.5 rounded-lg bg-orange-600 hover:bg-orange-700 text-white text-xs font-semibold flex items-center gap-1 disabled:opacity-50"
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
