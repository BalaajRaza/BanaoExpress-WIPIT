import React from 'react';

/**
 * Small presentation primitives shared across screens.
 * Pattern: headline (short) -> evidence (chips / stats) -> details (collapsed) -> actions (short verbs).
 * Colour carries severity: danger = blocks or misses a deadline, warn = a risk, info = neutral, ok = fine.
 */
export type Tone = 'danger' | 'warn' | 'info' | 'ok' | 'neutral';

export const TONE: Record<Tone, { border: string; bg: string; text: string; soft: string; solid: string }> = {
  danger: { border: 'border-rose-200', bg: 'bg-rose-50', text: 'text-rose-800', soft: 'bg-rose-100 text-rose-700', solid: 'bg-rose-500' },
  warn: { border: 'border-amber-200', bg: 'bg-amber-50', text: 'text-amber-900', soft: 'bg-amber-100 text-amber-800', solid: 'bg-amber-500' },
  info: { border: 'border-sky-200', bg: 'bg-sky-50', text: 'text-sky-900', soft: 'bg-sky-100 text-sky-800', solid: 'bg-sky-500' },
  ok: { border: 'border-emerald-200', bg: 'bg-emerald-50', text: 'text-emerald-900', soft: 'bg-emerald-100 text-emerald-800', solid: 'bg-emerald-500' },
  neutral: { border: 'border-slate-200', bg: 'bg-white', text: 'text-slate-800', soft: 'bg-slate-100 text-slate-600', solid: 'bg-slate-400' },
};

/** A short label: a cause, a role, a count. */
export const Chip: React.FC<{ tone?: Tone; icon?: React.ReactNode; title?: string; children: React.ReactNode }> = ({
  tone = 'neutral', icon, title, children,
}) => (
  <span title={title} className={`inline-flex items-center gap-1 px-1.5 py-0.5 rounded-md text-[11px] font-medium leading-4 ${TONE[tone].soft}`}>
    {icon}{children}
  </span>
);

const AVATAR_COLORS = ['bg-violet-100 text-violet-700', 'bg-sky-100 text-sky-700', 'bg-emerald-100 text-emerald-700',
  'bg-amber-100 text-amber-800', 'bg-rose-100 text-rose-700', 'bg-teal-100 text-teal-700', 'bg-indigo-100 text-indigo-700'];

/** A person's initials in a colour that stays the same for the same name. */
export const Avatar: React.FC<{ name?: string | null; size?: 'sm' | 'md' }> = ({ name, size = 'sm' }) => {
  const label = (name || '').trim();
  const dim = size === 'md' ? 'w-7 h-7 text-[11px]' : 'w-5 h-5 text-[9px]';
  if (!label) return <span className={`${dim} inline-flex items-center justify-center rounded-full bg-slate-100 text-slate-400 font-semibold shrink-0`} aria-hidden>?</span>;
  const initials = label.split(/\s+/).slice(0, 2).map((p) => p[0]?.toUpperCase() || '').join('');
  let hash = 0;
  for (const ch of label) hash = (hash * 31 + ch.charCodeAt(0)) >>> 0;
  return (
    <span title={label} className={`${dim} inline-flex items-center justify-center rounded-full font-semibold shrink-0 ${AVATAR_COLORS[hash % AVATAR_COLORS.length]}`}>
      {initials}
    </span>
  );
};

/** A number with a label underneath. */
export const Stat: React.FC<{ label: string; value: React.ReactNode; tone?: Tone }> = ({ label, value, tone = 'neutral' }) => (
  <div className="min-w-0">
    <div className={`text-sm font-semibold tabular-nums ${tone === 'neutral' ? 'text-slate-900' : TONE[tone].text}`}>{value}</div>
    <div className="text-[11px] text-slate-500">{label}</div>
  </div>
);

/** A bar showing `value` out of `max`. */
export const MeterBar: React.FC<{ value: number; max: number; tone?: Tone; label?: string }> = ({ value, max, tone = 'warn', label }) => {
  const pct = max > 0 ? Math.max(4, Math.min(100, (value / max) * 100)) : 0;
  return (
    <div className="h-1.5 w-full rounded-full bg-slate-100 overflow-hidden" role="img" aria-label={label}>
      <div className={`h-full rounded-full ${TONE[tone].solid}`} style={{ width: `${pct}%` }} />
    </div>
  );
};
