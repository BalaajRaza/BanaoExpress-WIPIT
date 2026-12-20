import React, { useEffect, useState } from 'react';
import { Task, User, TaskPriority, Reconciliation, TaskRiskItem } from '../../types';
import { 
  CheckSquare, 
  GitCommit, 
  Sparkles,
  AlertTriangle,
  Network
} from 'lucide-react';
import { WhyLink } from '../Explain/WhyPanel';
import { Avatar } from '../Common/ui';
import { plainText } from '../../utils/plainText';
import { fmtRange, fmtShort, todayIso } from '../Planning/usePlan';

interface TaskCardProps {
  task: Task;
  users: User[];
  reconciliation?: Reconciliation;
  riskItem?: TaskRiskItem;
  /** Keys/titles of blockers that are not done yet. */
  openBlockers?: string[];
  isSelected?: boolean;
  onToggleSelect?: (taskId: string, e: React.MouseEvent) => void;
  onClick: () => void;
  /** Refresh after a suggestion is accepted / rejected from the Why panel. */
  onDecisionResolved?: () => void;
  draggable?: boolean;
}

const PRIORITY: Record<TaskPriority, { dot: string; label: string }> = {
  LOW: { dot: 'bg-slate-300', label: 'Low' },
  MEDIUM: { dot: 'bg-sky-500', label: 'Medium' },
  HIGH: { dot: 'bg-stage-phase', label: 'High' },
  CRITICAL: { dot: 'bg-alert', label: 'Critical' },
};

/** Last column each card was seen in, so a card that a commit (or a person) just moved can flip into place. */
const lastSeen = new Map<string, string>();

export const TaskCard: React.FC<TaskCardProps> = ({
  task,
  users,
  reconciliation,
  onDecisionResolved,
  riskItem,
  openBlockers = [],
  isSelected = false,
  onToggleSelect,
  draggable = true,
  onClick
}) => {
  const assignee = users.find((u) => u.id === task.assigned_to);
  const priority = PRIORITY[task.priority] || PRIORITY.MEDIUM;
  const [flipped] = useState(() => {
    const prev = lastSeen.get(task.id);
    return prev !== undefined && prev !== task.status;
  });
  useEffect(() => { lastSeen.set(task.id, task.status); }, [task.id, task.status]);
  const [dragging, setDragging] = useState(false);

  const handleDragStart = (e: React.DragEvent) => {
    e.dataTransfer.setData('text/plain', task.id);
    e.dataTransfer.effectAllowed = 'move';
    setDragging(true);
  };

  const blockedByCount = openBlockers.length;
  const blocksCount = task.blocks?.length || 0;

  return (
    <div
      role="button"
      tabIndex={0}
      draggable={draggable}
      onDragStart={draggable ? handleDragStart : undefined}
      onDragEnd={() => setDragging(false)}
      onClick={onClick}
      onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); onClick(); } }}
      aria-label={`${task.key ? `${task.key}: ` : ''}${plainText(task.title)}`}
      className={`p-3.5 rounded-xl border bg-white cursor-pointer group relative space-y-2.5 transition-[transform,box-shadow,border-color,opacity] duration-200 ease-out hover:-translate-y-0.5 hover:shadow-card-hover active:translate-y-0 ${
        flipped ? 'animate-flip-in' : ''} ${dragging ? 'opacity-50 rotate-1' : ''} ${
        isSelected ? 'border-violet-500 ring-2 ring-violet-500/20 bg-violet-50/60' : 'border-rule hover:border-slate-300'}`}
    >
      {/* Key, when it's due, and selection */}
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-2 min-w-0">
          {onToggleSelect && (
            <input
              type="checkbox"
              checked={isSelected}
              aria-label="Select task"
              onClick={(e) => {
                e.stopPropagation();
                onToggleSelect(task.id, e);
              }}
              onChange={() => {}}
              className="w-3.5 h-3.5 rounded accent-violet-600 border-slate-300 cursor-pointer"
            />
          )}
          <span className="code-tag text-slate-500 truncate" title="Mention this key in a commit message or branch name to link work explicitly">
            {task.key || `#${task.id.slice(0, 6)}`}
          </span>
        </div>
        {task.planned_end ? (() => {
          const today = todayIso();
          const late = task.status !== 'DONE' && task.planned_end < today;
          const now = task.status !== 'DONE' && !late && (task.planned_start || task.planned_end) <= today;
          return (
            <span className={`text-[11.5px] font-semibold tnum shrink-0 ${late ? 'text-alert' : now ? 'text-violet-700' : 'text-slate-500'}`}
              title={`Planned ${fmtRange(task.planned_start, task.planned_end)}${task.estimate_days ? ` (${task.estimate_days} day${task.estimate_days === 1 ? '' : 's'})` : ''}`}>
              {late ? `Late · ${fmtShort(task.planned_end)}` : now ? 'Today' : fmtShort(task.planned_end)}
            </span>
          );
        })() : (
          <span className="text-[11.5px] text-slate-500 tnum shrink-0">
            {new Date(task.updated_at).toLocaleDateString(undefined, { month: 'short', day: 'numeric' })}
          </span>
        )}
      </div>

      <h4 className="text-[14px] font-semibold text-ink leading-snug line-clamp-3 group-hover:text-violet-800 transition-colors">
        {plainText(task.title)}
      </h4>

      {riskItem && (
        <div className={`flex items-center gap-1.5 text-[12px] font-semibold ${riskItem.risk_level === 'RED' ? 'text-alert' : 'text-amber-700'}`}>
          <AlertTriangle className="w-3.5 h-3.5 shrink-0" />
          <span className="truncate">{riskItem.badge}</span>
        </div>
      )}

      {(blockedByCount > 0 || blocksCount > 0) && (
        <div className="flex items-center gap-x-3 gap-y-1 flex-wrap text-[12px]">
          {blockedByCount > 0 && (
            <span className="font-semibold text-rose-700 inline-flex items-center gap-1" title={openBlockers.join(', ')}>
              <Network className="w-3 h-3" />
              Waits on {openBlockers.slice(0, 2).join(', ')}{openBlockers.length > 2 ? ` +${openBlockers.length - 2}` : ''}
            </span>
          )}
          {blocksCount > 0 && (
            <span className="font-semibold text-stage-task-text inline-flex items-center gap-1">
              <Network className="w-3 h-3" />
              Unblocks {blocksCount}
            </span>
          )}
        </div>
      )}

      {/* What a commit suggested, beside its proof (the commit) and the Why? record */}
      {reconciliation && (() => {
        const isPending = reconciliation.is_approved === null || reconciliation.is_approved === undefined;
        const isRejected = reconciliation.is_approved === false;
        const label = isPending
          ? `Suggested: ${reconciliation.new_status.replace(/_/g, ' ').toLowerCase()}`
          : isRejected
            ? 'Suggestion rejected'
            : reconciliation.is_auto_applied
              ? 'Applied automatically'
              : 'Accepted by PM';
        return (
          <div className={`rounded-lg border px-2.5 py-2 text-[12px] ${isPending ? 'bg-amber-50 border-amber-200' : 'bg-violet-50 border-violet-200'}`}>
            <div className="flex items-center justify-between gap-2">
              <span className={`flex items-center gap-1 font-bold ${isPending ? 'text-amber-900' : 'text-violet-900'}`}>
                <Sparkles className="w-3.5 h-3.5" /> {label}
              </span>
              <span className="flex items-center gap-2">
                <WhyLink decisionId={reconciliation.decision_id} onResolved={() => onDecisionResolved?.()} />
                <span className="mono text-[11px] text-slate-600 tnum" title="Match score (not yet calibrated)">
                  {(reconciliation.confidence_score ?? 0).toFixed(2)}
                </span>
              </span>
            </div>
            <div className="mt-1 flex items-center gap-1.5 min-w-0 text-[11.5px] text-slate-600">
              <GitCommit className="w-3 h-3 text-violet-600 shrink-0" />
              <span className="mono font-medium text-violet-700 shrink-0">{reconciliation.commit_sha.slice(0, 7)}</span>
              {reconciliation.commit_message && <span className="truncate">{reconciliation.commit_message}</span>}
            </div>
          </div>
        );
      })()}

      <div className="flex items-center justify-between gap-2 pt-2 border-t border-[#EDEDEA]">
        {assignee ? (
          <span className="flex items-center gap-1.5 min-w-0">
            <Avatar name={assignee.name} />
            <span className="text-[12px] font-semibold text-slate-700 truncate max-w-[110px]">{assignee.name}</span>
          </span>
        ) : (
          <span className="text-[12px] text-slate-500">Unassigned</span>
        )}
        <span className="flex items-center gap-2.5 text-[11.5px] text-slate-600 shrink-0">
          {task.acceptance_criteria && task.acceptance_criteria.length > 0 && (
            <span className="inline-flex items-center gap-1 tnum" title="Acceptance criteria">
              <CheckSquare className="w-3.5 h-3.5 text-slate-400" /> {task.acceptance_criteria.length}
            </span>
          )}
          <span className="inline-flex items-center gap-1">
            <span className={`w-1.5 h-1.5 rounded-full ${priority.dot}`} /> {priority.label}
          </span>
        </span>
      </div>
    </div>
  );
};
