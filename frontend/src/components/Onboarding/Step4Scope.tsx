import React from 'react';
import { Clock, FileStack, PenLine } from 'lucide-react';
import { PlanReadiness, OnboardingRosterMember, OnboardingTaskItem, WorkScope } from '../../types';
import { ScopeFlow, FlowStage } from '../Requirements/ScopeFlow';
import { Step4Backlog } from './Step4Backlog';

// LATER: launch without a scope and add documents from the project's Requirements page (the default:
// reading a document takes minutes, which is better spent in the dashboard than inside this wizard).
export type ScopeMode = 'LATER' | 'DOCUMENTS' | 'DESCRIBE';

interface Step4ScopeProps {
  mode: ScopeMode;
  onModeChange: (mode: ScopeMode) => void;
  draftId: string | null;
  ensureDraft: () => Promise<string>;
  roster: OnboardingRosterMember[];
  archetype: any;
  tasks: OnboardingTaskItem[];
  onTasksChange: (tasks: OnboardingTaskItem[]) => void;
  onReadinessChange: (readiness: PlanReadiness) => void;
  stage?: FlowStage;
  onStageChange?: (stage: FlowStage) => void;
  error?: string | null;
  onEditTeam?: () => void;
}

/** Step 4: Documents -> Understand -> Timeline -> Features -> Tasks, or a short description / manual tasks. */
export const Step4Scope: React.FC<Step4ScopeProps> = ({
  mode, onModeChange, draftId, ensureDraft, roster, archetype, tasks, onTasksChange, onReadinessChange, stage,
  onStageChange, error, onEditTeam,
}) => {
  const scope: WorkScope | null = draftId ? { draft_id: draftId } : null;
  const members = roster.map((m) => ({ ref: m.email.toLowerCase(), name: m.name, role: m.role }));

  return (
    <div className="space-y-5 max-w-4xl mx-auto">
      <div>
        <h2 className="text-xl font-semibold text-slate-900 tracking-tight">What are we building?</h2>
        <p className="text-sm text-slate-500 mt-1">
          Add your product document. WIPit reads it, asks how much time you have, splits the work into phases and
          features, and schedules every task day by day.
        </p>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-3 gap-2" role="radiogroup" aria-label="How to define the scope">
        {([
          ['LATER', Clock, 'Skip for now (recommended)', 'Launch now and add your PRD from the Plan page'],
          ['DOCUMENTS', FileStack, 'From documents now', 'PRD, spec or notes: planned and scheduled for you'],
          ['DESCRIBE', PenLine, 'Describe it or add tasks yourself', 'A few sentences, or your own task list'],
        ] as const).map(([id, Icon, title, hint]) => (
          <button key={id} type="button" role="radio" aria-checked={mode === id} onClick={() => onModeChange(id)}
            className={`p-3 rounded-xl border text-left ${mode === id ? 'border-purple-600 bg-purple-50/50' : 'border-slate-200 hover:bg-slate-50'}`}>
            <span className="flex items-center gap-2 text-xs font-semibold text-slate-900"><Icon className="w-4 h-4 text-purple-600" /> {title}</span>
            <span className="text-[11px] text-slate-500">{hint}</span>
          </button>
        ))}
      </div>

      {error && <div className="p-3 bg-red-50 border border-red-200 text-red-700 text-xs rounded-xl">{error}</div>}

      {mode === 'LATER' ? (
        <div className="p-4 rounded-2xl border border-slate-200 bg-slate-50/60 text-xs text-slate-600 space-y-1.5">
          <p className="font-semibold text-slate-800">Your project opens on its Requirements page after launch.</p>
          <p>
            Upload a PRD, spec or notes there. Reading a document can take a few minutes; you can leave the page and
            come back, and nothing reaches the board until you approve the planned tasks.
          </p>
        </div>
      ) : mode === 'DOCUMENTS' ? (
        <ScopeFlow
          scope={scope}
          ensureScope={async () => ({ draft_id: await ensureDraft() })}
          members={members}
          initialStage={stage}
          onStageChange={onStageChange}
          onReadinessChange={onReadinessChange}
          onDescribeInstead={() => onModeChange('DESCRIBE')}
          onEditTeam={onEditTeam}
        />
      ) : (
        <Step4Backlog tasks={tasks} roster={roster} archetype={archetype} onChange={onTasksChange} />
      )}
    </div>
  );
};
