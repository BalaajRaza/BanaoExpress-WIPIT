import React, { useEffect } from 'react';

/**
 * Building blocks shared by the landing sections.
 * Light sections sit on PAPER; glass panels need the soft color fields (`ColorField`) behind them to read as glass.
 */

export const PAPER = '#F6F5FB';
export const INK = '#110E1F';

/** Frosted panel. `tone="light"` for paper sections, `tone="dark"` over the hero and pricing. */
export const Glass: React.FC<React.HTMLAttributes<HTMLDivElement> & { tone?: 'light' | 'dark'; as?: 'div' | 'article' }> = ({
  tone = 'light',
  as = 'div',
  className = '',
  children,
  ...rest
}) => {
  const skin =
    tone === 'light'
      ? 'bg-white/55 border-white/80 shadow-[0_1px_0_rgba(255,255,255,0.9)_inset,0_24px_60px_-28px_rgba(76,29,149,0.28)] backdrop-blur-xl'
      : 'bg-white/[0.06] border-white/[0.12] shadow-[0_1px_0_rgba(255,255,255,0.08)_inset,0_30px_80px_-40px_rgba(0,0,0,0.8)] backdrop-blur-xl';
  const Tag = as;
  return (
    <Tag className={`rounded-2xl border ${skin} ${className}`} {...rest}>
      {children}
    </Tag>
  );
};

/**
 * Soft blurred color behind glass. It leans toward the cursor by `depth` pixels, driven by the `--bx` / `--by`
 * variables that `useBlushes` sets on the section (-1..1). Blobs with different depths give a little parallax.
 */
export const ColorField: React.FC<{ className?: string; color: string; depth?: number }> = ({ className = '', color, depth = 40 }) => (
  <div aria-hidden="true" className={`pointer-events-none absolute ${className}`}>
    <div
      className="size-full rounded-full blur-[80px]"
      style={{ background: color, transform: `translate3d(calc(var(--bx, 0) * ${depth}px), calc(var(--by, 0) * ${depth}px), 0)` }}
    />
  </div>
);

/** Feed the section's pointer position to its ColorFields (eased, so the blobs drift rather than jump). */
export function useBlushes(ref: React.RefObject<HTMLElement>) {
  useEffect(() => {
    const el = ref.current;
    if (!el || prefersReducedMotion()) return;
    const target = { x: 0, y: 0 };
    const pos = { x: 0, y: 0 };
    let raf = 0;
    const step = () => {
      pos.x += (target.x - pos.x) * 0.05;
      pos.y += (target.y - pos.y) * 0.05;
      el.style.setProperty('--bx', pos.x.toFixed(4));
      el.style.setProperty('--by', pos.y.toFixed(4));
      raf = Math.abs(target.x - pos.x) + Math.abs(target.y - pos.y) > 0.002 ? requestAnimationFrame(step) : 0;
    };
    const kick = () => {
      if (!raf) raf = requestAnimationFrame(step);
    };
    const onMove = (e: PointerEvent) => {
      const r = el.getBoundingClientRect();
      target.x = ((e.clientX - r.left) / r.width - 0.5) * 2;
      target.y = ((e.clientY - r.top) / r.height - 0.5) * 2;
      kick();
    };
    const onLeave = () => {
      target.x = 0;
      target.y = 0;
      kick();
    };
    el.addEventListener('pointermove', onMove);
    el.addEventListener('pointerleave', onLeave);
    return () => {
      el.removeEventListener('pointermove', onMove);
      el.removeEventListener('pointerleave', onLeave);
      cancelAnimationFrame(raf);
    };
  }, [ref]);
}

/** A status written as a colored square and a word. No capsule. */
export const Status: React.FC<{ tone: 'violet' | 'emerald' | 'amber' | 'slate'; children: React.ReactNode; className?: string }> = ({ tone, children, className = '' }) => {
  const dot = { violet: 'bg-violet-500', emerald: 'bg-emerald-500', amber: 'bg-amber-500', slate: 'bg-slate-400' }[tone];
  const text = { violet: 'text-violet-700', emerald: 'text-emerald-700', amber: 'text-amber-700', slate: 'text-slate-500' }[tone];
  return (
    <span className={`inline-flex items-center gap-1.5 whitespace-nowrap text-[12px] font-medium ${text} ${className}`}>
      <span className={`size-1.5 rounded-[1px] ${dot}`} />
      {children}
    </span>
  );
};

export const Avatar: React.FC<{ initials: string; src?: string | null; className?: string }> = ({ initials, src, className = 'size-8 text-[11px]' }) =>
  src ? (
    <img src={src} alt="" className={`${className} rounded-lg object-cover`} />
  ) : (
    <span className={`${className} inline-flex items-center justify-center rounded-lg bg-violet-600 font-semibold text-white`}>{initials}</span>
  );

export function initialsOf(name: string | undefined | null): string {
  const parts = (name || '').trim().split(/\s+/).filter(Boolean);
  if (!parts.length) return '?';
  return ((parts[0][0] || '') + (parts.length > 1 ? parts[parts.length - 1][0] : '')).toUpperCase();
}

export function prefersReducedMotion(): boolean {
  return typeof window !== 'undefined' && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
}
