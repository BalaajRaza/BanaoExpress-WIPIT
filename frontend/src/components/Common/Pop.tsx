import React, { useEffect, useState } from 'react';

/**
 * Keeps something mounted long enough to animate out.
 * `state` is 'closed' on the first frame after mount (so CSS can transition from it) and again while leaving.
 */
export function usePresence(open: boolean, exitMs = 220): { mounted: boolean; state: 'open' | 'closed' } {
  const [mounted, setMounted] = useState(open);
  const [state, setState] = useState<'open' | 'closed'>(open ? 'open' : 'closed');

  useEffect(() => {
    if (open) {
      setMounted(true);
      let alive = true;
      // Two frames: the first paints the closed state, the second starts the transition to open.
      requestAnimationFrame(() => requestAnimationFrame(() => { if (alive) setState('open'); }));
      return () => { alive = false; };
    }
    setState('closed');
    const timer = window.setTimeout(() => setMounted(false), exitMs);
    return () => window.clearTimeout(timer);
  }, [open, exitMs]);

  return { mounted, state };
}

type Origin = 'top-right' | 'top-left' | 'top' | 'bottom-left';

/**
 * A menu or popover that grows out of the control that opened it and folds back into it on close.
 * Position it with className (e.g. "absolute right-0 top-full mt-2"); `origin` should point at the trigger.
 */
export const Pop: React.FC<{
  open: boolean;
  origin?: Origin;
  className?: string;
  children: React.ReactNode;
  role?: string;
  id?: string;
  'aria-label'?: string;
  onMouseLeave?: () => void;
}> = ({ open, origin = 'top-right', className = '', children, onMouseLeave, ...rest }) => {
  const { mounted, state } = usePresence(open);
  if (!mounted) return null;
  const from = origin === 'top-right' ? '' : `from-${origin}`;
  return (
    <div {...rest} data-state={state} onMouseLeave={onMouseLeave} className={`pop ${from} ${className}`}>
      {children}
    </div>
  );
};
