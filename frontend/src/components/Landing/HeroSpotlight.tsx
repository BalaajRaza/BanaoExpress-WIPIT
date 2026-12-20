import React, { useEffect, useLayoutEffect, useRef } from 'react';
import gsap from 'gsap';
import { ArrowRight } from 'lucide-react';
import { prefersReducedMotion } from './primitives';

/**
 * Full-bleed photo hero. Two aligned photos of the same desk: at night with code on the laptop (base), and with
 * the WIPit board on the screen and the room lit (revealed). The revealed photo is masked to a light that follows
 * the cursor across the whole hero; without a mouse, or when the cursor rests, the light drifts over the laptop.
 * Images: public/landing/, built by scripts/hero-shots/.
 */

const img = (name: string) => ({
  src: `/landing/${name}.jpg`,
  srcSet: `/landing/${name}-1200.jpg 1200w, /landing/${name}.jpg 2400w`,
  sizes: '100vw',
});

export interface HeroSpotlightProps {
  signedIn: boolean;
  onPrimary: () => void;
}

export const HeroSpotlight: React.FC<HeroSpotlightProps> = ({ signedIn, onPrimary }) => {
  const sectionRef = useRef<HTMLElement>(null);
  // Light position lives in CSS variables, written directly so mouse moves never re-render React.
  useEffect(() => {
    const el = sectionRef.current;
    if (!el) return;
    const reduce = prefersReducedMotion();
    let auto = !reduce;
    let lastMove = 0;
    let raf = 0;
    const place = (x: number, y: number) => {
      el.style.setProperty('--mx', `${x}px`);
      el.style.setProperty('--my', `${y}px`);
    };
    place(el.clientWidth * 0.66, el.clientHeight * 0.42);

    const onMove = (e: PointerEvent) => {
      const r = el.getBoundingClientRect();
      place(e.clientX - r.left, e.clientY - r.top);
      auto = false;
      lastMove = performance.now();
    };
    const tick = (t: number) => {
      if (!auto && t - lastMove > 3500) auto = true;
      if (auto) {
        // Drift over the laptop screen, which sits right of center in the photo.
        const w = el.clientWidth;
        const h = el.clientHeight;
        const cx = w < 768 ? 0.6 : 0.64;
        place(w * (cx + 0.14 * Math.sin(t * 0.00045)), h * (0.42 + 0.12 * Math.sin(t * 0.00073 + 1)));
      }
      raf = requestAnimationFrame(tick);
    };
    el.addEventListener('pointermove', onMove);
    el.addEventListener('pointerdown', onMove);
    if (!reduce) raf = requestAnimationFrame(tick);
    return () => {
      el.removeEventListener('pointermove', onMove);
      el.removeEventListener('pointerdown', onMove);
      cancelAnimationFrame(raf);
    };
  }, []);

  // The page's one orchestrated entrance: the headline lines rise out of their masks.
  useLayoutEffect(() => {
    if (prefersReducedMotion()) return;
    const ctx = gsap.context(() => {
      gsap.timeline({ defaults: { ease: 'expo.out' } })
        .from('[data-hero="photo"]', { scale: 1.06, duration: 2.2 }, 0)
        .from('[data-hero="line"]', { yPercent: 110, duration: 1.2, stagger: 0.1 }, 0.15)
        .from('[data-hero="fade"]', { opacity: 0, y: 12, duration: 0.9, stagger: 0.08 }, 0.5);
    }, sectionRef);
    return () => ctx.revert();
  }, []);

  const mask = 'radial-gradient(circle var(--r) at var(--mx) var(--my), #000 0%, #000 38%, transparent 80%)';

  return (
    <section
      ref={sectionRef}
      data-theme="dark"
      aria-labelledby="hero-title"
      className="relative isolate h-[100svh] min-h-[640px] overflow-hidden bg-[#06080F] text-white [--r:170px] md:[--r:280px]"
    >
      <div data-hero="photo" className="absolute inset-0">
        <img {...img('hero-code')} alt="A laptop on a desk at night with source code on the screen" className="absolute inset-0 size-full object-cover object-[66%_50%]" />
        <img
          {...img('hero-board')}
          alt=""
          aria-hidden="true"
          className="absolute inset-0 size-full object-cover object-[66%_50%]"
          style={{ WebkitMaskImage: mask, maskImage: mask }}
        />
      </div>
      <div aria-hidden="true" className="pointer-events-none absolute inset-0 bg-[linear-gradient(to_top,rgba(6,8,15,0.92)_0%,rgba(6,8,15,0.45)_30%,rgba(6,8,15,0)_58%)]" />
      <div aria-hidden="true" className="pointer-events-none absolute inset-0 bg-[linear-gradient(to_right,rgba(6,8,15,0.45),rgba(6,8,15,0)_50%)]" />

      <div className="absolute inset-x-0 bottom-0 px-5 pb-6 sm:px-10 sm:pb-8">
        <p data-hero="fade" className="max-w-md font-dm text-[15px] leading-relaxed text-white/70 sm:text-base">
          WIPit turns your PRD into a plan, matches every commit to its task, and keeps the board, timeline and docs up to date. No status updates, no ticket shuffling, no “where are we?” meetings.
        </p>
        <div className="relative mt-5 flex flex-col gap-8">
          <h1 id="hero-title" className="font-brico text-[clamp(38px,5.4vw,92px)] font-semibold leading-[0.95] tracking-[-0.035em]">
            <span className="-mb-[0.1em] block overflow-hidden pb-[0.16em]"><span data-hero="line" className="block [text-wrap:balance]">You write the code.</span></span>
            <span className="-mb-[0.1em] block overflow-hidden pb-[0.16em]"><span data-hero="line" className="block [text-wrap:balance]">WIPit does the rest.</span></span>
          </h1>
          <div data-hero="fade" className="flex shrink-0 items-center gap-2 self-start rounded-xl max-sm:pl-1.5 xl:absolute xl:bottom-2 xl:right-0 border border-white/15 bg-white/[0.07] p-1.5 pl-4 shadow-[0_1px_0_rgba(255,255,255,0.1)_inset] backdrop-blur-xl">
            <span className="hidden font-dm text-[14px] text-white/75 sm:inline">{signedIn ? 'Your board is waiting' : 'Free for your first project'}</span>
            <button type="button" onClick={onPrimary} className="group inline-flex h-11 items-center gap-2 rounded-lg bg-violet-600 px-5 font-dm text-[15px] font-semibold text-white shadow-[0_1px_0_rgba(255,255,255,0.25)_inset,0_10px_30px_-10px_rgba(124,58,237,0.9)] hover:bg-violet-500">
              {signedIn ? 'Open Workspace' : 'Explore Workspace'}
              <ArrowRight className="size-4 transition-transform group-hover:translate-x-0.5" />
            </button>
          </div>
        </div>
        <div data-hero="fade" className="mt-8 flex flex-wrap items-center justify-between gap-x-8 gap-y-2 border-t border-white/20 pt-5 font-dm text-[13px] text-white/80">
          <p>Focus on code.</p>
          <p>Management is handled.</p>
        </div>
      </div>
    </section>
  );
};
