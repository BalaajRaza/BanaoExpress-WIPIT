import React, { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { ArrowUpRight, FileText } from 'lucide-react';
import {
  DocumentReport, PlanFeatureItem, PlanPhaseItem, PlanSnapshot, PlanTaskItem, RequirementItem, Task,
} from '../../types';
import { Avatar } from '../Common/ui';
import { statusLabel } from '../../utils/status';
import { fmtShort } from './usePlan';

/**
 * The plan as one picture: what the document says, what will be built, the work, and when.
 * Select anything and violet lines trace where it came from and what it became.
 */

export interface PlanMapData {
  snapshot: PlanSnapshot | null;
  tasks: PlanTaskItem[];
  documents: DocumentReport[];
  requirements: RequirementItem[];
}

type Col = 'doc' | 'req' | 'feat' | 'task' | 'phase';

const COLS: Record<Col, { title: string; band: string }> = {
  doc: { title: 'Document', band: 'bg-stage-doc' },
  req: { title: 'Requirements', band: 'bg-stage-req' },
  feat: { title: 'Features', band: 'bg-stage-feat' },
  task: { title: 'Tasks', band: 'bg-stage-task' },
  phase: { title: 'Phases', band: 'bg-stage-phase' },
};

const GRID: Record<number, string> = {
  4: 'grid-cols-[minmax(300px,1.35fr)_minmax(230px,1fr)_minmax(260px,1.15fr)_minmax(210px,.85fr)]',
  5: 'grid-cols-[minmax(280px,1.25fr)_minmax(220px,1fr)_minmax(220px,1fr)_minmax(250px,1.05fr)_minmax(200px,.8fr)]',
};

const k = (col: Col, id: string) => `${col}:${id}`;
/** PDF text breaks at every line end; join those back into sentences, keeping list items on their own lines. */
const reflow = (text: string) => text.replace(/\n(?!\s*(?:[•▪◦*-]|\d+[.)]\s))/g, ' ').replace(/ {2,}/g, ' ');
const escapeRe = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');

/** Splits text around the quotes it contains (whitespace-tolerant), marking each; `hot` quotes get the strong mark. */
function markQuotes(text: string, quotes: Array<{ q: string; hot: boolean }>): React.ReactNode[] {
  const spans: Array<{ start: number; end: number; hot: boolean }> = [];
  for (const { q, hot } of quotes) {
    const words = q.trim().split(/\s+/).filter(Boolean);
    if (words.length < 2) continue;
    const m = new RegExp(words.map(escapeRe).join('\\s+')).exec(text);
    if (m) spans.push({ start: m.index, end: m.index + m[0].length, hot });
  }
  spans.sort((a, b) => a.start - b.start);
  const out: React.ReactNode[] = [];
  let at = 0;
  spans.forEach((s, i) => {
    if (s.start < at) return; // overlapping quote: keep the first
    if (s.start > at) out.push(text.slice(at, s.start));
    out.push(<mark key={i} className={`hl ${s.hot ? 'hl-hot' : ''}`}>{text.slice(s.start, s.end)}</mark>);
    at = s.end;
  });
  out.push(text.slice(at));
  return out;
}

interface Line { d: string; x1: number; y1: number; x2: number; y2: number; clipped: boolean }

export const PlanMap: React.FC<{
  data: PlanMapData;
  boardTasks: Task[];
  onOpenTask?: (taskId: string) => void;
}> = ({ data, boardTasks, onOpenTask }) => {
  const { snapshot, tasks, documents, requirements } = data;
  const features = useMemo(() => (snapshot?.features || []).filter((f) => f.status === 'PROPOSED'), [snapshot]);
  const phases = useMemo(() => [...(snapshot?.phases || [])].sort((a, b) => a.ordinal - b.ordinal), [snapshot]);
  const reqs = useMemo(() => requirements.filter((r) => r.status !== 'REJECTED' && r.status !== 'MERGED'), [requirements]);
  const sections = useMemo(
    () => documents.flatMap((d) => d.sections.filter((s) => s.included && s.role !== 'NON_REQUIREMENT')
      .map((s) => ({ ...s, doc: d.filename || 'Pasted text' }))),
    [documents],
  );
  const cols: Col[] = reqs.length ? ['doc', 'req', 'feat', 'task', 'phase'] : ['doc', 'feat', 'task', 'phase'];
  const colIndex = (c: Col) => cols.indexOf(c);
  const boardById = useMemo(() => new Map(boardTasks.map((t) => [t.id, t])), [boardTasks]);
  const scheduleByPhase = useMemo(
    () => new Map((snapshot?.plan?.schedule?.phases || []).map((p) => [p.id, p])), [snapshot]);

  // Links between artifacts, in both directions.
  const adj = useMemo(() => {
    const m = new Map<string, Set<string>>();
    const link = (a: string, b: string) => {
      if (!m.has(a)) m.set(a, new Set());
      if (!m.has(b)) m.set(b, new Set());
      m.get(a)!.add(b); m.get(b)!.add(a);
    };
    const sectionIds = new Set(sections.map((s) => s.id));
    const featById = new Map(features.map((f) => [f.id, f]));
    const reqByKey = new Map(reqs.map((r) => [r.key, r]));
    features.forEach((f) => f.sources.forEach((s) => sectionIds.has(s.section_id) && link(k('feat', f.id), k('doc', s.section_id))));
    reqs.forEach((r) => r.section_id && sectionIds.has(r.section_id) && link(k('req', r.id), k('doc', r.section_id)));
    tasks.forEach((t) => {
      if (t.feature_id && featById.has(t.feature_id)) link(k('task', t.id), k('feat', t.feature_id));
      const phaseId = t.phase_id || (t.feature_id ? featById.get(t.feature_id)?.phase_id : null);
      if (phaseId) link(k('task', t.id), k('phase', phaseId));
      t.requirement_keys.forEach((key) => {
        const r = reqByKey.get(key);
        if (!r) return;
        if (t.feature_id && featById.has(t.feature_id)) link(k('req', r.id), k('feat', t.feature_id));
        else link(k('req', r.id), k('task', t.id));
      });
    });
    return m;
  }, [sections, features, reqs, tasks]);

  const nodesByCol = useMemo(() => ({
    doc: sections.map((s) => k('doc', s.id)),
    req: reqs.map((r) => k('req', r.id)),
    feat: features.map((f) => k('feat', f.id)),
    task: tasks.map((t) => k('task', t.id)),
    phase: phases.map((p) => k('phase', p.id)),
  }), [sections, reqs, features, tasks, phases]);

  // Open on a feature whose quote was found word for word, so the first view already shows a trace.
  const initial = useMemo(() => {
    const quoted = features.find((f) => f.sources.some((s) => s.verification === 'VERIFIED' && s.quote));
    const f = quoted || features[0];
    return f ? k('feat', f.id) : null;
  }, [features]);
  const [selected, setSelected] = useState<string | null>(null);
  useEffect(() => { setSelected((cur) => cur ?? initial); }, [initial]);

  // Everything upstream and downstream of the selection.
  const hot = useMemo(() => {
    const set = new Set<string>();
    if (!selected) return set;
    set.add(selected);
    const sc = colIndex(selected.split(':')[0] as Col);
    const colOf = (key: string) => colIndex(key.split(':')[0] as Col);
    for (let c = sc - 1; c >= 0; c--) {
      nodesByCol[cols[c]].forEach((n) => {
        for (const nb of adj.get(n) || []) if (set.has(nb) && colOf(nb) > c && colOf(nb) <= sc) { set.add(n); break; }
      });
    }
    for (let c = sc + 1; c < cols.length; c++) {
      nodesByCol[cols[c]].forEach((n) => {
        for (const nb of adj.get(n) || []) if (set.has(nb) && colOf(nb) < c && colOf(nb) >= sc) { set.add(n); break; }
      });
    }
    return set;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selected, adj, nodesByCol, cols.length]);

  // ----- trace lines
  const wrapRef = useRef<HTMLDivElement>(null);
  const colRefs = useRef<Partial<Record<Col, HTMLDivElement | null>>>({});
  const itemRefs = useRef(new Map<string, HTMLElement>());
  const register = useCallback((key: string) => (el: HTMLElement | null) => {
    if (el) itemRefs.current.set(key, el); else itemRefs.current.delete(key);
  }, []);
  const [lines, setLines] = useState<Line[]>([]);
  const frame = useRef(0);

  const measure = useCallback(() => {
    cancelAnimationFrame(frame.current);
    frame.current = requestAnimationFrame(() => {
      const wrap = wrapRef.current;
      if (!wrap || !selected) { setLines([]); return; }
      const box = wrap.getBoundingClientRect();
      const point = (key: string, side: 'left' | 'right') => {
        const el = itemRefs.current.get(key);
        const col = colRefs.current[key.split(':')[0] as Col];
        if (!el || !col) return null;
        const r = el.getBoundingClientRect();
        const c = col.getBoundingClientRect();
        const raw = r.top + Math.min(r.height / 2, 18);
        const y = Math.max(c.top + 56, Math.min(c.bottom - 6, raw)); // 56: below the sticky column head
        return { x: (side === 'right' ? r.right : r.left) - box.left, y: y - box.top, clipped: y !== raw };
      };
      const out: Line[] = [];
      for (const a of hot) {
        for (const b of adj.get(a) || []) {
          if (!hot.has(b)) continue;
          const ca = colIndex(a.split(':')[0] as Col);
          const cb = colIndex(b.split(':')[0] as Col);
          if (ca >= cb) continue;
          const p = point(a, 'right');
          const q = point(b, 'left');
          if (!p || !q) continue;
          const mid = (q.x - p.x) / 2;
          out.push({
            d: `M${p.x} ${p.y} C${p.x + mid} ${p.y} ${q.x - mid} ${q.y} ${q.x} ${q.y}`,
            x1: p.x, y1: p.y, x2: q.x, y2: q.y, clipped: p.clipped || q.clipped,
          });
        }
      }
      setLines(out);
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [hot, adj, selected, cols.length]);

  // Bring the first linked item of every other column into view, then draw.
  useLayoutEffect(() => {
    if (!selected) return;
    const selCol = selected.split(':')[0];
    cols.forEach((c) => {
      if (c === selCol) return;
      const col = colRefs.current[c];
      const first = nodesByCol[c].find((n) => hot.has(n));
      const el = first ? itemRefs.current.get(first) : null;
      if (!col || !el) return;
      const top = el.offsetTop - 64;
      if (el.offsetTop < col.scrollTop + 56 || el.offsetTop + 40 > col.scrollTop + col.clientHeight) {
        col.scrollTo({ top: Math.max(0, top), behavior: 'smooth' });
      }
    });
    measure();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selected, hot]);

  useEffect(() => {
    const wrap = wrapRef.current;
    if (!wrap) return;
    const ro = new ResizeObserver(() => measure());
    ro.observe(wrap);
    window.addEventListener('resize', measure);
    return () => { ro.disconnect(); window.removeEventListener('resize', measure); cancelAnimationFrame(frame.current); };
  }, [measure]);

  const pick = (key: string) => setSelected((cur) => (cur === key ? null : key));
  const state = (key: string) => (!selected ? 'idle' : hot.has(key) ? (key === selected ? 'sel' : 'hot') : 'dim');
  const itemClass = (key: string) => {
    const s = state(key);
    return `group relative w-full text-left px-2.5 -mx-2.5 py-2.5 rounded-md border-b border-[#EDEDEA] transition-[opacity,background-color] duration-300 ease-out focus-visible:outline-offset-[-2px] ${
      s === 'sel' ? 'bg-violet-100' : s === 'hot' ? 'bg-violet-50' : 'hover:bg-white'} ${s === 'dim' ? 'opacity-[.45] hover:opacity-90' : ''}`;
  };

  const quotesFor = (sectionId: string) => {
    const out: Array<{ q: string; hot: boolean }> = [];
    features.forEach((f) => f.sources.forEach((s) => {
      if (s.section_id === sectionId && s.quote) out.push({ q: s.quote, hot: hot.has(k('feat', f.id)) });
    }));
    reqs.forEach((r) => {
      if (r.section_id === sectionId && r.quote) out.push({ q: r.quote, hot: hot.has(k('req', r.id)) });
    });
    return out;
  };

  const head = (c: Col, count: number, extra?: React.ReactNode) => (
    <div className="sticky top-0 z-[1] bg-paper pb-2.5 shadow-[0_8px_8px_-8px_#FAFAF8]">
      <div className={`h-1.5 ${COLS[c].band}`} />
      <h2 className="mt-3 flex items-baseline justify-between text-[13px] font-extrabold text-ink">
        {COLS[c].title}
        <span className="mono text-[11.5px] font-medium text-slate-500 tnum">{extra ?? count}</span>
      </h2>
    </div>
  );

  const scroller = (c: Col) => ({
    ref: (el: HTMLDivElement | null) => { colRefs.current[c] = el; },
    onScroll: measure,
    className: `relative overflow-y-auto overscroll-contain px-4 first:pl-0 border-l border-rule first:border-l-0 pb-6`,
  });

  const phaseOf = (f: PlanFeatureItem) => phases.find((p) => p.id === f.phase_id);
  const featureOf = (t: PlanTaskItem) => features.find((f) => f.id === t.feature_id);

  return (
    <div className="overflow-x-auto -mx-4 px-4 sm:mx-0 sm:px-0">
      <div ref={wrapRef} className={`relative grid ${GRID[cols.length]} h-[max(520px,calc(100vh-236px))] min-w-[1000px]`}>
        {/* Document */}
        <div {...scroller('doc')}>
          {head('doc', sections.length, documents.length === 1 ? (documents[0].filename || 'Pasted text') : `${documents.length} files`)}
          {sections.length === 0 && <p className="text-[13px] text-slate-500 py-3">No document text yet.</p>}
          {sections.map((s) => {
            const key = k('doc', s.id);
            const linked = (adj.get(key)?.size || 0) > 0;
            return (
              <button key={s.id} type="button" ref={register(key)} onClick={() => linked && pick(key)}
                aria-pressed={selected === key} disabled={!linked}
                className={`${itemClass(key)} block disabled:cursor-default ${!linked && selected ? 'opacity-[.3]' : ''}`}>
                <span className="block code-tag text-slate-500 mb-0.5">
                  {s.page_start ? `p.${s.page_start}` : `§${s.ordinal + 1}`}{linked ? ` · cited by ${adj.get(key)!.size}` : ''}
                </span>
                {s.heading && <span className="block text-[13px] font-bold text-ink mb-1">{s.heading}</span>}
                <span className="block text-[13px] leading-[1.6] text-slate-700 whitespace-pre-line">
                  {markQuotes(((t) => (t.length > 900 ? `${t.slice(0, 900)}…` : t))(reflow(s.text)), quotesFor(s.id))}
                </span>
              </button>
            );
          })}
        </div>

        {/* Requirements (projects planned with the earlier flow) */}
        {cols.includes('req') && (
          <div {...scroller('req')}>
            {head('req', reqs.length)}
            {reqs.map((r) => {
              const key = k('req', r.id);
              return (
                <button key={r.id} type="button" ref={register(key)} onClick={() => pick(key)} aria-pressed={selected === key} className={itemClass(key)}>
                  <span className="block code-tag text-slate-500 mb-0.5">
                    {r.key} · {r.verification === 'VERIFIED' ? 'quoted' : r.verification === 'VERIFIED_FUZZY' ? 'close match' : 'not found in text'}
                  </span>
                  <span className="block text-[13.5px] font-semibold text-ink leading-snug">{r.statement}</span>
                  {r.quote && state(key) !== 'idle' && state(key) !== 'dim' && (
                    <span className="block mt-1 text-[12.5px] italic text-slate-600 leading-snug">“{r.quote}”</span>
                  )}
                </button>
              );
            })}
          </div>
        )}

        {/* Features */}
        <div {...scroller('feat')}>
          {head('feat', features.length)}
          {features.map((f) => {
            const key = k('feat', f.id);
            const pages = Array.from(new Set(f.sources.map((s) => s.page).filter(Boolean))).slice(0, 3);
            const quoted = f.sources.filter((s) => s.verification === 'VERIFIED').length;
            return (
              <button key={f.id} type="button" ref={register(key)} onClick={() => pick(key)} aria-pressed={selected === key} className={itemClass(key)}>
                <span className="block code-tag text-slate-500 mb-0.5">
                  {f.key}{pages.length ? ` · p.${pages.join(', ')}` : ''}{quoted ? ` · ${quoted} quoted` : ''}
                </span>
                <span className="block text-[13.5px] font-semibold text-ink leading-snug">{f.name}</span>
                <span className="block mt-1 text-[12px] text-slate-500 tnum">
                  {f.task_count} {f.task_count === 1 ? 'task' : 'tasks'} · {f.effort_days} days{phaseOf(f) ? ` · ${phaseOf(f)!.name}` : ''}
                </span>
              </button>
            );
          })}
        </div>

        {/* Tasks */}
        <div {...scroller('task')}>
          {head('task', tasks.length)}
          {tasks.map((t) => {
            const key = k('task', t.id);
            const board = t.task_id ? boardById.get(t.task_id) : undefined;
            const f = featureOf(t);
            return (
              <div key={t.id} ref={register(key)} className={itemClass(key)}>
                <button type="button" onClick={() => pick(key)} aria-pressed={selected === key} className="block w-full text-left">
                  <span className="block code-tag text-slate-500 mb-0.5">
                    {board?.key || f?.key || 'Task'}{t.estimate_days ? ` · ${t.estimate_days}d` : ''}{t.planned_start ? ` · ${fmtShort(t.planned_start)}` : ''}
                  </span>
                  <span className="flex items-start gap-2">
                    <Avatar name={t.assignee_name} />
                    <span className="text-[13.5px] font-semibold text-ink leading-snug">{t.title}</span>
                  </span>
                </button>
                {board && (
                  <span className="mt-1.5 ml-7 flex items-center gap-2 text-[11.5px]">
                    <span className={`inline-flex items-center gap-1 font-semibold ${
                      board.status === 'DONE' ? 'text-stage-task-text' : board.status === 'IN_REVIEW' ? 'text-amber-700' : 'text-slate-500'}`}>
                      <span className={`w-1.5 h-1.5 rounded-full ${
                        board.status === 'DONE' ? 'bg-stage-task' : board.status === 'IN_REVIEW' ? 'bg-amber-500' : 'bg-slate-300'}`} />
                      {statusLabel(board.status)}
                    </span>
                    {onOpenTask && selected === key && (
                      <button type="button" onClick={() => onOpenTask(board.id)}
                        className="inline-flex items-center gap-0.5 font-semibold text-violet-700 hover:underline animate-rise">
                        Open card <ArrowUpRight className="w-3 h-3" />
                      </button>
                    )}
                  </span>
                )}
              </div>
            );
          })}
        </div>

        {/* Phases: how long each has, against how long its work needs */}
        <div {...scroller('phase')}>
          {head('phase', phases.length)}
          {phases.map((p) => <PhaseRow key={p.id} phase={p} sched={scheduleByPhase.get(p.id)}
            refCb={register(k('phase', p.id))} onClick={() => pick(k('phase', p.id))}
            pressed={selected === k('phase', p.id)} className={itemClass(k('phase', p.id))} />)}
        </div>

        {/* The trace */}
        <svg className="absolute inset-0 w-full h-full pointer-events-none overflow-visible" aria-hidden>
          <g key={selected || 'none'} fill="none" stroke="#6D4AFF" strokeWidth={2} strokeLinecap="round">
            {lines.map((l, i) => (
              <g key={i} opacity={l.clipped ? 0.45 : 1}>
                <path d={l.d} pathLength={1} strokeDasharray={l.clipped ? '0.02 0.02' : '1'} className={l.clipped ? '' : 'animate-draw'}
                  style={{ ['--len' as string]: 1, animationDelay: `${Math.min(i, 8) * 35}ms` }} />
                <circle cx={l.x1} cy={l.y1} r={3.5} fill="#6D4AFF" stroke="none" />
                <circle cx={l.x2} cy={l.y2} r={3.5} fill="#6D4AFF" stroke="none" />
              </g>
            ))}
          </g>
        </svg>
      </div>
    </div>
  );
};

const PhaseRow: React.FC<{
  phase: PlanPhaseItem;
  sched?: { duration_days: number; needed_days: number; overflow_days: number; effort_days: number };
  refCb: (el: HTMLElement | null) => void;
  onClick: () => void;
  pressed: boolean;
  className: string;
}> = ({ phase, sched, refCb, onClick, pressed, className }) => {
  const has = sched && sched.duration_days > 0;
  const scale = has ? Math.max(sched!.duration_days, sched!.needed_days, 1) : 1;
  const fill = has ? Math.min(100, (sched!.needed_days / scale) * 100) : 0;
  const tick = has ? (sched!.duration_days / scale) * 100 : 0;
  const over = sched?.overflow_days || 0;
  return (
    <button type="button" ref={refCb} onClick={onClick} aria-pressed={pressed} className={className}>
      <span className="block text-[14px] font-bold text-ink">{/^phase \d+$/i.test(phase.name.trim()) ? phase.name : `${phase.ordinal + 1} · ${phase.name}`}</span>
      <span className="block text-[11.5px] text-slate-500 tnum">
        {phase.start_date ? `${fmtShort(phase.start_date)} – ${fmtShort(phase.end_date)}` : 'Not scheduled'}
      </span>
      {has && (
        <>
          <span className="relative block h-2 mt-2 rounded-sm bg-[#EDEDEA]"
            role="img" aria-label={`Has ${sched!.duration_days} working days, needs ${sched!.needed_days}`}>
            <span className="absolute inset-y-0 left-0 rounded-sm bg-stage-phase transition-[width] duration-500 ease-out" style={{ width: `${fill}%` }} />
            <span className="absolute -top-[3px] -bottom-[3px] w-0.5 bg-ink" style={{ left: `calc(${tick}% - 1px)` }} />
          </span>
          <span className="mt-1.5 block text-[11.5px] leading-snug tnum">
            <span className="block text-slate-500">Needs {sched!.needed_days} days, has {sched!.duration_days}</span>
            {over > 0 ? <span className="block font-bold text-alert">Over by {over} {over === 1 ? 'day' : 'days'}</span>
              : <span className="block font-semibold text-stage-task-text">Fits</span>}
          </span>
        </>
      )}
    </button>
  );
};

/** Empty map: the plan has no features yet. */
export const PlanMapEmpty: React.FC<{ onStart: () => void }> = ({ onStart }) => (
  <div className="grid grid-cols-1 md:grid-cols-4 border-t border-rule">
    {(['doc', 'feat', 'task', 'phase'] as Col[]).map((c, i) => (
      <div key={c} className="px-4 first:pl-0 md:border-l border-rule first:border-l-0 pb-8">
        <div className={`h-1.5 ${COLS[c].band} ${i ? 'opacity-25' : ''}`} />
        <h2 className="mt-3 text-[13px] font-extrabold text-ink">{COLS[c].title}</h2>
        {i === 0 ? (
          <div className="mt-3">
            <p className="text-[13.5px] text-slate-700 leading-relaxed">
              Add a PRD, spec or notes. WIPit reads it into features, breaks those into tasks, and schedules them into
              phases. Every item keeps a line back to the sentence it came from.
            </p>
            <button type="button" onClick={onStart}
              className="mt-4 inline-flex items-center gap-1.5 h-9 px-3.5 rounded-lg shiny-btn text-white text-[13.5px] font-bold shadow-purple-sm">
              <FileText className="w-4 h-4" /> Add a document
            </button>
          </div>
        ) : (
          <div className="mt-3 space-y-2" aria-hidden>
            {[0, 1, 2].map((j) => <div key={j} className="h-9 rounded-md border border-dashed border-slate-300" />)}
          </div>
        )}
      </div>
    ))}
  </div>
);
