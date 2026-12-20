import React, { useEffect, useMemo, useState } from 'react';
import { ArrowLeft, ArrowRight, FileText, Lightbulb, Loader2, Plus, Trash2, X } from 'lucide-react';
import { api } from '../../services/api';
import { PhaseAdvice, PlanBrief, WorkScope } from '../../types';
import { PlanState, fmtDay, todayIso } from './usePlan';
import { ErrorNotice } from './StepStatus';

interface Props {
  scope: WorkScope;
  plan: PlanState;
  onBack: () => void;
  onContinue: () => void;
}

const DAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];

interface PhaseRow { id?: string; name: string; goal?: string | null; duration_days: number | null }

function addDays(iso: string, days: number): string {
  const [y, m, d] = iso.split('-').map(Number);
  const dt = new Date(y, m - 1, d + days);
  return `${dt.getFullYear()}-${String(dt.getMonth() + 1).padStart(2, '0')}-${String(dt.getDate()).padStart(2, '0')}`;
}

function workingDaysBetween(start: string, end: string, mask: string): number {
  let n = 0;
  let cur = start;
  for (let i = 0; i < 3660 && cur <= end; i++) {
    const [y, m, d] = cur.split('-').map(Number);
    const wd = (new Date(y, m - 1, d).getDay() + 6) % 7;
    if (mask[wd] === '1') n++;
    cur = addDays(cur, 1);
  }
  return n;
}

/** Step 2: how much time there is, which days the team works, and the phases. Prefilled from the document. */
export const TimelineStage: React.FC<Props> = ({ scope, plan, onBack, onContinue }) => {
  const info = plan.snapshot?.plan || null;
  const brief = (info?.brief && 'summary' in info.brief ? info.brief : null) as PlanBrief | null;
  const [start, setStart] = useState(todayIso());
  const [deadline, setDeadline] = useState('');
  const [mask, setMask] = useState('1111100');
  const [phases, setPhases] = useState<PhaseRow[]>([]);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [advice, setAdvice] = useState<PhaseAdvice | null>(null);
  const [advising, setAdvising] = useState(false);

  useEffect(() => {
    if (!info) return;
    setStart(info.start_date || todayIso());
    setDeadline(info.deadline || '');
    setMask(info.working_days || '1111100');
    setPhases((plan.snapshot?.phases || []).map((p) => ({ id: p.id, name: p.name, goal: p.goal, duration_days: p.duration_days ?? null })));
  }, [info?.id, info?.start_date, info?.deadline, plan.snapshot?.phases?.length]); // eslint-disable-line react-hooks/exhaustive-deps

  const available = useMemo(() => (deadline && start && deadline >= start ? workingDaysBetween(start, deadline, mask) : null), [start, deadline, mask]);
  const phaseTotal = phases.reduce((s, p) => s + (p.duration_days || 0), 0);
  const facts = brief?.timeline;
  const hasFacts = !!facts && (facts.phases?.length || facts.deadline || facts.total_duration_weeks || facts.total_duration_days);

  const setWeeks = (weeks: number) => {
    if (!start || !weeks) return;
    setDeadline(addDays(start, Math.round(weeks * 7) - 1));
  };

  // Ask how to split the working days across the phases (or which phases to have, when there are none). The
  // server fits the answer to the days available, so it never suggests more time than the deadline allows.
  const suggest = async () => {
    if (!available) {
      setError('Set a deadline, or how many weeks the project should take, first.');
      return;
    }
    setError(null);
    setAdvising(true);
    try {
      const named = phases.filter((p) => p.name.trim()).map((p) => ({ name: p.name.trim(), goal: p.goal || '' }));
      setAdvice(await api.getPhaseAdvice(scope, available, named));
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setAdvising(false);
    }
  };
  const applyAdvice = () => {
    if (!advice) return;
    if (advice.proposed_new_phases) {
      setPhases(advice.phases.map((p) => ({ name: p.name, goal: p.goal, duration_days: p.duration_days })));
    } else {
      const named = phases.filter((p) => p.name.trim());
      setPhases(named.map((p, i) => ({ ...p, duration_days: advice.phases[i]?.duration_days ?? p.duration_days })));
    }
    setAdvice(null);
  };
  const adviceModel = advice?.engine?.model;

  const save = async () => {
    setError(null);
    if (!deadline) {
      setError('Set a deadline, or how many weeks the project should take.');
      return;
    }
    if (!mask.includes('1')) {
      setError('Pick at least one working day.');
      return;
    }
    setSaving(true);
    try {
      await api.updateTimeline(scope, {
        start_date: start, deadline, working_days: mask,
        phases: phases.filter((p) => p.name.trim()).map((p) => ({ id: p.id, name: p.name.trim(), goal: p.goal, duration_days: p.duration_days || null })),
        confirm: true,
      });
      await plan.reload();
      onContinue();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="flex flex-col gap-4">
      <div>
        <h2 className="font-display text-lg font-semibold text-slate-900">How much time do you have?</h2>
        <p className="text-sm text-slate-600 mt-1">WIPit uses this to size the phases and schedule every task day by day.</p>
      </div>

      {hasFacts && (
        <div className="p-3 rounded-xl border border-purple-200 bg-purple-50 text-sm text-purple-900 flex items-start gap-2.5">
          <FileText className="w-4 h-4 mt-0.5 shrink-0" />
          <div>
            <div className="font-medium">Found in your document</div>
            <ul className="mt-1 text-xs text-purple-900/80 flex flex-col gap-0.5">
              {facts?.total_duration_weeks ? <li>Total: {facts.total_duration_weeks} weeks</li> : null}
              {facts?.deadline ? <li>Deadline: {fmtDay(facts.deadline)}</li> : null}
              {(facts?.phases || []).map((p, i) => (
                <li key={i}>{p.name}{p.duration_weeks ? `: ${p.duration_weeks} week${p.duration_weeks === 1 ? '' : 's'}` : ''}{p.quote ? ` (“${p.quote}”)` : ''}</li>
              ))}
            </ul>
            <div className="text-xs mt-1 text-purple-900/70">The fields below are filled in from this. Change anything that's wrong.</div>
          </div>
        </div>
      )}

      {error && <ErrorNotice message={error} onDismiss={() => setError(null)} />}

      <section className="p-4 rounded-xl border border-slate-200 bg-white grid sm:grid-cols-3 gap-4">
        <div>
          <label className="text-sm font-medium text-slate-700" htmlFor="tl-start">Start date</label>
          <input id="tl-start" type="date" value={start}
            onChange={(e) => {
              // Moving the start keeps the project the same length.
              const next = e.target.value;
              if (next && start && deadline) {
                const span = Math.round((Date.parse(deadline) - Date.parse(start)) / 86400000);
                setDeadline(addDays(next, span));
              }
              setStart(next);
            }}
            className="mt-1.5 w-full px-3 py-2 rounded-lg border border-slate-300 text-sm" />
        </div>
        <div>
          <label className="text-sm font-medium text-slate-700" htmlFor="tl-deadline">Deadline</label>
          <input id="tl-deadline" type="date" value={deadline} min={start} onChange={(e) => setDeadline(e.target.value)}
            className="mt-1.5 w-full px-3 py-2 rounded-lg border border-slate-300 text-sm" />
        </div>
        <div>
          <label className="text-sm font-medium text-slate-700" htmlFor="tl-weeks">Or a length in weeks</label>
          <input id="tl-weeks" type="number" min={1} max={104} placeholder="e.g. 8"
            onChange={(e) => setWeeks(Number(e.target.value))}
            className="mt-1.5 w-full px-3 py-2 rounded-lg border border-slate-300 text-sm" />
        </div>
        <div className="sm:col-span-3">
          <span className="text-sm font-medium text-slate-700">Which days does the team work?</span>
          <div className="mt-1.5 flex flex-wrap gap-1.5" role="group" aria-label="Working days">
            {DAYS.map((d, i) => {
              const on = mask[i] === '1';
              return (
                <button key={d} type="button" aria-pressed={on}
                  onClick={() => setMask(mask.slice(0, i) + (on ? '0' : '1') + mask.slice(i + 1))}
                  className={`px-3 py-1.5 rounded-lg text-sm border ${on ? 'bg-purple-600 border-purple-600 text-white' : 'bg-white border-slate-300 text-slate-600 hover:bg-slate-50'}`}>
                  {d}
                </button>
              );
            })}
          </div>
        </div>
        {available !== null && (
          <p className="sm:col-span-3 text-xs text-slate-500">
            That's {available} working day{available === 1 ? '' : 's'} from {fmtDay(start)} to {fmtDay(deadline)}.
          </p>
        )}
      </section>

      <section className="p-4 rounded-xl border border-slate-200 bg-white">
        <div className="flex items-center justify-between gap-2">
          <div>
            <h3 className="text-sm font-semibold text-slate-900">Phases</h3>
            <p className="text-xs text-slate-500 mt-0.5">
              {phases.length ? 'Leave a length empty and WIPit will size that phase from its work.'
                : "Your document doesn't define phases. Let WIPit suggest some for your timeline, add your own, or leave this empty and WIPit proposes phases with the features."}
            </p>
          </div>
          <div className="flex items-center gap-1.5 shrink-0">
            <button type="button" onClick={suggest} disabled={advising || !available}
              title={available ? `Split the ${available} working days between the phases` : 'Set a deadline first'}
              className="px-2.5 py-1.5 rounded-lg border border-purple-300 bg-purple-50 text-xs font-medium text-purple-800 hover:bg-purple-100 flex items-center gap-1 disabled:opacity-50">
              {advising ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Lightbulb className="w-3.5 h-3.5" />}
              {phases.length ? 'Suggest lengths' : 'Suggest phases'}
            </button>
            <button type="button" onClick={() => setPhases([...phases, { name: `Phase ${phases.length + 1}`, duration_days: null }])}
              className="px-2.5 py-1.5 rounded-lg border border-slate-300 text-xs font-medium text-slate-700 hover:bg-slate-50 flex items-center gap-1">
              <Plus className="w-3.5 h-3.5" /> Add phase
            </button>
          </div>
        </div>

        {advice && (
          <div className="mt-3 p-3.5 rounded-xl border border-purple-200 bg-purple-50/60" role="region" aria-label="Suggested phase lengths">
            <div className="flex items-start justify-between gap-2">
              <div>
                <h4 className="text-sm font-semibold text-purple-950 flex items-center gap-1.5">
                  <Lightbulb className="w-4 h-4 text-purple-600" />
                  {advice.proposed_new_phases ? 'Suggested phases' : 'Suggested lengths'} for {advice.available_days} working days
                </h4>
                <p className="text-xs text-purple-900/90 mt-1 leading-relaxed">{advice.advice}</p>
              </div>
              <button type="button" onClick={() => setAdvice(null)} aria-label="Dismiss suggestion" className="p-1 rounded text-purple-700 hover:bg-purple-100">
                <X className="w-3.5 h-3.5" />
              </button>
            </div>
            <ol className="mt-2.5 flex flex-col divide-y divide-purple-100 rounded-lg bg-white border border-purple-100">
              {advice.phases.map((p, i) => (
                <li key={`${p.name}-${i}`} className="px-3 py-2 flex items-start gap-3 text-sm">
                  <span className="w-5 text-xs text-slate-400 text-right pt-0.5">{i + 1}</span>
                  <span className="flex-1 min-w-0">
                    <span className="font-medium text-slate-900">{p.name}</span>
                    {p.reason && <span className="block text-xs text-slate-600 mt-0.5">{p.reason}</span>}
                    {!p.reason && p.goal && advice.proposed_new_phases && <span className="block text-xs text-slate-600 mt-0.5">{p.goal}</span>}
                  </span>
                  <span className="shrink-0 text-sm font-semibold text-purple-800 tabular-nums">{p.duration_days} day{p.duration_days === 1 ? '' : 's'}</span>
                </li>
              ))}
              {advice.buffer_days > 0 && (
                <li className="px-3 py-2 flex items-center gap-3 text-xs text-slate-500">
                  <span className="w-5" />
                  <span className="flex-1">Kept free for the unexpected</span>
                  <span className="shrink-0 tabular-nums">{advice.buffer_days} day{advice.buffer_days === 1 ? '' : 's'}</span>
                </li>
              )}
            </ol>
            <div className="mt-2.5 flex items-center justify-between gap-2">
              <span className="text-[11px] text-purple-900/70">
                {adviceModel ? 'Suggested by WIPit AI, then fitted to your calendar.' : 'Based on what each kind of phase usually takes.'}
              </span>
              <button type="button" onClick={applyAdvice}
                className="px-3 py-1.5 rounded-lg bg-purple-600 hover:bg-purple-700 text-white text-xs font-medium">
                {advice.proposed_new_phases ? 'Use these phases' : 'Use these lengths'}
              </button>
            </div>
          </div>
        )}
        {phases.length > 0 && (
          <ol className="mt-3 flex flex-col gap-2">
            {phases.map((p, i) => (
              <li key={p.id || i} className="flex items-center gap-2">
                <span className="w-5 text-xs text-slate-400 text-right">{i + 1}</span>
                <input aria-label={`Phase ${i + 1} name`} value={p.name}
                  onChange={(e) => setPhases(phases.map((x, j) => (j === i ? { ...x, name: e.target.value } : x)))}
                  className="flex-1 min-w-0 px-3 py-1.5 rounded-lg border border-slate-300 text-sm" />
                <input aria-label={`Phase ${i + 1} length in working days`} type="number" min={1} placeholder="Auto"
                  value={p.duration_days ?? ''}
                  onChange={(e) => setPhases(phases.map((x, j) => (j === i ? { ...x, duration_days: e.target.value ? Number(e.target.value) : null } : x)))}
                  className="w-20 px-2 py-1.5 rounded-lg border border-slate-300 text-sm" />
                <span className="text-xs text-slate-500 w-16">work days</span>
                <button type="button" aria-label={`Remove phase ${i + 1}`} onClick={() => setPhases(phases.filter((_, j) => j !== i))}
                  className="p-1.5 rounded text-slate-400 hover:text-rose-600 hover:bg-rose-50">
                  <Trash2 className="w-3.5 h-3.5" />
                </button>
              </li>
            ))}
          </ol>
        )}
        {available !== null && phaseTotal > available && (
          <div className="mt-2 p-2.5 rounded-lg border border-amber-200 bg-amber-50 text-xs text-amber-900 flex items-center justify-between gap-3">
            <span>
              The phases add up to {phaseTotal} working days, more than the {available} available before the deadline
              {hasFacts ? ' (their lengths came from the document)' : ''}.
            </span>
            <button type="button" onClick={suggest} disabled={advising}
              className="shrink-0 px-2.5 py-1 rounded-md bg-amber-600 hover:bg-amber-700 text-white font-medium disabled:opacity-50">
              Fit to {available} days
            </button>
          </div>
        )}
      </section>

      <div className="flex items-center justify-between pt-2">
        <button type="button" onClick={onBack} className="px-3 py-2 rounded-lg border border-slate-300 bg-white text-sm text-slate-700 hover:bg-slate-50 flex items-center gap-1.5">
          <ArrowLeft className="w-4 h-4" /> Back
        </button>
        <button type="button" onClick={save} disabled={saving}
          className="px-4 py-2 rounded-lg bg-purple-600 hover:bg-purple-700 text-white text-sm font-medium flex items-center gap-1.5 disabled:opacity-40">
          Save and continue <ArrowRight className="w-4 h-4" />
        </button>
      </div>
    </div>
  );
};
