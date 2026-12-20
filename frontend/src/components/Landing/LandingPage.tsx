import React, { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react';
import '@fontsource-variable/bricolage-grotesque';
import '@fontsource-variable/dm-sans';
import '@fontsource-variable/jetbrains-mono';
import { ArrowRight, LogIn, Menu, X } from 'lucide-react';
import { SignedInPerson } from '../../services/session';
import { PlanId } from '../../services/plan';
import { HeroSpotlight } from './HeroSpotlight';
import { PipelineScroll } from './PipelineScroll';
import { AutonomySpectrum } from './AutonomySpectrum';
import { FeatureGrid } from './FeatureGrid';
import { PricingSection } from './PricingSection';
import { LandingCursor } from './LandingCursor';
import { ColorField, PAPER, prefersReducedMotion, useBlushes } from './primitives';
import { SiteFooter, sitePath } from '../Site/SitePage';
import { SiteAccountMenu } from '../Site/SiteAccountMenu';

export interface LandingPageProps {
  /** The signed-in person, or null for a visitor. */
  user: SignedInPerson | null;
  onSignIn: () => void;
  onSignUp: (plan?: PlanId) => void;
  onOpenWorkspace: () => void;
  onOpenMyTasks: () => void;
  onSignOut: () => void;
}

const NAV = [
  { id: 'top', label: 'Overview' },
  { id: 'how-it-works', label: 'How it works' },
  { id: 'autonomy', label: 'Autonomy' },
  { id: 'features', label: 'Features' },
  { id: 'pricing', label: 'Pricing' },
];

// Sections are reached by scrolling, not by URL hash: the hash holds the app's view (landing, sign-in, workspace).
const scrollToSection = (id: string) => {
  const behavior = prefersReducedMotion() ? 'auto' : 'smooth';
  if (id === 'top') window.scrollTo({ top: 0, behavior });
  else document.getElementById(id)?.scrollIntoView({ behavior, block: 'start' });
};

const STATS = [
  { value: '3 hrs', label: 'saved per developer, every week', place: 'lg:col-start-1 lg:mt-0' },
  { value: '<1.4s', label: 'from push to a reconciled commit, on average', place: 'lg:col-start-2 lg:mt-28' },
  { value: '90.0%', label: 'cost efficiency through token caching', place: 'lg:col-start-3 lg:mt-8' },
  { value: '100%', label: 'on-premise, private Git observation', place: 'lg:col-start-4 lg:mt-40' },
];

const GLASS_DARK = 'border border-white/[0.12] bg-[#0B0F19]/55 shadow-[0_1px_0_rgba(255,255,255,0.08)_inset,0_12px_40px_-12px_rgba(0,0,0,0.5)] backdrop-blur-xl';

export const LandingPage: React.FC<LandingPageProps> = ({ user, onSignIn, onSignUp, onOpenWorkspace, onOpenMyTasks, onSignOut }) => {
  const [active, setActive] = useState('top');
  const [overLight, setOverLight] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);
  const [cursorOn, setCursorOn] = useState(false);
  const barRef = useRef<HTMLDivElement>(null);
  const [indicator, setIndicator] = useState<{ left: number; width: number } | null>(null);
  const signedIn = Boolean(user);
  const statsRef = useRef<HTMLElement>(null);
  const ctaRef = useRef<HTMLElement>(null);
  useBlushes(statsRef);
  useBlushes(ctaRef);
  // The landing page keeps the marketing palette and fonts (index.css html.site-classic); the app wears its own.
  useLayoutEffect(() => {
    document.documentElement.classList.add('site-classic');
    return () => document.documentElement.classList.remove('site-classic');
  }, []);
  // Sticky phone CTA: shown between the hero and the closing call to action.
  const [stickyCta, setStickyCta] = useState(false);
  useEffect(() => {
    const hero = document.getElementById('hero-title')?.closest('section');
    const end = ctaRef.current;
    if (!hero || !end || typeof IntersectionObserver === 'undefined') return;
    let heroVisible = true;
    let endVisible = false;
    const io = new IntersectionObserver((entries) => {
      for (const e of entries) {
        if (e.target === hero) heroVisible = e.isIntersecting;
        if (e.target === end) endVisible = e.isIntersecting || e.boundingClientRect.top < 0;
      }
      setStickyCta(!heroVisible && !endVisible);
    }, { threshold: 0 });
    io.observe(hero);
    io.observe(end);
    return () => io.disconnect();
  }, []);

  // Page chrome: dark body (no white flash on overscroll), plus scroll spy for the nav.
  useEffect(() => {
    const html = document.documentElement;
    const prev = { bg: document.body.style.backgroundColor, htmlBg: html.style.backgroundColor, scheme: html.style.colorScheme };
    document.body.style.backgroundColor = '#06080F';
    html.style.backgroundColor = '#06080F';
    html.style.colorScheme = 'dark';

    let raf = 0;
    const update = () => {
      raf = 0;
      const probe = window.innerHeight * 0.35;
      let current = 'top';
      for (const n of NAV.slice(1)) {
        const el = document.getElementById(n.id);
        if (el && el.getBoundingClientRect().top <= probe) current = n.id;
      }
      setActive(current);
      // What sits under the nav decides the logo's color.
      const themed = [...document.querySelectorAll<HTMLElement>('[data-theme]')].find((el) => {
        const r = el.getBoundingClientRect();
        return r.top <= 36 && r.bottom > 36;
      });
      setOverLight(themed?.dataset.theme === 'light');
    };
    const onScroll = () => { if (!raf) raf = requestAnimationFrame(update); };
    update();
    window.addEventListener('scroll', onScroll, { passive: true });
    window.addEventListener('resize', onScroll);
    return () => {
      document.body.style.backgroundColor = prev.bg;
      html.style.backgroundColor = prev.htmlBg;
      html.style.colorScheme = prev.scheme;
      window.removeEventListener('scroll', onScroll);
      window.removeEventListener('resize', onScroll);
      cancelAnimationFrame(raf);
    };
  }, []);

  // The highlight slides to the active nav item.
  useLayoutEffect(() => {
    const bar = barRef.current;
    const btn = bar?.querySelector<HTMLElement>(`[data-nav="${active}"]`);
    if (!bar || !btn) return;
    setIndicator({ left: btn.offsetLeft, width: btn.offsetWidth });
  }, [active]);

  const primary = signedIn ? onOpenWorkspace : () => onSignUp();
  const choosePlan = (plan: PlanId) => (signedIn ? onOpenWorkspace() : onSignUp(plan));
  const go = useCallback((id: string) => {
    setMenuOpen(false);
    scrollToSection(id);
  }, []);
  const ink = overLight && !menuOpen ? 'text-[#110E1F]' : 'text-white';

  return (
    <div id="top" className={`min-h-screen bg-[#06080F] font-dm antialiased selection:bg-violet-600 selection:text-white ${cursorOn ? 'lp-cursor-none' : ''}`}>
      <LandingCursor onActiveChange={setCursorOn} />
      <a href="#main" onClick={(e) => { e.preventDefault(); document.getElementById('main')?.focus(); }} className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-4 focus:z-[60] focus:rounded-lg focus:bg-violet-600 focus:px-3 focus:py-2 focus:text-white">
        Skip to content
      </a>

      <header className="fixed inset-x-0 top-0 z-50 px-4 pt-4 sm:px-8">
        <nav className="flex items-center justify-between gap-4" aria-label="Main">
          <button type="button" onClick={() => go('top')} aria-label="WIPit, back to top" className={`flex items-center gap-2 transition-colors duration-300 ${ink}`}>
            <img src="/WIPIT_logo.png" alt="" className="h-7 w-auto" onError={(e) => ((e.target as HTMLElement).style.display = 'none')} />
            <span className="font-brico text-[20px] font-bold tracking-[-0.02em]">WIPit<span className="text-violet-500">.</span></span>
          </button>

          <div ref={barRef} className={`relative hidden items-center whitespace-nowrap rounded-full p-1.5 lg:flex ${GLASS_DARK}`}>
            {indicator && (
              <span
                aria-hidden="true"
                className="absolute top-1.5 h-[calc(100%-12px)] rounded-full bg-violet-600 shadow-[0_1px_0_rgba(255,255,255,0.25)_inset,0_6px_20px_-6px_rgba(124,58,237,0.9)] transition-[left,width] duration-500 ease-[cubic-bezier(0.22,1,0.36,1)]"
                style={{ left: indicator.left, width: indicator.width }}
              />
            )}
            {NAV.map((n) => (
              <button
                key={n.id}
                type="button"
                data-nav={n.id}
                onClick={() => go(n.id)}
                aria-current={active === n.id ? 'true' : undefined}
                className={`relative z-10 rounded-full px-4 py-2 text-[14px] font-medium transition-colors duration-300 ${active === n.id ? 'text-white' : 'text-white/60 hover:text-white'}`}
              >
                {n.label}
              </button>
            ))}
            <a href={sitePath('/contact')} className="relative z-10 rounded-full px-4 py-2 text-[14px] font-medium text-white/60 transition-colors duration-300 hover:text-white">
              Contact
            </a>
          </div>

          <div className="flex items-center gap-2">
            {signedIn && user ? (
              <SiteAccountMenu
                person={user}
                onOpenWorkspace={onOpenWorkspace}
                onOpenMyTasks={onOpenMyTasks}
                onSignOut={onSignOut}
                triggerClassName={`text-white hover:text-white ${GLASS_DARK}`}
              />
            ) : (
              <>
                <button type="button" onClick={onSignIn} title="Sign In" aria-label="Sign In" className={`hidden size-11 items-center justify-center rounded-full text-white/80 hover:text-white sm:inline-flex ${GLASS_DARK}`}>
                  <LogIn className="size-[18px]" />
                </button>
                <button type="button" onClick={() => onSignUp()} className="inline-flex h-11 items-center gap-2 rounded-full bg-violet-600 px-4 text-[14px] font-semibold text-white shadow-[0_1px_0_rgba(255,255,255,0.25)_inset,0_10px_30px_-10px_rgba(124,58,237,0.9)] hover:bg-violet-500">
                  Start Free Trial<ArrowRight className="size-4" />
                </button>
              </>
            )}
            <button type="button" onClick={() => setMenuOpen((v) => !v)} aria-expanded={menuOpen} aria-controls="mobile-nav" aria-label="Menu" className={`inline-flex size-11 items-center justify-center rounded-full text-white lg:hidden ${GLASS_DARK}`}>
              {menuOpen ? <X className="size-5" /> : <Menu className="size-5" />}
            </button>
          </div>
        </nav>
        {menuOpen && (
          <div id="mobile-nav" className={`mt-3 rounded-3xl p-2 lg:hidden ${GLASS_DARK}`}>
            {NAV.map((n) => (
              <button key={n.id} type="button" onClick={() => go(n.id)} className={`block w-full rounded-full px-4 py-3 text-left text-[15px] ${active === n.id ? 'bg-violet-600 text-white' : 'text-white/80'}`}>{n.label}</button>
            ))}
            <a href={sitePath('/contact')} className="block w-full rounded-full px-4 py-3 text-left text-[15px] text-white/80">Contact</a>
            {!signedIn && (
              <button type="button" onClick={() => { setMenuOpen(false); onSignIn(); }} className="mt-1 block w-full rounded-full border border-white/10 px-4 py-3 text-left text-[15px] text-white">Sign In</button>
            )}
          </div>
        )}
      </header>

      <main id="main" tabIndex={-1} className="outline-none">
        <HeroSpotlight signedIn={signedIn} onPrimary={primary} />
        {/* One continuous paper background for the light sections, so their color blobs flow across section edges. */}
        <div data-theme="light" className="relative overflow-hidden" style={{ background: PAPER }}>
        <PipelineScroll />
        <AutonomySpectrum />
        <FeatureGrid />

        <section ref={statsRef} data-theme="light" aria-label="Results" className="relative pb-32 pt-10 sm:pb-44">
          <ColorField className="right-[12%] top-[5%] h-80 w-80 opacity-75" color="#A78BFA" depth={60} />
          <ColorField className="left-[10%] bottom-[10%] h-72 w-72 opacity-60" color="#67E8F9" depth={-40} />
          <dl className="relative mx-auto grid max-w-6xl grid-cols-1 gap-12 px-5 sm:grid-cols-2 lg:grid-cols-4 lg:gap-8">
            {STATS.map((s) => (
              <div key={s.value} className={s.place}>
                <dt className="sr-only">{s.label}</dt>
                <dd>
                  <p className="font-jet text-[clamp(44px,5.4vw,76px)] font-medium leading-none tracking-[-0.05em] text-[#110E1F]">{s.value}</p>
                  <p className="mt-3 max-w-[22ch] border-t border-[#110E1F]/15 pt-3 text-[14px] leading-snug text-slate-600">{s.label}</p>
                </dd>
              </div>
            ))}
          </dl>
        </section>
        </div>

        <PricingSection onChoose={choosePlan} />

        <section ref={ctaRef} data-theme="dark" aria-labelledby="cta-title" className="relative overflow-hidden border-t border-white/[0.06] bg-[#06080F] pb-24 pt-28 text-white sm:pt-40">
          <ColorField className="left-1/2 top-1/2 h-[380px] w-[660px] -translate-x-1/2 -translate-y-1/2 opacity-45" color="#7C3AED" depth={70} />
          <div className="relative mx-auto max-w-6xl px-5">
            <h2 id="cta-title" className="max-w-4xl font-brico text-[clamp(44px,7vw,104px)] font-semibold leading-[0.94] tracking-[-0.035em]">
              Start next sprint with zero status meetings.
            </h2>
            <div className="mt-10 flex flex-col gap-4 sm:flex-row sm:items-center">
              <button type="button" onClick={primary} className="inline-flex h-12 items-center gap-2 self-start rounded-xl bg-violet-600 px-6 text-[15px] font-semibold shadow-[0_1px_0_rgba(255,255,255,0.25)_inset,0_10px_30px_-10px_rgba(124,58,237,0.9)] hover:bg-violet-500">
                {signedIn ? 'Open Workspace' : 'Start Free'}<ArrowRight className="size-4" />
              </button>
              <p className="max-w-sm text-[14px] text-white/55">Connect a repository, upload a spec, keep committing. No credit card for the Free plan.</p>
            </div>
          </div>
        </section>
      </main>

      <SiteFooter extraLinks={<>
        {NAV.slice(1).map((n) => (
          <button key={n.id} type="button" onClick={() => go(n.id)} className="text-white/55 hover:text-white">{n.label}</button>
        ))}
        <button type="button" onClick={signedIn ? onOpenWorkspace : onSignIn} className="text-white/55 hover:text-white">{signedIn ? 'Workspace' : 'Sign In'}</button>
      </>} />

      {/* Phones: once the hero's button has scrolled away, keep one way to start within thumb reach. Hidden again
          at the closing call to action and the footer, which have their own. */}
      <div aria-hidden={!stickyCta} className={`fixed inset-x-3 bottom-3 z-40 transition-all duration-300 md:hidden ${stickyCta ? 'translate-y-0 opacity-100' : 'pointer-events-none translate-y-24 opacity-0'}`}>
        <button type="button" onClick={primary} tabIndex={stickyCta ? 0 : -1}
          className="flex h-12 w-full items-center justify-center gap-2 rounded-2xl bg-violet-600 text-[15px] font-semibold text-white shadow-[0_1px_0_rgba(255,255,255,0.25)_inset,0_16px_40px_-12px_rgba(124,58,237,0.9)]">
          {signedIn ? 'Open Workspace' : 'Start Free'}<ArrowRight className="size-4" />
        </button>
      </div>
    </div>
  );
};

export default LandingPage;
