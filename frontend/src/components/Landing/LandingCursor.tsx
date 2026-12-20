import React, { useEffect, useRef, useState } from 'react';
import { prefersReducedMotion } from './primitives';

/** Things that turn the crosshair into a ring. */
const INTERACTIVE = 'a, button, input, select, textarea, label, summary, [role="button"], [role="tab"], article';

/**
 * The landing page's cursor: a crosshair that eases after the pointer, and becomes a ring over anything you can
 * use. Only for fine pointers (mouse, trackpad). The native cursor is hidden by the `lp-cursor-none` class that
 * LandingPage sets while this is active.
 */
export const LandingCursor: React.FC<{ onActiveChange: (active: boolean) => void }> = ({ onActiveChange }) => {
  const ref = useRef<HTMLDivElement>(null);
  const [hover, setHover] = useState(false);
  const [visible, setVisible] = useState(false);
  const [enabled] = useState(() => typeof window !== 'undefined' && window.matchMedia('(pointer: fine)').matches);

  useEffect(() => {
    onActiveChange(enabled);
    if (!enabled) return;
    const el = ref.current;
    if (!el) return;
    const ease = prefersReducedMotion() ? 1 : 0.2;
    const target = { x: -100, y: -100 };
    const pos = { x: -100, y: -100 };
    let raf = 0;

    const onMove = (e: PointerEvent) => {
      if (e.pointerType !== 'mouse' && e.pointerType !== 'pen') return;
      target.x = e.clientX;
      target.y = e.clientY;
      if (pos.x < -50) { pos.x = target.x; pos.y = target.y; }
      setVisible(true);
      const t = e.target as Element | null;
      setHover(Boolean(t && t.closest && t.closest(INTERACTIVE)));
    };
    const onLeave = () => setVisible(false);
    const tick = () => {
      pos.x += (target.x - pos.x) * ease;
      pos.y += (target.y - pos.y) * ease;
      el.style.transform = `translate3d(${pos.x}px, ${pos.y}px, 0)`;
      raf = requestAnimationFrame(tick);
    };
    window.addEventListener('pointermove', onMove, { passive: true });
    document.documentElement.addEventListener('mouseleave', onLeave);
    raf = requestAnimationFrame(tick);
    return () => {
      window.removeEventListener('pointermove', onMove);
      document.documentElement.removeEventListener('mouseleave', onLeave);
      cancelAnimationFrame(raf);
      onActiveChange(false);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [enabled]);

  if (!enabled) return null;
  return (
    <div ref={ref} aria-hidden="true" className={`pointer-events-none fixed left-0 top-0 z-[200] transition-opacity duration-200 ${visible ? 'opacity-100' : 'opacity-0'}`}>
      {/* crosshair */}
      <span className={`absolute left-0 top-0 block transition-[opacity,transform] duration-200 ${hover ? 'scale-50 opacity-0' : 'opacity-100'}`}>
        <span className="absolute -left-[7px] top-0 h-px w-[15px] -translate-y-1/2 bg-violet-500 shadow-[0_0_0_1px_rgba(255,255,255,0.5)]" />
        <span className="absolute -top-[7px] left-0 h-[15px] w-px -translate-x-1/2 bg-violet-500 shadow-[0_0_0_1px_rgba(255,255,255,0.5)]" />
      </span>
      {/* ring */}
      <span className={`absolute -left-[18px] -top-[18px] block size-9 rounded-full border-[1.5px] border-violet-500 bg-violet-500/10 transition-[opacity,transform] duration-200 ease-out ${hover ? 'scale-100 opacity-100' : 'scale-[0.4] opacity-0'}`} />
    </div>
  );
};
