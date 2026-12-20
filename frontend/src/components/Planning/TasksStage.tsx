import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle, ArrowLeft, ChevronDown, Link2, ListChecks, ChevronUp, Plus, RotateCcw, Rocket, Trash2,
} from 'lucide-react';
import { api } from '../../services/api';
import { PlanFeatureItem, PlanReadiness, PlanTaskItem, ScheduleWarning, WorkScope } from '../../types';
import { AssignableMember, PlanState, fmtDays, fmtRange, fmtShort } from './usePlan';
import { ErrorNotice, RunningNotice } from './StepStatus';
import { RerunPanel } from './RerunPanel';
import { SchedulePanel } from './SchedulePanel';
import { Avatar, Chip } from '../Common/ui';
import { roleFits } from './roleFit';

const PRIORITY_CHIP: Record<string, { label: string; tone: 'danger' | 'warn' }> = {
  CRITICAL: { label: 'Critical', tone: 'danger' },
  HIGH: { label: 'High', tone: 'warn' },
};

interface Props {
  scope: WorkScope;
  plan: PlanState;
  members: AssignableMember[];
  onBack: () => void;
  /** Project scope only: put the planned tasks on the board. */
  onCommitted?: (created: number) => void;
  onReadinessChange?: (r: PlanReadiness) => void;
}

const ESTIMATES = [0.5, 1, 2, 3];
const ROLE_LABEL: Record<string, string> = {
  FRONTEND: 'Frontend', BACKEND: 'Backend', FULLSTACK: 'Full-stack', DEVOPS: 'DevOps', QA: 'Testing', DESIGN: 'Design', PM: 'PM',
};

/** Step 4: tasks for every feature, scheduled day by day, with overload warnings that can be fixed in one click. */
export const TasksStage: React.FC<Props> = ({ scope, plan, members, onBack, onCommitted, onReadinessChange }) => {
  const snap = plan.snapshot;
  const phases = snap?.phases || [];
  const features = (snap?.features || []).filter((f) => f.status === 'PROPOSED');
  const schedule = snap?.plan?.schedule || {};
  const [tasks, setTasks] = useState<PlanTaskItem[]>([]);
  const [readiness, setReadiness] = useState<PlanReadiness | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  const [adding, setAdding] = useState<string | null>(null);
  const [newTitle, setNewTitle] = useState('');
  const [committing, setCommitting] = useState(false);
  const [compact, setCompact] = useState<boolean>(() => {
    try { return localStorage.getItem('wipit.tasks.compact') === '1'; } catch { return false; }
  });
  const setDensity = (v: boolean) => {
    setCompact(v);
    try { localStorage.setItem('wipit.tasks.compact', v ? '1' : '0'); } catch { /* storage unavailable: the choice just won't persist */ }
  };

  const loadTasks = useCallback(async () => {
    const [t, r] = await Promise.all([api.listPlanTasks(scope), api.getPlanReadiness(scope)]);
    setTasks(t);
    setReadiness(r);
    onReadinessChange?.(r);
  }, [scope, onReadinessChange]);

  useEffect(() => { loadTasks().catch((e) => plan.setError(String(e))); }, [loadTasks, snap]); // eslint-disable-line react-hooks/exhaustive-deps

  const act = async (fn: () => Promise<unknown>) => {
    try {
      await fn();
      await plan.reload();
    } catch (e) {
      plan.setError(e instanceof Error ? e.message : String(e));
    }
  };
  const [rerunOpen, setRerunOpen] = useState(false);
  const generate = (ids?: string[], guidance?: string) => {
    setRerunOpen(false);
    plan.start('tasks', () => api.startGenerateTasks(scope, ids, guidance));
  };

  const byFeature = useMemo(() => {
    const m: Record<string, PlanTaskItem[]> = {};
    for (const t of tasks) if (t.feature_id) (m[t.feature_id] ||= []).push(t);
    Object.values(m).forEach((list) => list.sort((a, b) => (a.planned_start || '').localeCompare(b.planned_start || '')));
    return m;
  }, [tasks]);
  const totalDays = tasks.reduce((s, t) => s + (t.estimate_days || 0), 0);
  const titleById = useMemo(() => Object.fromEntries(tasks.map((t) => [t.id, t.title])), [tasks]);
  const roleByRef = useMemo(() => Object.fromEntries(members.map((m) => [m.ref, m.role])), [members]);

  const fixWarning = (w: ScheduleWarning, fix: 'extend' | 'deadline' | string) => {
    if (fix === 'extend' && w.phase_id) {
      const p = phases.find((x) => x.id === w.phase_id);
      const current = schedule.phases?.find((x) => x.id === w.phase_id)?.duration_days || p?.duration_days || 0;
      return act(() => api.updatePhase(w.phase_id!, { duration_days: current + w.overflow_days }));
    }
    if (fix === 'deadline' && schedule.finish) {
      return act(() => api.updateTimeline(scope, { deadline: schedule.finish }));
    }
    return act(() => api.updateFeature(fix, { phase_id: nextPhaseOf(w.phase_id) }));
  };
  const nextPhaseOf = (phaseId?: string) => {
    const i = phases.findIndex((p) => p.id === phaseId);
    return phases[Math.min(phases.length - 1, i + 1)]?.id;
  };

  const commit = async () => {
    if (!scope.project_id) return;
    setCommitting(true);
    try {
      const res = await api.commitPlan(scope.project_id);
      onCommitted?.(res.created_tasks);
      await plan.reload();
    } catch (e) {
      plan.setError(e instanceof Error ? e.message : String(e));
    } finally {
      setCommitting(false);
    }
  };

  const anyTasks = tasks.length > 0;
  const pending = tasks.filter((t) => t.status === 'PROPOSED').length;

  return (
    <div className="flex flex-col gap-4">
      <div>
        <h2 className="font-display text-lg font-semibold text-slate-900">Tasks and schedule</h2>
        <p className="text-sm text-slate-600 mt-1">
          Every feature is broken into tasks of half a day to three days, then placed on the calendar around who is free and
          what has to come first. Change an estimate or an owner and the schedule updates.
        </p>
      </div>

      {plan.error && <ErrorNotice message={plan.error} onDismiss={() => plan.setError(null)} />}
      {plan.running === 'tasks' && (
        <RunningNotice
          label="Breaking features into tasks"
          hint={`${features.length} features. Larger plans take a few minutes.`}
          startedAt={plan.startedAt}
          onPause={plan.pause}
        />
      )}

      {!anyTasks && plan.running !== 'tasks' && (
        <div className="p-6 rounded-xl border border-dashed border-slate-300 bg-white text-center">
          <p className="text-sm text-slate-600">{features.length} features are ready to break down.</p>
          <button type="button" onClick={() => generate()} disabled={!features.length}
            className="mt-3 px-4 py-2 rounded-lg bg-purple-600 hover:bg-purple-700 text-white text-sm font-medium disabled:opacity-40">
            Break into tasks
          </button>
        </div>
      )}

      {anyTasks && (
        <SchedulePanel
          schedule={schedule} taskCount={tasks.length} totalDays={totalDays} features={features} phases={phases}
          onExtend={(w) => fixWarning(w, 'extend')}
          onMoveFeature={(w, featureId) => fixWarning(w, featureId)}
          onMoveDeadline={() => fixWarning({ kind: 'PAST_DEADLINE', overflow_days: 0, message: '' }, 'deadline')}
        />
      )}

      {anyTasks && (
        <div className="flex items-center justify-between gap-2">
          <h3 className="text-sm font-semibold text-slate-900">Tasks by phase</h3>
          <div className="inline-flex rounded-lg border border-slate-300 bg-white p-0.5 text-xs" role="group" aria-label="Row density">
            {([['Comfortable', false], ['Compact', true]] as const).map(([label, value]) => (
              <button key={label} type="button" aria-pressed={compact === value} onClick={() => setDensity(value)}
                className={`px-2.5 py-1 rounded-md font-medium ${compact === value ? 'bg-slate-900 text-white' : 'text-slate-600 hover:bg-slate-100'}`}>
                {label}
              </button>
            ))}
          </div>
        </div>
      )}

      {anyTasks && phases.map((p) => {
        const phaseFeatures = features.filter((f) => f.phase_id === p.id);
        if (!phaseFeatures.length) return null;
        const window = schedule.phases?.find((x) => x.id === p.id);
        return (
          <section key={p.id} className="flex flex-col gap-2">
            <header className="flex items-baseline justify-between gap-2 border-b border-slate-200 pb-1.5">
              <h3 className="text-sm font-semibold text-slate-900">{p.name}</h3>
              <span className="text-xs text-slate-500">
                {window ? `${fmtShort(window.start)} – ${fmtShort(window.end)} · ${window.duration_days} working days` : ''}
                {window && window.overflow_days > 0 && <span className="text-amber-700"> · {window.overflow_days} over</span>}
              </span>
            </header>
            {phaseFeatures.map((f) => (
              <FeatureTasks key={f.id} feature={f} tasks={byFeature[f.id] || []} members={members} open={open}
                compact={compact} titleById={titleById} roleByRef={roleByRef}
                setOpen={setOpen} running={!!plan.running}
                onRetry={() => generate([f.id])}
                adding={adding === f.id} newTitle={newTitle} setNewTitle={setNewTitle}
                onStartAdd={() => { setAdding(f.id); setNewTitle(''); }} onCancelAdd={() => setAdding(null)}
                onAdd={() => act(async () => { await api.addPlanTask(scope, { feature_id: f.id, title: newTitle.trim() }); setAdding(null); })}
                onChange={(id, changes) => act(() => api.updateProposal(id, changes))} />
            ))}
          </section>
        );
      })}

      {readiness && !readiness.ready && anyTasks && (
        <div className="p-3 rounded-xl border border-slate-200 bg-white text-xs text-slate-600">
          <span className="font-medium text-slate-800">Before launching:</span> {readiness.reasons.join('; ')}.
        </div>
      )}

      {rerunOpen && !plan.running && (
        <RerunPanel
          title="Break features into tasks again"
          replaces="This replaces the tasks WIPit wrote. Tasks you added yourself stay."
          suggestions={['Make tasks smaller', 'Add testing tasks for each feature', 'Write steps a junior developer can follow']}
          confirmLabel="Break down again"
          onRun={(g) => generate(undefined, g)}
          onCancel={() => setRerunOpen(false)}
        />
      )}

      <div className="flex items-center justify-between pt-2">
        <button type="button" onClick={onBack} className="px-3 py-2 rounded-lg border border-slate-300 bg-white text-sm text-slate-700 hover:bg-slate-50 flex items-center gap-1.5">
          <ArrowLeft className="w-4 h-4" /> Back
        </button>
        <div className="flex items-center gap-2">
          {anyTasks && pending === tasks.length && (
            <button type="button" onClick={() => setRerunOpen(true)} disabled={!!plan.running || rerunOpen}
              title="Breaking down again replaces the tasks WIPit wrote (yours stay)"
              className="px-3 py-2 rounded-lg border border-slate-300 bg-white text-sm text-slate-700 hover:bg-slate-50 flex items-center gap-1.5 disabled:opacity-50">
              <RotateCcw className="w-4 h-4" /> Break down again
            </button>
          )}
          {scope.project_id && onCommitted && pending > 0 && (
            <button type="button" onClick={commit} disabled={!readiness?.ready || committing}
              className="px-4 py-2 rounded-lg bg-purple-600 hover:bg-purple-700 text-white text-sm font-medium flex items-center gap-1.5 disabled:opacity-40">
              <Rocket className="w-4 h-4" /> Add {pending} tasks to the board
            </button>
          )}
          {scope.draft_id && readiness?.ready && (
            <span className="text-sm text-emerald-700 font-medium">Plan ready. Continue below to launch.</span>
          )}
        </div>
      </div>
    </div>
  );
};

interface FeatureTasksProps {
  feature: PlanFeatureItem;
  tasks: PlanTaskItem[];
  members: AssignableMember[];
  compact: boolean;
  titleById: Record<string, string>;
  roleByRef: Record<string, string>;
  open: string | null;
  setOpen: (id: string | null) => void;
  running: boolean;
  onRetry: () => void;
  adding: boolean;
  newTitle: string;
  setNewTitle: (v: string) => void;
  onStartAdd: () => void;
  onCancelAdd: () => void;
  onAdd: () => void;
  onChange: (id: string, changes: Record<string, unknown>) => void;
}

const FeatureTasks: React.FC<FeatureTasksProps> = ({
  feature: f, tasks, members, compact, titleById, roleByRef, open, setOpen, running, onRetry, adding, newTitle, setNewTitle, onStartAdd, onCancelAdd, onAdd, onChange,
}) => {
  const days = tasks.reduce((s, t) => s + (t.estimate_days || 0), 0);
  const owners = Array.from(new Map(tasks.filter((t) => t.assignee_name).map((t) => [t.assignee_ref || t.assignee_name, t.assignee_name as string])).values());
  const unowned = tasks.filter((t) => !t.assignee_name).length;
  const rowPad = compact ? 'py-1' : 'py-2.5';
  return (
    <div className="rounded-xl border border-slate-200 bg-white">
      <div className="px-3 py-2.5 flex items-center justify-between gap-2 border-b border-slate-100">
        <div className="min-w-0 flex flex-wrap items-center gap-x-2 gap-y-1">
          <span className="text-sm font-medium text-slate-900">{f.name}</span>
          {f.priority === 'MUST' && <Chip tone="danger" title="Must have">Must</Chip>}
          <Chip>{tasks.length} {tasks.length === 1 ? 'task' : 'tasks'}</Chip>
          <Chip>{fmtDays(days)}</Chip>
          {owners.length > 0 && (
            <span className="flex items-center -space-x-1" aria-label={`Owners: ${owners.join(', ')}`}>
              {owners.slice(0, 4).map((n) => <span key={n} className="ring-2 ring-white rounded-full"><Avatar name={n} /></span>)}
              {owners.length > 4 && <span className="pl-2 text-[11px] text-slate-500">+{owners.length - 4}</span>}
            </span>
          )}
          {unowned > 0 && tasks.length > 0 && <span className="text-[11px] text-slate-400">{unowned} unassigned</span>}
        </div>
        <button type="button" onClick={onStartAdd} className="text-xs text-slate-600 hover:text-slate-900 flex items-center gap-1 shrink-0">
          <Plus className="w-3.5 h-3.5" /> Add task
        </button>
      </div>

      {f.task_status === 'FAILED' && (
        <div className="m-3 p-2.5 rounded-lg border border-rose-200 bg-rose-50 text-xs text-rose-800 flex items-start gap-2">
          <AlertTriangle className="w-3.5 h-3.5 mt-0.5 shrink-0" />
          <div className="flex-1">
            <div className="font-medium">WIPit couldn't break this feature down.</div>
            <div>{f.task_error}</div>
          </div>
          <button type="button" onClick={onRetry} disabled={running} className="px-2 py-1 rounded-md bg-white border border-rose-300 font-medium disabled:opacity-50">Retry</button>
        </div>
      )}

      <ul className="divide-y divide-slate-100">
        {tasks.map((t) => {
          const expanded = open === t.id;
          const waitsOn = (t.depends_on || []).map((id) => titleById[id]).filter(Boolean);
          const prio = PRIORITY_CHIP[t.priority];
          const ownerRole = t.assignee_ref ? roleByRef[t.assignee_ref] : undefined;
          const mismatch = !!t.assignee_ref && !!ownerRole && !roleFits(ownerRole, t.target_role);
          return (
            <li key={t.id} className={`px-3 ${rowPad}`}>
              <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5">
                <button type="button" onClick={() => setOpen(expanded ? null : t.id)} aria-expanded={expanded}
                  className="flex-1 min-w-[12rem] text-left text-sm text-slate-800 flex items-start gap-1.5">
                  {expanded ? <ChevronUp className="w-4 h-4 mt-0.5 text-slate-400 shrink-0" /> : <ChevronDown className="w-4 h-4 mt-0.5 text-slate-400 shrink-0" />}
                  <span className="min-w-0">
                    {t.title}
                    {t.issues.length > 0 && <AlertTriangle className="inline w-3.5 h-3.5 ml-1 text-amber-500" aria-label="Has notes" />}
                    {!compact && (
                      <span className="mt-1 flex flex-wrap items-center gap-1">
                        <Chip>{ROLE_LABEL[t.target_role] || t.target_role}</Chip>
                        {prio && <Chip tone={prio.tone}>{prio.label}</Chip>}
                        {waitsOn.length > 0 && (
                          <Chip tone="info" icon={<Link2 className="w-3 h-3" />} title={`Waits for: ${waitsOn.join('; ')}`}>
                            Waits on {waitsOn.length}
                          </Chip>
                        )}
                        {t.acceptance_criteria.length > 0 && (
                          <Chip icon={<ListChecks className="w-3 h-3" />} title="Acceptance criteria">{t.acceptance_criteria.length}</Chip>
                        )}
                        {mismatch && (
                          <Chip tone="warn" icon={<AlertTriangle className="w-3 h-3" />}
                            title={`This is ${ROLE_LABEL[t.target_role] || t.target_role} work, and ${t.assignee_name} is ${ROLE_LABEL[ownerRole!] || ownerRole}.`}>
                            Role mismatch
                          </Chip>
                        )}
                      </span>
                    )}
                  </span>
                </button>
                <span className="text-xs text-slate-500 w-40 shrink-0">{fmtRange(t.planned_start, t.planned_end)}</span>
                {t.status === 'COMMITTED' ? (
                  <span className="text-xs text-slate-500 flex items-center gap-3">
                    <span>{fmtDays(t.estimate_days)}</span>
                    <span className="max-w-[10rem] truncate flex items-center gap-1.5"><Avatar name={t.assignee_name} />{t.assignee_name || 'Unassigned'}</span>
                    <span className="px-1.5 py-0.5 rounded bg-slate-100 text-slate-600">On the board</span>
                  </span>
                ) : (<>
                <select aria-label="Estimate" value={t.estimate_days ?? 1} onChange={(e) => onChange(t.id, { estimate_days: Number(e.target.value) })}
                  className="px-1.5 py-1 rounded-md border border-slate-300 text-xs">
                  {ESTIMATES.map((d) => <option key={d} value={d}>{fmtDays(d)}</option>)}
                </select>
                <Avatar name={t.assignee_name} />
                <select aria-label="Owner" value={t.assignee_ref || ''}
                  onChange={(e) => {
                    const m = members.find((x) => x.ref === e.target.value);
                    onChange(t.id, m ? { assignee_ref: m.ref, assignee_name: m.name } : { clear_assignee: true });
                  }}
                  className="px-1.5 py-1 rounded-md border border-slate-300 text-xs max-w-[10rem]">
                  <option value="">Anyone free</option>
                  {members.map((m) => <option key={m.ref} value={m.ref}>{m.name}</option>)}
                </select>
                <button type="button" aria-label={`Remove ${t.title}`} title="Remove"
                  onClick={() => onChange(t.id, { status: 'REJECTED' })}
                  className="p-1 rounded text-slate-400 hover:text-rose-600 hover:bg-rose-50">
                  <Trash2 className="w-3.5 h-3.5" />
                </button>
                </>)}
              </div>
              {expanded && (
                <div className="mt-2 ml-5 grid sm:grid-cols-2 gap-3 text-xs text-slate-700">
                  <div className="sm:col-span-2 text-slate-600">
                    {t.description}
                    <span className="ml-2 text-slate-400">{ROLE_LABEL[t.target_role] || t.target_role}</span>
                  </div>
                  {t.steps.length > 0 && (
                    <div>
                      <div className="font-medium text-slate-800 mb-1">Steps</div>
                      <ol className="list-decimal pl-4 flex flex-col gap-0.5">{t.steps.map((s, i) => <li key={i}>{s}</li>)}</ol>
                    </div>
                  )}
                  {t.acceptance_criteria.length > 0 && (
                    <div>
                      <div className="font-medium text-slate-800 mb-1">Done when</div>
                      <ul className="list-disc pl-4 flex flex-col gap-0.5">{t.acceptance_criteria.map((c, i) => <li key={i}>{c}</li>)}</ul>
                    </div>
                  )}
                  {t.issues.length > 0 && (
                    <div className="sm:col-span-2 text-amber-800">Notes: {t.issues.join('; ')}.</div>
                  )}
                </div>
              )}
            </li>
          );
        })}
        {!tasks.length && f.task_status !== 'FAILED' && (
          <li className="px-3 py-3 text-xs text-slate-500">No tasks yet.</li>
        )}
      </ul>

      {adding && (
        <div className="px-3 py-2 border-t border-slate-100 flex gap-2">
          <input autoFocus value={newTitle} onChange={(e) => setNewTitle(e.target.value)} placeholder="What needs doing?"
            onKeyDown={(e) => { if (e.key === 'Enter' && newTitle.trim().length >= 3) onAdd(); if (e.key === 'Escape') onCancelAdd(); }}
            aria-label="New task title" className="flex-1 px-2.5 py-1.5 rounded-md border border-slate-300 text-sm" />
          <button type="button" onClick={onCancelAdd} className="px-2 text-xs text-slate-600">Cancel</button>
          <button type="button" onClick={onAdd} disabled={newTitle.trim().length < 3} className="px-3 py-1.5 rounded-md bg-purple-600 text-white text-xs font-medium disabled:opacity-40">Add</button>
        </div>
      )}
    </div>
  );
};
