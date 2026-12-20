import React, { useCallback, useEffect, useState } from 'react';
import { api } from '../../services/api';
import { Project, Task, User } from '../../types';
import { FlowStage, ScopeFlow } from '../Requirements/ScopeFlow';
import { PlanMap, PlanMapData, PlanMapEmpty } from '../Planning/PlanMap';
import { fmtShort } from '../Planning/usePlan';

interface RequirementsViewProps {
  project: Project;
  users: User[];
  onCommitted: (created: number) => void;
  /** Board cards, so the map can show where each planned task stands. */
  boardTasks?: Task[];
  onOpenTask?: (taskId: string) => void;
}

const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? '' : 's'}`;

/** Loads everything the map draws: the plan, its tasks, the documents' text and any requirements. */
function usePlanMapData(projectId: string) {
  const [data, setData] = useState<PlanMapData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const load = useCallback(async () => {
    const scope = { project_id: projectId };
    setError(null);
    try {
      const [snapshot, tasks, docs, reqs] = await Promise.all([
        api.getPlan(scope).catch(() => null),
        api.listPlanTasks(scope).catch(() => []),
        api.listDocuments(scope).catch(() => []),
        api.listRequirements(scope).catch(() => ({ requirements: [] })),
      ]);
      const accepted = docs.filter((d) => d.status === 'ACCEPTED');
      const documents = (await Promise.all(accepted.map((d) => api.getDocument(d.id).catch(() => null))))
        .filter((d): d is NonNullable<typeof d> => Boolean(d));
      setData({ snapshot, tasks, documents, requirements: reqs.requirements || [] });
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }, [projectId]);
  useEffect(() => { setData(null); load(); }, [load]);
  return { data, error, reload: load };
}

/**
 * The Plan page. The map shows the whole plan at once (document -> features -> tasks -> phases) with a trace
 * for whatever is selected; the steps are where the plan is made and changed, and added to the board.
 */
export const RequirementsView: React.FC<RequirementsViewProps> = ({ project, users, onCommitted, boardTasks = [], onOpenTask }) => {
  const members = users
    .filter((u) => u.is_active !== false)
    .map((u) => ({ ref: u.id, name: u.name, role: u.role || 'FULLSTACK' }));

  const { data, error, reload } = usePlanMapData(project.id);
  const [view, setView] = useState<'map' | 'steps' | null>(null);
  const [entry, setEntry] = useState<{ stage?: FlowStage; n: number }>({ n: 0 });

  const snapshot = data?.snapshot;
  const features = (snapshot?.features || []).filter((f) => f.status === 'PROPOSED');
  const hasPlan = features.length > 0;
  // Open on the map when there is a plan to look at, on the steps when there isn't.
  useEffect(() => { if (data && view === null) setView(hasPlan ? 'map' : 'steps'); }, [data, hasPlan, view]);

  const openSteps = (s?: FlowStage) => { setEntry((e) => ({ stage: s, n: e.n + 1 })); setView('steps'); };
  const showMap = () => { reload(); setView('map'); };

  const plan = snapshot?.plan;
  const sched = plan?.schedule;
  const late = sched?.warnings?.find((w) => w.kind === 'PAST_DEADLINE');
  const taskCount = data?.tasks.length || 0;
  const onBoard = plan?.tasks_on_board || 0;
  const docNames = (data?.documents || []).map((d) => d.filename || 'Pasted text');

  const meta = !data ? 'Reading the plan…'
    : hasPlan
      ? `${docNames.length === 1 ? docNames[0] : plural(docNames.length, 'document')}, read into ${plural(features.length, 'feature')}, ${plural(taskCount, 'task')} and ${plural(snapshot?.phases.length || 0, 'phase')}. Select anything to trace where it came from and what it became.`
      : 'Add a PRD, spec or notes. WIPit reads them, plans phases and features, breaks them into tasks, schedules the work, and only adds it to the board when you say so.';

  return (
    <div className="flex-1 overflow-y-auto">
      <div className="w-full max-w-[1600px] mx-auto px-4 sm:px-7 pt-6 pb-8 flex flex-col">
        <header className="flex flex-wrap items-end gap-x-7 gap-y-3 pb-4">
          <h1 className="text-[48px] sm:text-[64px] font-black tracking-[-0.035em] leading-[0.9] text-ink">Plan</h1>
          <p className="text-[14px] leading-[1.45] text-slate-600 max-w-[440px]">{meta}</p>
          {sched?.finish && (
            <div className="ml-auto text-right">
              {late ? (
                <b className="block text-[24px] sm:text-[28px] font-black tracking-[-0.02em] text-alert leading-tight">
                  +{plural(late.overflow_days || 0, 'working day')}
                </b>
              ) : (
                <b className="block text-[24px] sm:text-[28px] font-black tracking-[-0.02em] text-stage-task-text leading-tight">On schedule</b>
              )}
              <span className="text-[13px] text-slate-600 tnum">
                Finishes {fmtShort(sched.finish)}{sched.deadline ? ` · deadline ${fmtShort(sched.deadline)}` : ''}
              </span>
            </div>
          )}
        </header>

        <div className="flex flex-wrap items-center gap-3 pb-4">
          <div role="tablist" aria-label="Plan view" className="relative inline-flex p-0.5 rounded-lg bg-slate-100 border border-rule">
            <span aria-hidden className="absolute top-0.5 bottom-0.5 w-[calc(50%-2px)] rounded-md bg-white shadow-xs transition-transform duration-300 ease-out"
              style={{ transform: view === 'steps' ? 'translateX(100%)' : 'translateX(0)' }} />
            {(['map', 'steps'] as const).map((v) => (
              <button key={v} type="button" role="tab" aria-selected={view === v}
                onClick={() => (v === 'map' ? showMap() : view !== 'steps' && openSteps())}
                className={`relative z-[1] w-24 h-8 text-[13px] font-bold transition-colors ${view === v ? 'text-ink' : 'text-slate-500 hover:text-ink'}`}>
                {v === 'map' ? 'Map' : 'Steps'}
              </button>
            ))}
          </div>
          <span className="text-[12.5px] text-slate-500">
            {view === 'steps' ? 'Make and change the plan, one step at a time.' : 'The whole plan on one page.'}
          </span>
          {hasPlan && taskCount > 0 && (
            onBoard > 0 ? (
              <span className="ml-auto text-[12.5px] text-slate-600 tnum">
                <span className="inline-block w-1.5 h-1.5 rounded-full bg-stage-task mr-1.5 align-middle" />
                {plural(onBoard, 'task')} on the board
              </span>
            ) : (
              <button type="button" onClick={() => openSteps('TASKS')}
                className="ml-auto h-9 px-3.5 rounded-lg shiny-btn text-white text-[13.5px] font-bold shadow-purple-sm hover:shadow-purple-md">
                Review and add {plural(taskCount, 'task')} to the board
              </button>
            )
          )}
        </div>

        {error && <p role="alert" className="text-[13px] text-rose-700 pb-3">The plan couldn't be loaded: {error}</p>}

        {view === 'map' && data && (hasPlan
          ? <div key="map" className="animate-rise"><PlanMap data={data} boardTasks={boardTasks} onOpenTask={onOpenTask} /></div>
          : <PlanMapEmpty onStart={() => openSteps('DOCUMENTS')} />)}
        {view === null && (
          <div className="grid grid-cols-4 gap-6 pt-2" aria-busy="true" aria-label="Loading the plan">
            {[0, 1, 2, 3].map((i) => (
              <div key={i} className="space-y-3"><div className="skeleton h-1.5" /><div className="skeleton h-16" /><div className="skeleton h-16" /><div className="skeleton h-16" /></div>
            ))}
          </div>
        )}
        {view === 'steps' && (
          <div key={`steps-${entry.n}`} className="w-full animate-rise">
            <ScopeFlow
              scope={{ project_id: project.id }}
              ensureScope={async () => ({ project_id: project.id })}
              members={members}
              initialStage={entry.stage}
              onCommitted={(n) => { reload(); onCommitted(n); }}
            />
          </div>
        )}
      </div>
    </div>
  );
};
