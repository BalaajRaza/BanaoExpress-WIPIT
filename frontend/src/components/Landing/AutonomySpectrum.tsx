import React, { useLayoutEffect, useRef, useState } from 'react';
import gsap from 'gsap';
import { ScrollTrigger } from 'gsap/ScrollTrigger';
import { ArrowRight, Check, GitBranch, RotateCcw } from 'lucide-react';
import { ColorField, Glass, Status, prefersReducedMotion, useBlushes } from './primitives';

gsap.registerPlugin(ScrollTrigger);

const MODES = [
  {
    label: 'Shadow',
    summary: 'WIPit suggests. You decide.',
    detail: 'Every match arrives as a suggestion with its evidence. Nothing is marked done until someone approves it. Every team starts here.',
  },
  {
    label: 'Semi-Autonomous',
    summary: 'Clear matches move. The rest wait for you.',
    detail: 'Matches scoring 0.85 or higher move on their own, with a receipt. Anything lower lands in your review queue.',
  },
  {
    label: 'Fully Autonomous',
    summary: 'Every repo, in sync, hands-free.',
    detail: 'Commits across all your repositories move cards and refresh release notes. Any move can still be undone in one click.',
  },
];

const ShadowMock: React.FC = () => {
  const [state, setState] = useState<'pending' | 'approved'>('pending');
  return (
    <div>
      <p className="font-jet text-[12px] text-slate-500"><span className="text-amber-600">8f3a1c2</span> fix(auth): send reset link</p>
      <p className="mt-3 font-dm text-[17px] leading-snug text-[#110E1F]">
        Move <span className="font-jet text-[15px] text-violet-700">TASK-118</span> Password reset email to Done?
      </p>
      <p className="mt-1 font-dm text-[13.5px] text-slate-500">Match 0.91. Both criteria appear in the diff.</p>
      <div className="mt-5 flex items-center gap-2">
        {state === 'pending' ? (
          <button type="button" onClick={() => setState('approved')} className="inline-flex h-9 items-center gap-1.5 rounded-lg bg-violet-600 px-4 font-dm text-[14px] font-semibold text-white hover:bg-violet-500">
            <Check className="size-4" />Approve
          </button>
        ) : (
          <>
            <Status tone="emerald">Approved. TASK-118 moved to Done.</Status>
            <button type="button" onClick={() => setState('pending')} className="ml-auto inline-flex h-9 items-center gap-1.5 rounded-lg border border-slate-200 bg-white/70 px-3 font-dm text-[13px] text-slate-600 hover:bg-white">
              <RotateCcw className="size-3.5" />Undo
            </button>
          </>
        )}
      </div>
    </div>
  );
};

const SemiMock: React.FC = () => (
  <ul className="space-y-3 font-dm text-[14px]">
    {[
      { sha: 'dc2663a', task: 'API Authentication', score: 0.94, ok: true },
      { sha: '41be09d', task: 'Session timeout banner', score: 0.89, ok: true },
      { sha: '7c51f2e', task: 'Audit log export', score: 0.72, ok: false },
    ].map((r) => (
      <li key={r.sha} className="flex items-center gap-3">
        <span className="font-jet text-[12px] text-amber-600">{r.sha}</span>
        <ArrowRight className="size-3.5 text-slate-300" />
        <span className="text-[#110E1F]">{r.task}</span>
        <span className="ml-auto font-jet text-[12px] text-slate-500">{r.score.toFixed(2)}</span>
        {r.ok ? <Status tone="emerald">Moved</Status> : <Status tone="amber">Review</Status>}
      </li>
    ))}
  </ul>
);

const FullMock: React.FC = () => (
  <ul className="space-y-3 font-dm text-[14px]">
    {[
      { repo: 'wipit-api', sha: 'dc2663a', to: 'TASK-102 to Done' },
      { repo: 'wipit-web', sha: '3e9c7aa', to: 'TASK-121 to Done' },
      { repo: 'wipit-mobile', sha: 'b81f0c4', to: 'TASK-144 to In review' },
    ].map((r) => (
      <li key={r.repo} className="flex items-center gap-3">
        <GitBranch className="size-4 text-slate-400" />
        <span className="w-28 text-[#110E1F]">{r.repo}</span>
        <span className="font-jet text-[12px] text-amber-600">{r.sha}</span>
        <span className="ml-auto text-slate-600">{r.to}</span>
      </li>
    ))}
    <li className="border-t border-slate-200/80 pt-3 text-slate-500">Release notes for v2.4 updated. Each move has an undo.</li>
  </ul>
);

export const AutonomySpectrum: React.FC = () => {
  const sectionRef = useRef<HTMLElement>(null);
  const panelRef = useRef<HTMLDivElement>(null);
  const [mode, setMode] = useState(0);
  const touched = useRef(false);
  useBlushes(sectionRef);

  // Scrolling through the section walks the slider across the spectrum, until the visitor moves it themselves.
  useLayoutEffect(() => {
    const ctx = gsap.context(() => {
      ScrollTrigger.create({
        trigger: sectionRef.current,
        start: 'top 65%',
        end: 'bottom 45%',
        onUpdate: (self) => {
          if (!touched.current) setMode(Math.min(2, Math.floor(self.progress * 3)));
        },
      });
    }, sectionRef);
    return () => ctx.revert();
  }, []);

  useLayoutEffect(() => {
    if (!panelRef.current || prefersReducedMotion()) return;
    gsap.fromTo(panelRef.current, { opacity: 0, y: 14, rotate: 0 }, { opacity: 1, y: 0, rotate: 1.5, duration: 0.5, ease: 'power3.out' });
  }, [mode]);

  const choose = (m: number) => {
    touched.current = true;
    setMode(m);
  };
  const current = MODES[mode];

  return (
    <section id="autonomy" ref={sectionRef} data-theme="light" aria-labelledby="autonomy-title" className="relative py-28 sm:py-40">
      <ColorField className="-right-20 top-1/3 h-[28rem] w-[28rem] opacity-80" color="#A78BFA" depth={70} />
      <ColorField className="left-1/4 bottom-0 h-80 w-80 opacity-70" color="#67E8F9" depth={-45} />
      <ColorField className="left-[-4rem] top-[12%] h-72 w-72 opacity-60" color="#F0ABFC" depth={35} />

      <div className="relative mx-auto max-w-6xl px-5">
        <div className="grid gap-6 lg:grid-cols-[1.3fr_1fr] lg:items-end">
          <h2 id="autonomy-title" className="font-brico text-[clamp(36px,5vw,64px)] font-semibold leading-[0.98] tracking-[-0.03em] text-[#110E1F]">
            Calibrated to your team's comfort.
          </h2>
          <p className="max-w-sm font-dm text-base leading-relaxed text-slate-600 lg:justify-self-end lg:pb-2">
            Start where nothing is finished without a click. Slide toward autonomy once the receipts have earned your trust.
          </p>
        </div>

        {/* The spectrum: a real range input, styled as a long rail */}
        <div className="mt-16">
          <input
            type="range"
            min={0}
            max={2}
            step={1}
            value={mode}
            onChange={(e) => choose(Number(e.target.value))}
            aria-label="Autonomy level"
            aria-valuetext={current.label}
            className="h-10 w-full cursor-pointer appearance-none bg-transparent
              [&::-webkit-slider-runnable-track]:h-[3px] [&::-webkit-slider-runnable-track]:rounded-sm [&::-webkit-slider-runnable-track]:bg-[linear-gradient(90deg,#DDD6FE,#7C3AED)]
              [&::-webkit-slider-thumb]:-mt-[14px] [&::-webkit-slider-thumb]:size-8 [&::-webkit-slider-thumb]:appearance-none [&::-webkit-slider-thumb]:rounded-lg [&::-webkit-slider-thumb]:border [&::-webkit-slider-thumb]:border-white [&::-webkit-slider-thumb]:bg-violet-600 [&::-webkit-slider-thumb]:shadow-[0_8px_24px_-6px_rgba(124,58,237,0.8)] [&::-webkit-slider-thumb]:transition-transform
              [&::-moz-range-track]:h-[3px] [&::-moz-range-track]:bg-[linear-gradient(90deg,#DDD6FE,#7C3AED)]
              [&::-moz-range-thumb]:size-8 [&::-moz-range-thumb]:rounded-lg [&::-moz-range-thumb]:border [&::-moz-range-thumb]:border-white [&::-moz-range-thumb]:bg-violet-600"
          />
          <div className="mt-2 grid grid-cols-3 font-dm text-[14px]">
            {MODES.map((m, i) => (
              <button
                key={m.label}
                type="button"
                onClick={() => choose(i)}
                aria-pressed={mode === i}
                className={`${i === 1 ? 'text-center' : i === 2 ? 'text-right' : 'text-left'} ${mode === i ? 'font-semibold text-[#110E1F]' : 'text-slate-400 hover:text-slate-700'}`}
              >
                {m.label}
              </button>
            ))}
          </div>
        </div>

        <div className="mt-16 grid gap-10 lg:grid-cols-[1fr_1.1fr] lg:gap-20">
          <div aria-live="polite" className="lg:pt-10">
            <p className="font-brico text-[clamp(26px,3vw,40px)] font-semibold leading-[1.05] tracking-[-0.02em] text-[#110E1F]">{current.summary}</p>
            <p className="mt-4 max-w-md font-dm text-[15px] leading-relaxed text-slate-600">{current.detail}</p>
          </div>
          <div className="relative">
            <div aria-hidden="true" className="absolute inset-0 -rotate-3 rounded-2xl border border-white/70 bg-white/30 backdrop-blur-md" />
            <div ref={panelRef} className="relative rotate-[1.5deg]">
              <Glass className="p-6 sm:p-7">
                {mode === 0 && <ShadowMock />}
                {mode === 1 && <SemiMock />}
                {mode === 2 && <FullMock />}
              </Glass>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
};
