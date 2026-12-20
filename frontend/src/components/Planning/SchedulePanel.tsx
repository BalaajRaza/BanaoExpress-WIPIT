import React, { useState } from 'react';
import { AlertTriangle, CalendarCheck, CheckCircle2, ChevronUp, Info, Link2, Users } from 'lucide-react';
import { PlanFeatureItem, PlanSchedule, ScheduleWarning } from '../../types';
import { Chip, MeterBar, Stat, TONE, Tone } from '../Common/ui';
import { fmtDay, fmtDays, fmtShort } from './usePlan';

interface Props {
  schedule: PlanSchedule;
  taskCount: number;
  totalDays: number;
  features: PlanFeatureItem[];
  phases: Array<{ id: string; name: string }>;
  onExtend: (w: ScheduleWarning) => void;
  onMoveFeature: (w: ScheduleWarning, featureId: string) => void;
  onMoveDeadline: () => void;
}

const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? '' : 's'}`;

function dayNumber(iso: string): number {
  const [y, m, d] = iso.split('-').map(Number);
  return Date.UTC(y, m - 1, d) / 86400000;
}

/** Where the plan ends versus the deadline: green up to the deadline, red beyond it. */
const DeadlineBar: React.FC<{ start?: string; deadline: string; finish: string }> = ({ start, deadline, finish }) => {
  const from = start ? dayNumber(start) : dayNumber(deadline) - 1;
  const total = Math.max(1, dayNumber(finish) - from);
  const dl = Math.min(100, Math.max(0, ((dayNumber(deadline) - from) / total) * 100));
  return (
    <div className="mt-3">
      <div className="relative h-2.5 rounded-full bg-rose-200 overflow-visible" role="img"
        aria-label={`The plan finishes ${fmtDay(finish)}, after the ${fmtDay(deadline)} deadline`}>
        <div className="absolute inset-y-0 left-0 rounded-l-full bg-emerald-400" style={{ width: `${dl}%` }} />
        <div className="absolute -top-1 -bottom-1 w-0.5 bg-slate-700" style={{ left: `${dl}%` }} />
      </div>
      <div className="relative mt-1 h-4 text-[11px] text-slate-500">
        <span className="absolute left-0">{start ? fmtShort(start) : ''}</span>
        <span className="absolute -translate-x-1/2 whitespace-nowrap font-medium text-slate-700" style={{ left: `${Math.min(88, Math.max(12, dl))}%` }}>
          Deadline {fmtShort(deadline)}
        </span>
        <span className="absolute right-0 text-rose-700 font-medium">{fmtShort(finish)}</span>
      </div>
    </div>
  );
};

const CAUSE: Record<string, { label: string; icon: React.ReactNode; tone: Tone; text: string }> = {
  CAPACITY: {
    label: 'Not enough people', icon: <Users className="w-3 h-3" />, tone: 'danger',
    text: 'The work in this phase is more than the team can do in the time it has.',
  },
  SEQUENCING: {
    label: 'Tasks wait on each other', icon: <Link2 className="w-3 h-3" />, tone: 'warn',
    text: 'The team is big enough in total, but tasks wait on each other or need the same role, so they cannot all run side by side.',
  },
};

/** The schedule summary at the top of the Tasks step: one verdict, one timeline, one row per phase that runs over. */
export const SchedulePanel: React.FC<Props> = ({ schedule, taskCount, totalDays, features, phases, onExtend, onMoveFeature, onMoveDeadline }) => {
  const [why, setWhy] = useState<string | null>(null);
  const warnings = schedule.warnings || [];
  const overloads = warnings.filter((w) => w.kind === 'PHASE_OVERLOAD');
  const late = warnings.find((w) => w.kind === 'PAST_DEADLINE');
  const lateDays = late?.overflow_days || 0;

  const tone: Tone = late ? 'danger' : overloads.length ? 'warn' : 'ok';
  const headline = late
    ? `${plural(lateDays, 'working day')} past the deadline`
    : overloads.length
      ? `${plural(overloads.length, 'phase')} run${overloads.length === 1 ? 's' : ''} over`
      : 'On schedule';
  const HeadIcon = tone === 'ok' ? CheckCircle2 : AlertTriangle;
  const maxOver = Math.max(1, ...overloads.map((w) => w.overflow_days));
  const causes = Array.from(new Set(overloads.map((w) => w.cause).filter(Boolean))) as string[];

  return (
    <section className={`p-4 rounded-xl border ${TONE[tone].border} ${TONE[tone].bg}`}>
      <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-3">
        <div className={`flex items-center gap-2 ${TONE[tone].text}`}>
          <HeadIcon className="w-5 h-5 shrink-0" />
          <div>
            <div className="text-base font-semibold leading-tight">{headline}</div>
            <div className="text-xs opacity-80">{schedule.finish ? `Plan finishes ${fmtDay(schedule.finish)}` : 'Not scheduled yet'}</div>
          </div>
        </div>
        <div className="flex items-center gap-6">
          {schedule.deadline && <Stat label="Deadline" value={fmtDay(schedule.deadline)} />}
          <Stat label="Tasks" value={taskCount} />
          <Stat label="Work" value={fmtDays(totalDays)} />
        </div>
      </div>

      {schedule.deadline && schedule.finish && late && (
        <DeadlineBar start={schedule.start} deadline={schedule.deadline} finish={schedule.finish} />
      )}

      {overloads.length > 0 && (
        <div className="mt-4 rounded-lg bg-white border border-slate-200 overflow-hidden">
          <div className="px-3 py-2 flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 bg-slate-50/60">
            <span className="text-xs font-semibold text-slate-700">Phases that run past their end</span>
            <span className="flex flex-wrap gap-1.5">
              {causes.map((c) => (
                <Chip key={c} tone={CAUSE[c].tone} icon={CAUSE[c].icon} title={CAUSE[c].text}>{CAUSE[c].label}</Chip>
              ))}
            </span>
          </div>
          <ul className="divide-y divide-slate-100">
            {overloads.map((w, i) => {
              const key = w.phase_id || String(i);
              const phaseFeatures = features.filter((f) => f.phase_id === w.phase_id);
              const lastPhase = phases[phases.length - 1]?.id === w.phase_id;
              const cause = w.cause ? CAUSE[w.cause] : null;
              const open = why === key;
              return (
                <li key={key} className="px-3 py-2.5">
                  <div className="grid grid-cols-[minmax(0,1fr)_auto] sm:grid-cols-[minmax(0,1.4fr)_minmax(6rem,1fr)_auto] items-center gap-x-4 gap-y-2">
                    <div className="min-w-0">
                      <div className="text-sm font-medium text-slate-900 truncate" title={w.phase}>{w.phase}</div>
                      {cause && <div className="mt-0.5"><Chip tone={cause.tone} icon={cause.icon}>{cause.label}</Chip></div>}
                    </div>
                    <div className="hidden sm:flex items-center gap-2">
                      <MeterBar value={w.overflow_days} max={maxOver} tone={cause?.tone === 'danger' ? 'danger' : 'warn'} label={`${w.overflow_days} working days over`} />
                      <span className="text-sm font-semibold tabular-nums text-amber-800 whitespace-nowrap">+{w.overflow_days}d</span>
                    </div>
                    <div className="flex flex-wrap items-center justify-end gap-1.5">
                      <span className="sm:hidden text-sm font-semibold tabular-nums text-amber-800">+{w.overflow_days}d</span>
                      <button type="button" onClick={() => onExtend(w)}
                        title={`Give ${w.phase} ${plural(w.overflow_days, 'more working day')}`}
                        className="px-2 py-1 rounded-md border border-slate-300 text-xs font-medium text-slate-800 hover:bg-slate-50">
                        Extend +{w.overflow_days}d
                      </button>
                      {!lastPhase && phaseFeatures.length > 1 && (
                        <select aria-label={`Push a feature from ${w.phase} to the next phase`} defaultValue=""
                          onChange={(e) => { if (e.target.value) { onMoveFeature(w, e.target.value); e.target.value = ''; } }}
                          className="px-2 py-1 rounded-md border border-slate-300 bg-white text-xs text-slate-700 max-w-[11rem]">
                          <option value="" disabled>Push to next phase…</option>
                          {phaseFeatures.map((f) => <option key={f.id} value={f.id}>{f.name} ({fmtDays(f.effort_days)})</option>)}
                        </select>
                      )}
                      <button type="button" aria-expanded={open} aria-label={`Why ${w.phase} runs over`}
                        onClick={() => setWhy(open ? null : key)}
                        className="p-1 rounded-md text-slate-400 hover:text-slate-700 hover:bg-slate-100">
                        {open ? <ChevronUp className="w-4 h-4" /> : <Info className="w-4 h-4" />}
                      </button>
                    </div>
                  </div>
                  {open && <p className="mt-2 text-xs text-slate-600 pl-0.5">{w.message}</p>}
                </li>
              );
            })}
          </ul>
        </div>
      )}

      {late && schedule.finish && (
        <div className="mt-3 flex flex-wrap items-center gap-2">
          <button type="button" onClick={onMoveDeadline}
            className="px-2.5 py-1.5 rounded-md border border-rose-300 bg-white text-xs font-medium text-rose-800 hover:bg-rose-50 flex items-center gap-1.5">
            <CalendarCheck className="w-3.5 h-3.5" /> Move deadline to {fmtDay(schedule.finish)}
          </button>
          <span className="text-xs text-slate-500">or shorten the plan by extending or moving work above.</span>
        </div>
      )}
    </section>
  );
};
