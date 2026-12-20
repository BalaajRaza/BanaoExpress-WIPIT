import React, { useCallback, useEffect, useState } from 'react';
import { api, DocumentAIStatus } from '../../services/api';
import { AIReadingNotice } from './AIReadingNotice';
import { CalendarRange, FileSearch, FileText, LayoutGrid, ListChecks, RotateCw } from 'lucide-react';
import { PlanReadiness, WorkScope } from '../../types';
import { DocumentsStage } from './DocumentsStage';
import { UnderstandStage } from '../Planning/UnderstandStage';
import { TimelineStage } from '../Planning/TimelineStage';
import { FeaturesStage } from '../Planning/FeaturesStage';
import { TasksStage } from '../Planning/TasksStage';
import { AssignableMember, usePlan } from '../Planning/usePlan';
import { PlanHistory } from '../Planning/PlanHistory';

export type { AssignableMember };
export type FlowStage = 'DOCUMENTS' | 'UNDERSTAND' | 'TIMELINE' | 'FEATURES' | 'TASKS';

interface ScopeFlowProps {
  scope: WorkScope | null;
  ensureScope: () => Promise<WorkScope>;
  members: AssignableMember[];
  initialStage?: FlowStage | string;
  onStageChange?: (stage: FlowStage) => void;
  onReadinessChange?: (readiness: PlanReadiness) => void;
  onCommitted?: (created: number) => void;
  onDescribeInstead?: () => void;
  /** Onboarding: jump to the Team step (the plan is kept). */
  onEditTeam?: () => void;
}

const STAGES: Array<{ id: FlowStage; label: string; icon: React.ElementType; hint: string }> = [
  { id: 'DOCUMENTS', label: 'Documents', icon: FileText, hint: 'Add your PRD or spec' },
  { id: 'UNDERSTAND', label: 'Understand', icon: FileSearch, hint: 'Check the summary' },
  { id: 'TIMELINE', label: 'Timeline', icon: CalendarRange, hint: 'Deadline and phases' },
  { id: 'FEATURES', label: 'Features', icon: LayoutGrid, hint: 'What gets built when' },
  { id: 'TASKS', label: 'Tasks', icon: ListChecks, hint: 'Tasks and schedule' },
];
const VALID = new Set(STAGES.map((s) => s.id));
/** Each step wears the colour of what it produces (the same colours as the plan map). */
const STAGE_BAND: Record<FlowStage, string> = {
  DOCUMENTS: 'bg-stage-doc', UNDERSTAND: 'bg-stage-req', TIMELINE: 'bg-stage-phase', FEATURES: 'bg-stage-feat', TASKS: 'bg-stage-task',
};

/** Documents -> Understand -> Timeline -> Features -> Tasks, for an onboarding draft or an existing project. */
export const ScopeFlow: React.FC<ScopeFlowProps> = ({
  scope, ensureScope, members, initialStage, onStageChange, onReadinessChange, onCommitted, onDescribeInstead, onEditTeam: _onEditTeam,
}) => {
  const start = initialStage && VALID.has(initialStage as FlowStage) ? (initialStage as FlowStage) : undefined;
  const [stage, setStage] = useState<FlowStage>(start || 'DOCUMENTS');
  const [docsReady, setDocsReady] = useState(false);
  const [ai, setAi] = useState<DocumentAIStatus | null>(null);
  const plan = usePlan(scope);
  const go = (s: FlowStage) => { setStage(s); onStageChange?.(s); };

  const info = plan.snapshot?.plan;
  const hasBrief = !!info?.brief && 'summary' in info.brief;
  const featureCount = (plan.snapshot?.features || []).filter((f) => f.status === 'PROPOSED').length;
  const reachable: Record<FlowStage, boolean> = {
    DOCUMENTS: true,
    UNDERSTAND: docsReady || hasBrief || plan.running === 'understand',
    TIMELINE: hasBrief,
    FEATURES: !!info?.timeline_confirmed || featureCount > 0 || plan.running === 'features',
    TASKS: featureCount > 0 || plan.running === 'tasks',
  };

  const refreshDocs = useCallback(async () => {
    if (!scope) return;
    try {
      const st = await api.getUnderstandingStatus(scope);
      setDocsReady(st.documents_ready > 0);
      setAi(st.ai ?? null);
    } catch {
      /* keep */
    }
  }, [scope]);

  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => { refreshDocs(); }, [scope?.project_id, scope?.draft_id, stage]);

  // Arriving without a remembered stage: open where the work is.
  const [picked, setPicked] = useState(!!start);
  useEffect(() => {
    if (picked || !plan.snapshot) return;
    const snap = plan.snapshot;
    const jobs = snap.active_jobs || { understand: null, features: null, tasks: null };
    const feats = snap.features.filter((f) => f.status === 'PROPOSED').length;
    const best: FlowStage = jobs.tasks || snap.features.some((f) => f.task_count > 0) ? 'TASKS'
      : jobs.features || feats ? 'FEATURES'
      : snap.plan?.brief_status === 'CONFIRMED' ? 'TIMELINE'
      : jobs.understand || snap.plan?.brief_status === 'PROPOSED' ? 'UNDERSTAND' : 'DOCUMENTS';
    setStage(best);
    setPicked(true);
  }, [plan.snapshot, picked]);

  // Until the saved plan has loaded, don't show the Documents step: on a slow connection it looked as if the plan
  // was gone. If it can't be loaded, say so instead of silently starting over.
  const loading = !!scope && !picked && !plan.error;
  const loadFailed = !!scope && !picked && !plan.snapshot && !!plan.error;
  if (loading || loadFailed) {
    return (
      <div className="p-8 rounded-xl border border-rule bg-white text-center" role="status">
        {loading ? (
          <div className="space-y-3 text-left" aria-label="Opening your plan">
            <div className="grid grid-cols-5 gap-3">{[0, 1, 2, 3, 4].map((i) => <div key={i} className="skeleton h-8" />)}</div>
            <div className="skeleton h-32" />
          </div>
        ) : (
          <>
            <p className="text-sm text-slate-800 font-medium">Your plan couldn't be loaded.</p>
            <p className="text-xs text-slate-500 mt-1">{plan.error}</p>
            <button type="button" onClick={() => { plan.setError(null); plan.reload().catch((e) => plan.setError(String(e))); }}
              className="mt-3 px-3.5 py-2 rounded-lg bg-purple-600 hover:bg-purple-700 text-white text-sm font-medium inline-flex items-center gap-1.5">
              <RotateCw className="w-4 h-4" /> Try again
            </button>
          </>
        )}
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-4">
      {scope && <PlanHistory scope={scope} snapshot={plan.snapshot} onOpen={(s) => reachable[s] && go(s)} />}

      <ol className="grid grid-cols-5 gap-x-3" aria-label="Plan steps">
        {STAGES.map((s, i) => {
          const Icon = s.icon;
          const active = s.id === stage;
          const canOpen = active || reachable[s.id];
          return (
            <li key={s.id}>
              <button
                type="button"
                onClick={() => canOpen && scope && go(s.id)}
                disabled={!canOpen || !scope}
                aria-current={active ? 'step' : undefined}
                className="group w-full h-full text-left disabled:cursor-not-allowed"
              >
                <span className={`block rounded-full transition-all duration-300 ${STAGE_BAND[s.id]} ${
                  active ? 'h-1.5' : reachable[s.id] ? 'h-1 opacity-60 group-hover:opacity-100' : 'h-1 opacity-20'}`} />
                <span className={`mt-2 flex items-center gap-1.5 text-[13px] ${
                  active ? 'font-extrabold text-ink' : reachable[s.id] ? 'font-semibold text-slate-700 group-hover:text-ink' : 'font-medium text-slate-400'}`}>
                  <span className="mono text-[11px] font-normal text-slate-500">{i + 1}</span>
                  <Icon className="w-3.5 h-3.5 shrink-0 hidden sm:block" />
                  <span className="truncate">{s.label}</span>
                </span>
                <span className="hidden md:block text-[11.5px] text-slate-500 truncate">{s.hint}</span>
              </button>
            </li>
          );
        })}
      </ol>

      {scope && (
        <AIReadingNotice scope={scope} ai={ai} onChanged={refreshDocs} />
      )}

      {stage === 'DOCUMENTS' && (
        <DocumentsStage scope={scope} ensureScope={ensureScope} onContinue={() => go('UNDERSTAND')} onDescribeInstead={onDescribeInstead} />
      )}
      {stage === 'UNDERSTAND' && scope && (
        <UnderstandStage scope={scope} plan={plan} onBack={() => go('DOCUMENTS')} onContinue={() => go('TIMELINE')} />
      )}
      {stage === 'TIMELINE' && scope && (
        <TimelineStage scope={scope} plan={plan} onBack={() => go('UNDERSTAND')} onContinue={() => go('FEATURES')} />
      )}
      {stage === 'FEATURES' && scope && (
        <FeaturesStage scope={scope} plan={plan} onBack={() => go('TIMELINE')} onContinue={() => go('TASKS')} />
      )}
      {stage === 'TASKS' && scope && (
        <TasksStage scope={scope} plan={plan} members={members} onBack={() => go('FEATURES')}
          onCommitted={onCommitted} onReadinessChange={onReadinessChange} />
      )}
    </div>
  );
};
