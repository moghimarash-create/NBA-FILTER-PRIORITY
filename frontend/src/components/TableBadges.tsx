import React from 'react';

export const ASSET_PRICE_DECIMALS = 0;

export const ElementCell: React.FC<{ value: string; highlight?: boolean }> = ({
  value,
  highlight = false,
}) => {
  const raw = (value || '').trim();
  if (!raw) return <span className="text-slate-300">—</span>;

  const upper = raw.toUpperCase();
  let colorClass = 'text-slate-700';
  if (upper.includes('EARTH')) colorClass = 'text-green-700';
  else if (upper.includes('AIR')) colorClass = 'text-blue-600';
  else if (upper.includes('FIRE')) colorClass = 'text-orange-600';
  else if (upper.includes('WATER')) colorClass = 'text-cyan-600';

  const parts = raw.split(/\s+/);
  const numPart = parts[0] || '';
  const elemPart = parts.slice(1).join(' ');

  return (
    <span
      className={`ltr-num text-[12px] whitespace-nowrap ${colorClass} ${
        highlight ? 'font-bold underline decoration-dotted underline-offset-4' : 'font-medium'
      }`}
    >
      {numPart}
      {elemPart ? <span className="text-[10px] ml-1">{elemPart}</span> : null}
    </span>
  );
};

export const ResultBadge: React.FC<{ dir: string; showTeamRole?: boolean }> = ({
  dir,
  showTeamRole = false,
}) => {
  const d = (dir || '').toUpperCase();
  if (d === 'UP') {
    return (
      <span
        title="UP = برد تیم میزبان (Home Win)"
        className="inline-flex items-center justify-center rounded px-2 py-0.5 text-[11px] font-bold min-w-[44px] bg-emerald-100 text-emerald-800 ring-1 ring-emerald-300 whitespace-nowrap"
      >
        {showTeamRole ? 'UP · میزبان' : 'UP'}
      </span>
    );
  }
  if (d === 'DOWN') {
    return (
      <span
        title="DOWN = برد تیم میهمان (Away Win)"
        className="inline-flex items-center justify-center rounded px-2 py-0.5 text-[11px] font-bold min-w-[44px] bg-rose-100 text-rose-800 ring-1 ring-rose-300 whitespace-nowrap"
      >
        {showTeamRole ? 'DOWN · میهمان' : 'DOWN'}
      </span>
    );
  }
  if (d === 'PENDING') {
    return (
      <span className="inline-flex items-center justify-center rounded px-2 py-0.5 text-[10px] font-bold min-w-[56px] bg-amber-100 text-amber-800 ring-1 ring-amber-300 ltr-num">
        PENDING
      </span>
    );
  }
  return <span className="text-slate-400 text-xs">—</span>;
};

export const formatPrice = (val: number | null | undefined): string => {
  if (val === null || val === undefined || Number.isNaN(val)) return '—';
  return Math.round(val).toLocaleString('en-US');
};
