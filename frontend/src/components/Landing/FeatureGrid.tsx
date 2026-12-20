import React, { useEffect, useRef, useState } from 'react';
import { Check, FileText, RotateCcw, X } from 'lucide-react';
import { ColorField, Glass, Status, prefersReducedMotion, useBlushes } from './primitives';

/**
 * Four parts of the workspace, laid out as a loose collage: cards sit off-grid and slightly turned, and
 * straighten when you reach for them. On small screens they stack.
 */

const TITLE = 'font-brico text-[24px] font-semibold leading-[1.08] tracking-[-0.015em] text-[#110E1F]';
const BODY = 'mt-2 font-dm text-[14px] leading-relaxed text-slate-600';
const BTN = 'inline-flex h-8 items-center gap-1.5 rounded-lg border border-slate-200 bg-white/70 px-3 font-dm text-[13px] text-slate-700 hover:bg-white';

const PHASES = [
  { name: 'Phase 1', tasks: 11 },
  { name: 'Phase 2', tasks: 7 },
  { name: 'Phase 3', tasks: 6 },
  { name: 'Phase 4', tasks: 7 },
];

const SpecCard: React.FC = () => {
  const [shown, setShown] = useState(0);
  const timers = useRef<number[]>([]);
  useEffect(() => () => timers.current.forEach(clearTimeout), []);
  const run = () => {
    timers.current.forEach(clearTimeout);
    setShown(0);
    PHASES.forEach((_, i) => timers.current.push(window.setTimeout(() => setShown(i + 1), 320 * (i + 1))));
  };
  return (
    <>
      <h3 className={TITLE}>Drop in a PRD. Get tasks with criteria.</h3>
      <p className={BODY}>Criteria are quoted word for word from your document.</p>
      <div className="mt-5 flex items-center gap-3">
        <FileText className="size-4 text-slate-400" />
        <span className="font-jet text-[12px] text-slate-600">checkout-v2-prd.md</span>
        <button type="button" onClick={run} className={`${BTN} ml-auto`}>{shown === PHASES.length ? 'Run again' : 'Read it'}</button>
      </div>
      <ul className="mt-3 space-y-1" aria-live="polite">
        {PHASES.map((ph, i) => (
          <li key={ph.name} className={`flex justify-between border-t border-slate-200/70 py-2 font-dm text-[14px] transition-opacity duration-300 ${i < shown ? 'opacity-100' : 'opacity-30'}`}>
            <span className="text-[#110E1F]">{ph.name}</span>
            <span className="font-jet text-[12.5px] text-slate-500">{i < shown ? `${ph.tasks} tasks` : '...'}</span>
          </li>
        ))}
      </ul>
    </>
  );
};

const EVIDENCE = [
  { criterion: 'Returns 429 over the limit', lines: [2, 3] },
  { criterion: 'Counted per client IP', lines: [1] },
  { criterion: 'Limit set per route', lines: [] as number[] },
];
const CODE = ['async (req, res, next) => {', '  const hits = await redis.incr(req.ip);', '  if (hits > opts.max)', '    return res.status(429).end();'];

const CodeCard: React.FC = () => {
  const [active, setActive] = useState(0);
  const lines = EVIDENCE[active].lines;
  return (
    <>
      <h3 className={TITLE}>Line-level evidence.</h3>
      <p className={BODY}>Pick a criterion to see the lines that satisfy it.</p>
      <div className="mt-4 flex flex-wrap gap-x-4 gap-y-2">
        {EVIDENCE.map((e, i) => (
          <button
            key={e.criterion}
            type="button"
            aria-pressed={active === i}
            onClick={() => setActive(i)}
            onMouseEnter={() => setActive(i)}
            className={`font-dm text-[13px] underline-offset-4 ${active === i ? 'text-[#110E1F] underline decoration-violet-500 decoration-2' : 'text-slate-500 hover:text-slate-800'}`}
          >
            {e.criterion}
          </button>
        ))}
      </div>
      <pre className="mt-4 overflow-x-auto rounded-xl bg-[#110E1F] py-3 font-jet text-[12px] leading-6">
        {CODE.map((l, i) => (
          <div key={i} className={`px-4 transition-colors ${lines.includes(i) ? 'bg-emerald-400/15 text-emerald-200' : 'text-white/40'}`}>{l}</div>
        ))}
      </pre>
      <p className="mt-2 font-dm text-[12.5px] text-slate-500">{lines.length ? `Found on ${lines.length} line${lines.length > 1 ? 's' : ''}.` : 'Nothing satisfies it yet, so the task stays open.'}</p>
    </>
  );
};

const WORK = {
  now: [48, 22, 18, 12],
  before: [31, 29, 27, 13],
};
const KINDS = ['New features', 'Partial work', 'Bug fixes', 'Refactors'];

const RadarCard: React.FC = () => {
  const [period, setPeriod] = useState<'now' | 'before'>('now');
  return (
    <>
      <h3 className={TITLE}>A team signal, not surveillance.</h3>
      <p className={BODY}>What the sprint is made of. No keystrokes, screen time or line counts per person.</p>
      <div className="mt-4 flex gap-4 font-dm text-[13px]">
        {(['now', 'before'] as const).map((p) => (
          <button key={p} type="button" aria-pressed={period === p} onClick={() => setPeriod(p)} className={period === p ? 'font-semibold text-[#110E1F]' : 'text-slate-400 hover:text-slate-700'}>
            {p === 'now' ? 'This sprint' : 'Last sprint'}
          </button>
        ))}
      </div>
      <ul className="mt-4 space-y-3">
        {KINDS.map((k, i) => (
          <li key={k} className="grid grid-cols-[100px_minmax(0,1fr)_38px] items-center gap-3 font-dm text-[13px]">
            <span className="text-slate-700">{k}</span>
            <span className="h-1.5 rounded-sm bg-slate-200/70">
              <span className={`block h-full rounded-sm transition-[width] duration-500 ease-out ${['bg-violet-600', 'bg-cyan-500', 'bg-amber-500', 'bg-emerald-500'][i]}`} style={{ width: `${WORK[period][i] * 2}%` }} />
            </span>
            <span className="text-right font-jet text-[12px] text-slate-500">{WORK[period][i]}%</span>
          </li>
        ))}
      </ul>
    </>
  );
};

const SUGGESTIONS = [
  { who: 'Sana', what: 'Voice transcription in chat', score: 0.86 },
  { who: 'Omar', what: 'Persona state machine', score: 0.81 },
];

const ReviewCard: React.FC = () => {
  const [decided, setDecided] = useState<Record<number, 'accepted' | 'rejected' | undefined>>({});
  return (
    <>
      <h3 className={TITLE}>A review desk, not another inbox.</h3>
      <p className={BODY}>One click to approve, with the diff and the reasoning attached. Every decision can be undone.</p>
      <ul className="mt-4">
        {SUGGESTIONS.map((s, i) => {
          const d = decided[i];
          return (
            <li key={s.what} className="flex flex-wrap items-center gap-3 border-t border-slate-200/70 py-3">
              <div className="min-w-0 flex-1 font-dm text-[14px] text-[#110E1F]">
                {s.who} for "{s.what}" <span className="ml-1 font-jet text-[11.5px] text-slate-500">{s.score.toFixed(2)}</span>
              </div>
              {d ? (
                <>
                  <Status tone={d === 'accepted' ? 'emerald' : 'slate'}>{d === 'accepted' ? 'Accepted' : 'Rejected'}</Status>
                  <button type="button" onClick={() => setDecided((v) => ({ ...v, [i]: undefined }))} className={BTN}><RotateCcw className="size-3.5" />Undo</button>
                </>
              ) : (
                <>
                  <button type="button" onClick={() => setDecided((v) => ({ ...v, [i]: 'rejected' }))} className={BTN} aria-label={`Reject ${s.who}`}><X className="size-3.5" /></button>
                  <button type="button" onClick={() => setDecided((v) => ({ ...v, [i]: 'accepted' }))} className="inline-flex h-8 items-center gap-1.5 rounded-lg bg-violet-600 px-3 font-dm text-[13px] font-semibold text-white hover:bg-violet-500">
                    <Check className="size-3.5" />Accept
                  </button>
                </>
              )}
            </li>
          );
        })}
      </ul>
    </>
  );
};

// Placement in a 12-column grid on large screens: off-grid starts, offsets and a slight turn each.
const PLACES = [
  'lg:col-span-5 lg:col-start-1 lg:-rotate-2',
  'lg:col-span-5 lg:col-start-7 lg:mt-24 lg:rotate-[1.5deg]',
  'lg:col-span-5 lg:col-start-2 lg:mt-10 lg:rotate-1',
  'lg:col-span-6 lg:col-start-7 lg:mt-16 lg:-rotate-[1.5deg]',
];

const WORD = 'select-none whitespace-nowrap px-[0.12em] pb-[0.06em] font-brico text-[22vw] font-bold leading-none tracking-[-0.05em]';

/**
 * The outlined word behind the collage. Around the cursor it fills in solid, like the hero's light; the fill
 * eases after the pointer and grows in when the pointer enters the section.
 */
const EvidenceWord: React.FC<{ sectionRef: React.RefObject<HTMLElement> }> = ({ sectionRef }) => {
  const wordRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const section = sectionRef.current;
    const word = wordRef.current;
    if (!section || !word) return;
    const ease = prefersReducedMotion() ? 1 : 0.14;
    const target = { x: 0, y: 0, r: 0 };
    const pos = { x: 0, y: 0, r: 0 };
    let raf = 0;
    const step = () => {
      pos.x += (target.x - pos.x) * ease;
      pos.y += (target.y - pos.y) * ease;
      pos.r += (target.r - pos.r) * ease;
      word.style.setProperty('--ex', `${pos.x}px`);
      word.style.setProperty('--ey', `${pos.y}px`);
      word.style.setProperty('--er', `${pos.r}px`);
      const moving = Math.abs(target.x - pos.x) + Math.abs(target.y - pos.y) + Math.abs(target.r - pos.r) > 0.5;
      raf = moving ? requestAnimationFrame(step) : 0;
    };
    const kick = () => {
      if (!raf) raf = requestAnimationFrame(step);
    };
    const onMove = (e: PointerEvent) => {
      const r = word.getBoundingClientRect();
      target.x = e.clientX - r.left;
      target.y = e.clientY - r.top;
      if (pos.r < 1) { pos.x = target.x; pos.y = target.y; }
      target.r = 230;
      kick();
    };
    const onLeave = () => {
      target.r = 0;
      kick();
    };
    section.addEventListener('pointermove', onMove);
    section.addEventListener('pointerleave', onLeave);
    return () => {
      section.removeEventListener('pointermove', onMove);
      section.removeEventListener('pointerleave', onLeave);
      cancelAnimationFrame(raf);
    };
  }, [sectionRef]);

  const mask = 'radial-gradient(circle var(--er, 0px) at var(--ex, 0px) var(--ey, 0px), #000 0%, #000 55%, transparent 100%)';
  return (
    <div ref={wordRef} aria-hidden="true" className="pointer-events-none absolute left-1/2 top-[52%] -translate-x-1/2 -translate-y-1/2">
      <p className={`${WORD} text-transparent [-webkit-text-stroke:2px_rgba(124,58,237,0.32)]`}>evidence</p>
      <p className={`${WORD} absolute inset-0 text-violet-600`} style={{ WebkitMaskImage: mask, maskImage: mask }}>evidence</p>
    </div>
  );
};

export const FeatureGrid: React.FC = () => {
  const sectionRef = useRef<HTMLElement>(null);
  useBlushes(sectionRef);
  return (
    <section ref={sectionRef} id="features" data-theme="light" aria-labelledby="features-title" className="relative py-28 sm:py-40">
      <ColorField className="left-[3%] top-[26%] h-[26rem] w-[26rem] opacity-80" color="#A78BFA" depth={60} />
      <ColorField className="right-[6%] top-[52%] h-96 w-96 opacity-70" color="#67E8F9" depth={-50} />
      <ColorField className="left-[42%] bottom-[2%] h-80 w-80 opacity-70" color="#F0ABFC" depth={40} />
      <EvidenceWord sectionRef={sectionRef} />

      <div className="relative mx-auto max-w-6xl px-5">
        <h2 id="features-title" className="max-w-2xl font-brico text-[clamp(36px,5vw,64px)] font-semibold leading-[0.98] tracking-[-0.03em] text-[#110E1F]">
          Every board move comes with the evidence.
        </h2>
        <div className="mt-16 grid gap-6 lg:grid-cols-12 lg:gap-y-0">
          {[SpecCard, CodeCard, RadarCard, ReviewCard].map((Card, i) => (
            <Glass
              as="article"
              key={i}
              className={`p-6 transition-transform duration-500 ease-out hover:z-10 lg:hover:rotate-0 lg:hover:-translate-y-1 sm:p-7 ${PLACES[i]}`}
            >
              <Card />
            </Glass>
          ))}
        </div>
      </div>
    </section>
  );
};
