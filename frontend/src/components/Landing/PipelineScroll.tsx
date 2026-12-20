import React, { useLayoutEffect, useRef, useState } from 'react';
import gsap from 'gsap';
import { ScrollTrigger } from 'gsap/ScrollTrigger';
import { Check, GitCommit } from 'lucide-react';
import { ColorField, Glass, Status, useBlushes } from './primitives';

gsap.registerPlugin(ScrollTrigger);

const clamp01 = (v: number) => Math.min(1, Math.max(0, v));

// The route the commit takes on large screens, in the SVG's 1200 x 560 space. Cards sit on its three anchors.
const PATH = 'M 170 400 C 360 410, 380 140, 600 140 S 860 400, 1030 360';
const ANCHORS = [
  { x: 170, y: 400, rot: -3 },
  { x: 600, y: 140, rot: 2 },
  { x: 1030, y: 360, rot: -2 },
];
const VB = { w: 1200, h: 560 };
const CRITERIA = ['Rejects requests with no token', 'Rejects invalid tokens', 'Token refresh endpoint'];

/** "From a push to a moved card": scroll carries commit dc2663a along a path through three loosely placed steps. */
export const PipelineScroll: React.FC = () => {
  const sectionRef = useRef<HTMLElement>(null);
  const pinRef = useRef<HTMLDivElement>(null);
  const pathRef = useRef<SVGPathElement>(null);
  const [p, setP] = useState(0);
  const [chip, setChip] = useState({ x: ANCHORS[0].x, y: ANCHORS[0].y });
  const [len, setLen] = useState(0);
  useBlushes(pinRef);

  useLayoutEffect(() => {
    if (pathRef.current) setLen(pathRef.current.getTotalLength());
    const ctx = gsap.context(() => {
      const mm = gsap.matchMedia();
      const drive = (vars: ScrollTrigger.Vars) => {
        const proxy = { v: 0 };
        gsap.to(proxy, {
          v: 1,
          ease: 'none',
          onUpdate: () => setP(Math.round(proxy.v * 300) / 300),
          scrollTrigger: { trigger: sectionRef.current, scrub: 0.7, ...vars },
        });
      };
      mm.add('(prefers-reduced-motion: no-preference) and (min-width: 1024px)', () => drive({ start: 'top top', end: '+=200%', pin: pinRef.current }));
      mm.add('(prefers-reduced-motion: no-preference) and (max-width: 1023px)', () => drive({ start: 'top 70%', end: 'bottom 50%' }));
      mm.add('(prefers-reduced-motion: reduce)', () => setP(1));
    }, sectionRef);
    return () => ctx.revert();
  }, []);

  const travel = clamp01(p / 0.88);
  useLayoutEffect(() => {
    const path = pathRef.current;
    if (!path || !len) return;
    const pt = path.getPointAtLength(len * travel);
    setChip({ x: pt.x, y: pt.y });
  }, [travel, len]);

  const stage = travel < 0.42 ? 0 : travel < 0.96 ? 1 : 2;
  const checks = [0.52, 0.62, 0.72].filter((t) => travel >= t).length;
  const score = clamp01((travel - 0.42) / 0.32) * 0.94;
  const done = travel >= 0.99;

  const steps = [
    {
      title: 'Your push arrives',
      body: 'A Git hook hands WIPit the commit. Developers commit the way they already do.',
      ui: (
        <div className="mt-4 rounded-lg bg-[#110E1F] px-3 py-2.5 font-jet text-[11.5px] leading-relaxed text-white/75">
          <p><span className="text-emerald-400">$</span> git push origin main</p>
          <p><span className="text-amber-300">dc2663a</span> feat(auth): verify tokens</p>
        </div>
      ),
    },
    {
      title: 'The diff is checked',
      body: "What changed is compared with the task's acceptance criteria. Secrets are stripped first.",
      ui: (
        <div className="mt-4">
          <p className="flex items-baseline justify-between font-dm text-[13px] text-slate-500">
            Match with TASK-102 <span className="font-jet text-[22px] font-medium text-[#110E1F]">{score.toFixed(2)}</span>
          </p>
          <ul className="mt-2 space-y-1.5 font-dm text-[13px]">
            {CRITERIA.map((c, i) => (
              <li key={c} className={`flex items-center gap-2 transition-colors duration-300 ${checks > i ? 'text-[#110E1F]' : 'text-slate-400'}`}>
                <span className={`inline-flex size-4 items-center justify-center rounded-[4px] border transition-colors ${checks > i ? 'border-emerald-500 bg-emerald-500 text-white' : 'border-slate-300'}`}>
                  {checks > i && <Check className="size-3" strokeWidth={3} />}
                </span>
                {c}
              </li>
            ))}
          </ul>
        </div>
      ),
    },
    {
      title: 'The card moves, with a receipt',
      body: 'The task changes column and the evidence is saved next to it.',
      ui: (
        <div className={`mt-4 rounded-xl border p-3 transition-colors duration-500 ${done ? 'border-emerald-300 bg-emerald-50/80' : 'border-violet-200 bg-white/80'}`}>
          <div className="flex items-center justify-between">
            <span className="font-jet text-[11px] text-slate-500">TASK-102</span>
            {done ? <Status tone="emerald">Done</Status> : <Status tone="violet">In progress</Status>}
          </div>
          <p className="mt-1 font-dm text-[14px] font-semibold text-[#110E1F]">API Authentication</p>
          <p className="mt-1 font-jet text-[11px] text-slate-500">{done ? 'moved by dc2663a, 3/3 criteria' : `${checks}/3 criteria`}</p>
        </div>
      ),
    },
  ];

  return (
    <section id="how-it-works" ref={sectionRef} data-theme="light" aria-labelledby="pipeline-title" className="relative">
      <div ref={pinRef} className="relative flex min-h-screen flex-col justify-center py-24 lg:py-16">
        <ColorField className="left-[6%] top-[42%] h-80 w-80 opacity-80" color="#A78BFA" depth={60} />
        <ColorField className="right-[8%] top-[16%] h-96 w-96 opacity-70" color="#67E8F9" depth={-50} />
        <ColorField className="right-[30%] bottom-[2%] h-72 w-72 opacity-70" color="#F0ABFC" depth={35} />

        <div className="relative mx-auto w-full max-w-6xl px-5">
          <h2 id="pipeline-title" className="max-w-xl font-brico text-[clamp(36px,5vw,64px)] font-semibold leading-[0.98] tracking-[-0.03em] text-[#110E1F]">
            From a push to a moved card.
          </h2>
          <p className="mt-4 max-w-sm font-dm text-base leading-relaxed text-slate-600">Nobody opens a ticket. Nobody drags a card.</p>

          {/* Large screens: steps scattered along the commit's path */}
          <div className="relative mt-6 hidden aspect-[1200/560] w-full lg:block">
            <svg viewBox={`0 0 ${VB.w} ${VB.h}`} className="absolute inset-0 size-full overflow-visible" aria-hidden="true">
              <path d={PATH} fill="none" stroke="#C4B5FD" strokeWidth="1.5" strokeDasharray="4 8" />
              <path
                ref={pathRef}
                d={PATH}
                fill="none"
                stroke="#7C3AED"
                strokeWidth="2.5"
                strokeLinecap="round"
                strokeDasharray={len || 1}
                strokeDashoffset={(len || 1) * (1 - travel)}
              />
            </svg>
            {steps.map((s, i) => {
              const a = ANCHORS[i];
              const active = i === stage;
              const reached = i <= stage;
              return (
                <Glass
                  as="article"
                  key={s.title}
                  aria-current={active ? 'step' : undefined}
                  className={`absolute w-[300px] p-5 transition-[opacity,transform] duration-500 ease-out ${reached ? 'opacity-100' : 'opacity-50'}`}
                  style={{
                    left: `${(a.x / VB.w) * 100}%`,
                    top: `${(a.y / VB.h) * 100}%`,
                    transform: `translate(-50%, ${i === 1 ? '-15%' : '-62%'}) rotate(${active ? 0 : a.rot}deg) scale(${active ? 1.03 : 1})`,
                  }}
                >
                  <p className="font-jet text-[11px] text-violet-600">step {i + 1} of 3</p>
                  <h3 className="mt-1 font-brico text-[21px] font-semibold leading-tight tracking-[-0.01em] text-[#110E1F]">{s.title}</h3>
                  <p className="mt-1.5 font-dm text-[13.5px] leading-relaxed text-slate-600">{s.body}</p>
                  {s.ui}
                </Glass>
              );
            })}
            <div
              className="pointer-events-none absolute z-10"
              style={{ left: `${(chip.x / VB.w) * 100}%`, top: `${(chip.y / VB.h) * 100}%`, transform: 'translate(-50%, -50%)' }}
            >
              <span className="inline-flex items-center gap-1.5 rounded-lg bg-[#110E1F] px-2.5 py-1.5 font-jet text-[12px] text-amber-300 shadow-[0_10px_30px_-8px_rgba(17,14,31,0.6)]">
                <GitCommit className="size-3.5" />dc2663a
              </span>
            </div>
          </div>

          {/* Small screens: the same steps, stacked along a line */}
          <ol className="relative mt-10 space-y-5 border-l border-violet-200 pl-5 lg:hidden">
            {steps.map((s, i) => (
              <li key={s.title}>
                <Glass className={`p-5 transition-opacity duration-500 ${i <= stage ? 'opacity-100' : 'opacity-60'}`}>
                  <p className="font-jet text-[11px] text-violet-600">step {i + 1} of 3</p>
                  <h3 className="mt-1 font-brico text-xl font-semibold text-[#110E1F]">{s.title}</h3>
                  <p className="mt-1.5 font-dm text-[14px] leading-relaxed text-slate-600">{s.body}</p>
                  {s.ui}
                </Glass>
              </li>
            ))}
          </ol>
        </div>
      </div>
    </section>
  );
};
