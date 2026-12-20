import React, { useState, useEffect, useCallback, useRef } from 'react';
import { Task, TaskDetail, User, TaskStatus, TaskPriority } from '../../types';
import { api, ApiError } from '../../services/api';
import { AuditTrail } from './AuditTrail';
import { 
  X, 
  Trash2, 
  Save, 
  Plus,
  Undo2,
  Network
} from 'lucide-react';
import { WhyLink } from '../Explain/WhyPanel';
import { plainText } from '../../utils/plainText';
import { fmtDays, fmtRange } from '../Planning/usePlan';

interface TaskDrawerProps {
  taskId: string | null;
  users: User[];
  allTasks?: Task[];
  onClose: () => void;
  onTaskUpdated: (updatedTask: Task) => void;
  onTaskDeleted: (taskId: string) => void;
  onInspectDiff?: (commitSha: string) => void;
  /** Team members can read their task but not change it. */
  readOnly?: boolean;
  /**
   * Whether the signed-in user may change tasks in a project (owner or PM/PO team). Decided from the task's own
   * project once it has loaded, so a task opened outside its project (My tasks, a pasted link) is still read-only
   * for a member. Without it, `readOnly` alone decides.
   */
  canEditProject?: (projectId: string | null | undefined) => boolean;
  /**
   * The task can't be opened: it doesn't exist, or the signed-in user may not see it (a hand-edited or someone
   * else's ?task= link). The drawer never shows an empty, editable form for a task it couldn't load.
   */
  onUnavailable?: (message: string) => void;
}

export const TaskDrawer: React.FC<TaskDrawerProps> = ({
  taskId,
  users,
  allTasks = [],
  onClose,
  onTaskUpdated,
  onTaskDeleted,
  readOnly = false,
  onInspectDiff,
  onUnavailable,
  canEditProject
}) => {
  const [taskDetail, setTaskDetail] = useState<TaskDetail | null>(null);
  // Slides in from the right edge and back out before it unmounts.
  const [shown, setShown] = useState(false);
  const [closing, setClosing] = useState(false);
  useEffect(() => { requestAnimationFrame(() => requestAnimationFrame(() => setShown(true))); }, []);
  const requestClose = useCallback(() => { setClosing(true); window.setTimeout(onClose, 240); }, [onClose]);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') requestClose(); };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [requestClose]);
  const sheetState = shown && !closing ? 'open' : 'closed';
  const [loading, setLoading] = useState(true);
  const [unavailable, setUnavailable] = useState<string | null>(null);
  const onUnavailableRef = useRef(onUnavailable);
  onUnavailableRef.current = onUnavailable;
  const reportedUnavailable = useRef<string | null>(null);   // say it once per task (StrictMode loads twice)
  const [saving, setSaving] = useState(false);
  const [isUndoing, setIsUndoing] = useState(false);

  // Form states
  const [title, setTitle] = useState('');
  const [description, setDescription] = useState('');
  const [status, setStatus] = useState<TaskStatus>('TO_DO');
  const [priority, setPriority] = useState<TaskPriority>('MEDIUM');
  const [assignedTo, setAssignedTo] = useState<string>('');
  const [criteria, setCriteria] = useState<string[]>([]);
  const [newCriterion, setNewCriterion] = useState('');
  const [blockedBy, setBlockedBy] = useState<string[]>([]);
  const [blocks, setBlocks] = useState<string[]>([]);

  const loadTask = useCallback((id: string) => {
    setLoading(true);
    setUnavailable(null);
    setTaskDetail(null);
    api.getTaskDetail(id)
      .then((data) => {
        setTaskDetail(data);
        setTitle(data.title);
        setDescription(data.description || '');
        setStatus(data.status);
        setPriority(data.priority);
        setAssignedTo(data.assigned_to || '');
        setCriteria(data.acceptance_criteria || []);
        setBlockedBy(data.blocked_by || []);
        setBlocks(data.blocks || []);
      })
      .catch((err) => {
        const status = err instanceof ApiError ? err.status : 0;
        const message = status === 403
          ? "You don't have access to this task."
          : status === 404
            ? "This task doesn't exist, or you don't have access to it."
            : "This task couldn't be loaded. Try again in a moment.";
        setUnavailable(message);
        if ((status === 403 || status === 404) && reportedUnavailable.current !== id) {
          reportedUnavailable.current = id;
          onUnavailableRef.current?.(message);
        }
      })
      .finally(() => {
        setLoading(false);
      });
  }, []);

  // Fetch task detail on taskId change
  useEffect(() => {
    if (!taskId) {
      setTaskDetail(null);
      return;
    }
    loadTask(taskId);
  }, [taskId, loadTask]);

  if (!taskId) return null;

  // Read-only unless the task loaded and its project lets this user change tasks (fails closed).
  const locked = readOnly || !taskDetail
    || (canEditProject ? !canEditProject(taskDetail.project_id) : false);

  const handleSave = async () => {
    if (!taskDetail) return;
    setSaving(true);
    try {
      const updated = await api.updateTask(taskDetail.id, {
        title,
        description,
        status,
        priority,
        assigned_to: assignedTo || undefined,
        acceptance_criteria: criteria,
        blocked_by: blockedBy,
        blocks: blocks
      });
      onTaskUpdated(updated);
      setTaskDetail({ ...taskDetail, ...updated });
    } catch (err: any) {
      alert(`Error saving task: ${err.message || err}`);
    } finally {
      setSaving(false);
    }
  };

  const handleUndoLatest = async () => {
    if (!taskDetail) return;
    if (!confirm('Revert this task to its previous status?')) return;
    setIsUndoing(true);
    try {
      const res = await api.undoTaskTransition(taskDetail.id);
      loadTask(taskDetail.id);
      onTaskUpdated({ ...taskDetail, status: res.reverted_to });
    } catch (err: any) {
      alert(`Could not undo transition: ${err.message || err}`);
    } finally {
      setIsUndoing(false);
    }
  };

  const handleDelete = async () => {
    if (!taskDetail) return;
    if (!confirm('Are you sure you want to delete this task?')) return;
    try {
      await api.deleteTask(taskDetail.id);
      onTaskDeleted(taskDetail.id);
      onClose();
    } catch (err: any) {
      alert(`Error deleting task: ${err.message || err}`);
    }
  };

  const handleAddCriterion = (e: React.FormEvent) => {
    e.preventDefault();
    if (newCriterion.trim()) {
      setCriteria([...criteria, newCriterion.trim()]);
      setNewCriterion('');
    }
  };

  const handleRemoveCriterion = (index: number) => {
    setCriteria(criteria.filter((_, i) => i !== index));
  };

  const candidateOtherTasks = allTasks.filter((t) => t.id !== taskId);

  return (
    <div className="fixed inset-0 z-50 overflow-hidden flex justify-end">
      {/* Backdrop */}
      <div 
        data-state={sheetState}
        className="scrim fixed inset-0 bg-ink/25 backdrop-blur-[2px]"
        onClick={requestClose}
      />

      {/* Drawer Container */}
      <div data-state={sheetState} role="dialog" aria-modal="true" aria-label="Task details"
        className="sheet relative w-full max-w-2xl bg-white h-full shadow-elevated flex flex-col z-10">
        <div aria-hidden className={`h-1.5 shrink-0 transition-colors duration-300 ${
          taskDetail?.status === 'DONE' ? 'bg-stage-task' : taskDetail?.status === 'IN_REVIEW' ? 'bg-violet-600' : 'bg-ink'}`} />
        {/* Header */}
        <div className="h-14 px-6 border-b border-rule flex items-center justify-between">
          <div className="flex items-center gap-3">
            <span className="mono text-[12px] font-medium text-slate-600">
              {taskDetail?.key || `#${taskId.slice(0, 8)}`}
            </span>
            {taskDetail && (
              <span key={taskDetail.status} className={`inline-flex items-center gap-1.5 text-[12px] font-bold animate-flip-in ${
                taskDetail.status === 'DONE' ? 'text-stage-task-text' : taskDetail.status === 'IN_REVIEW' ? 'text-violet-700' : 'text-slate-600'}`}>
                <span className={`w-1.5 h-1.5 rounded-full ${
                  taskDetail.status === 'DONE' ? 'bg-stage-task' : taskDetail.status === 'IN_REVIEW' ? 'bg-violet-600' : 'bg-slate-400'}`} />
                {taskDetail.status === 'DONE' ? 'Done' : taskDetail.status === 'IN_REVIEW' ? 'In review' : 'To do'}
              </span>
            )}
          </div>

          <div className="flex items-center space-x-1.5">
            {!locked && taskDetail && taskDetail.audit_trail && taskDetail.audit_trail.length > 0 && (
              <button
                type="button"
                onClick={handleUndoLatest}
                disabled={isUndoing}
                className="px-2.5 py-1.5 rounded-xl text-rose-600 hover:bg-rose-50 border border-rose-200 text-xs font-semibold transition-colors flex items-center space-x-1 disabled:opacity-50 mr-1"
                title="Undo latest status transition"
              >
                <Undo2 className="w-3.5 h-3.5" />
                <span>{isUndoing ? 'Undoing...' : 'Undo Transition'}</span>
              </button>
            )}

            {!locked && <button
              onClick={handleDelete}
              className="p-2 rounded-xl text-rose-500 hover:bg-rose-50 hover:text-rose-600 transition-colors"
              title="Delete task"
            >
              <Trash2 className="w-4 h-4" />
            </button>}
            <button
              onClick={requestClose}
              className="p-2 rounded-xl text-slate-400 hover:bg-slate-100 hover:text-slate-700 transition-colors"
            >
              <X className="w-5 h-5" />
            </button>
          </div>
        </div>

        {/* Scrollable Content Body */}
        {loading ? (
          <div className="flex-1 p-6 space-y-5" aria-busy="true" aria-label="Loading the task">
            <div className="skeleton h-11" />
            <div className="grid grid-cols-2 gap-4"><div className="skeleton h-10" /><div className="skeleton h-10" /></div>
            <div className="skeleton h-28" />
            <div className="skeleton h-40" />
          </div>
        ) : !taskDetail ? (
          <div role="alert" className="flex-1 flex flex-col items-center justify-center gap-3 p-8 text-center">
            <p className="text-sm font-semibold text-slate-800">{unavailable ?? "This task couldn't be loaded."}</p>
            <button
              type="button"
              onClick={requestClose}
              className="px-4 py-2 rounded-xl border border-slate-200 text-xs font-semibold text-slate-700 hover:bg-slate-50"
            >
              Close
            </button>
          </div>
        ) : (
          <fieldset disabled={locked} className="flex-1 overflow-y-auto p-6 space-y-6 min-w-0">
            {locked && (
              <p className="p-3 rounded-lg bg-slate-50 border border-slate-200 text-xs text-slate-600">
                Only the project's PM/PO team can change tasks. Your commits still move it along the board.
              </p>
            )}
            {/* Title Input */}
            <div>
              <label className="block text-xs font-semibold text-slate-600 mb-1.5">
                Task Title
              </label>
              <input
                type="text"
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                className="w-full bg-slate-50 border border-slate-200 text-slate-900 rounded-lg px-4 py-2.5 text-[18px] font-bold tracking-[-0.01em] focus:bg-white focus:outline-none focus:ring-2 focus:ring-purple-500/20 focus:border-purple-500 transition-all"
              />
            </div>

            {/* Status & Priority Grid */}
            <div className="grid grid-cols-2 gap-4">
              <div>
                <label className="block text-xs font-semibold text-slate-600 mb-1.5">
                  Status
                </label>
                <select
                  value={status}
                  onChange={(e) => setStatus(e.target.value as TaskStatus)}
                  className="w-full bg-slate-50 border border-slate-200 text-slate-800 rounded-xl px-3 py-2 text-sm font-semibold focus:bg-white focus:outline-none focus:ring-2 focus:ring-purple-500/20 focus:border-purple-500 cursor-pointer"
                >
                  <option value="TO_DO">To Do</option>
                  <option value="IN_REVIEW">In Review</option>
                  <option value="DONE">Done</option>
                </select>
              </div>

              <div>
                <label className="block text-xs font-semibold text-slate-600 mb-1.5">
                  Priority
                </label>
                <select
                  value={priority}
                  onChange={(e) => setPriority(e.target.value as TaskPriority)}
                  className="w-full bg-slate-50 border border-slate-200 text-slate-800 rounded-xl px-3 py-2 text-sm font-semibold focus:bg-white focus:outline-none focus:ring-2 focus:ring-purple-500/20 focus:border-purple-500 cursor-pointer"
                >
                  <option value="LOW">Low</option>
                  <option value="MEDIUM">Medium</option>
                  <option value="HIGH">High</option>
                  <option value="CRITICAL">Critical</option>
                </select>
              </div>
            </div>

            {/* Assignee Selector */}
            <div>
              <label className="block text-xs font-semibold text-slate-600 mb-1.5">
                Assignee
              </label>
              <select
                value={assignedTo}
                onChange={(e) => setAssignedTo(e.target.value)}
                className="w-full bg-slate-50 border border-slate-200 text-slate-800 rounded-xl px-3 py-2 text-sm font-semibold focus:bg-white focus:outline-none focus:ring-2 focus:ring-purple-500/20 focus:border-purple-500 cursor-pointer"
              >
                <option value="">Unassigned</option>
                {users.map((u) => (
                  <option key={u.id} value={u.id}>
                    {u.name} ({u.role}) — {u.email}
                  </option>
                ))}
              </select>
            </div>

            {/* Description */}
            <div>
              <label className="block text-xs font-semibold text-slate-600 mb-1.5">
                Description
              </label>
              <textarea
                rows={3}
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                placeholder="What needs doing, and why"
                className="w-full bg-slate-50 border border-slate-200 text-slate-900 rounded-xl p-3 text-sm focus:bg-white focus:outline-none focus:ring-2 focus:ring-purple-500/20 focus:border-purple-500 resize-none leading-relaxed transition-all"
              />
            </div>

            {/* Plan: when it's scheduled and the steps to do it */}
            {(taskDetail?.planned_start || (taskDetail?.steps || []).length > 0) && (
              <div className="p-4 rounded-xl bg-white border border-slate-200 flex flex-col gap-2">
                {taskDetail?.planned_start && (
                  <div className="text-xs text-slate-600">
                    <span className="font-semibold text-slate-800">Planned:</span> {fmtRange(taskDetail.planned_start, taskDetail.planned_end)}
                    {taskDetail.estimate_days ? ` · ${fmtDays(taskDetail.estimate_days)} of work` : ''}
                  </div>
                )}
                {(taskDetail?.steps || []).length > 0 && (
                  <div>
                    <div className="text-xs font-semibold text-slate-800 mb-1">Steps</div>
                    <ol className="list-decimal pl-5 text-sm text-slate-700 flex flex-col gap-0.5">
                      {(taskDetail?.steps || []).map((s, i) => <li key={i}>{s}</li>)}
                    </ol>
                  </div>
                )}
              </div>
            )}

            {/* Task Dependency Radar (Blocked By & Blocks) */}
            <div className="p-4 rounded-2xl bg-slate-50 border border-slate-200 space-y-3">
              <div className="flex items-center justify-between">
                <span className="text-xs font-semibold text-slate-700 flex items-center space-x-1.5">
                  <Network className="w-4 h-4 text-purple-600" />
                  <span>Dependency Radar (Blockers & Graph)</span>
                </span>
                <span className="text-[11px] text-slate-400">Proactive Blocker Attribution</span>
              </div>

              {/* Blocked By Selector */}
              <div className="space-y-1.5">
                <label className="text-[11px] font-semibold text-rose-700 flex items-center space-x-1">
                  <span>⛔ Blocked by ({blockedBy.length} upstream tasks):</span>
                </label>
                <div className="flex items-center space-x-1.5 flex-wrap gap-y-1">
                  {blockedBy.map((bId) => {
                    const bTask = allTasks.find(t => t.id === bId);
                    return (
                      <span
                        key={bId}
                        className="text-[11px] px-2 py-0.5 rounded-lg bg-rose-50 text-rose-800 border border-rose-200 font-medium flex items-center space-x-1"
                      >
                        <span className="truncate max-w-[180px]">{bTask ? bTask.title : `#${bId.slice(0, 6)}`}</span>
                        <button
                          type="button"
                          onClick={() => setBlockedBy(blockedBy.filter(id => id !== bId))}
                          className="hover:text-rose-950 font-semibold"
                        >
                          ×
                        </button>
                      </span>
                    );
                  })}
                  <select
                    value=""
                    onChange={(e) => {
                      if (e.target.value && !blockedBy.includes(e.target.value)) {
                        setBlockedBy([...blockedBy, e.target.value]);
                      }
                    }}
                    className="text-xs px-2 py-0.5 rounded-lg border border-slate-200 bg-white text-slate-600 focus:outline-none cursor-pointer"
                  >
                    <option value="">+ Add upstream blocker...</option>
                    {candidateOtherTasks.filter(t => !blockedBy.includes(t.id)).map(t => (
                      <option key={t.id} value={t.id}>{t.title} ({t.status})</option>
                    ))}
                  </select>
                </div>
              </div>

              {/* Blocks Downstream Tasks */}
              <div className="space-y-1.5 pt-1">
                <label className="text-[11px] font-semibold text-emerald-700 flex items-center space-x-1">
                  <span>⚡ Unblocks ({blocks.length} downstream tasks):</span>
                </label>
                <div className="flex items-center space-x-1.5 flex-wrap gap-y-1">
                  {blocks.map((bId) => {
                    const bTask = allTasks.find(t => t.id === bId);
                    return (
                      <span
                        key={bId}
                        className="text-[11px] px-2 py-0.5 rounded-lg bg-emerald-50 text-emerald-800 border border-emerald-200 font-medium flex items-center space-x-1"
                      >
                        <span className="truncate max-w-[180px]">{bTask ? bTask.title : `#${bId.slice(0, 6)}`}</span>
                        <button
                          type="button"
                          onClick={() => setBlocks(blocks.filter(id => id !== bId))}
                          className="hover:text-emerald-950 font-semibold"
                        >
                          ×
                        </button>
                      </span>
                    );
                  })}
                  <select
                    value=""
                    onChange={(e) => {
                      if (e.target.value && !blocks.includes(e.target.value)) {
                        setBlocks([...blocks, e.target.value]);
                      }
                    }}
                    className="text-xs px-2 py-0.5 rounded-lg border border-slate-200 bg-white text-slate-600 focus:outline-none cursor-pointer"
                  >
                    <option value="">+ Add unblocked task...</option>
                    {candidateOtherTasks.filter(t => !blocks.includes(t.id)).map(t => (
                      <option key={t.id} value={t.id}>{t.title} ({t.status})</option>
                    ))}
                  </select>
                </div>
              </div>
            </div>

            {/* Acceptance Criteria */}
            <div>
              <label className="block text-xs font-semibold text-slate-600 mb-1.5">
                Acceptance Criteria ({criteria.length})
              </label>
              <div className="space-y-2 mb-2">
                {criteria.map((item, idx) => {
                  // Evidence is keyed by position in the saved criteria; only show it while the text still matches.
                  const ev = taskDetail?.criteria_evidence?.find((c) => c.index === idx && c.criterion === item);
                  const counted = ev?.evidence.filter((e) => !e.discounted) || [];
                  const badge = !ev || ev.state === 'NO_EVIDENCE'
                    ? { text: 'No evidence yet', cls: 'bg-slate-100 text-slate-500 border-slate-200' }
                    : ev.state === 'ADDRESSED'
                      ? { text: 'Addressed', cls: 'bg-emerald-50 text-emerald-700 border-emerald-200' }
                      : { text: 'Partial', cls: 'bg-amber-50 text-amber-800 border-amber-200' };
                  return (
                  <div key={idx} className="p-2.5 rounded-xl bg-slate-50 border border-slate-200 text-xs text-slate-800 space-y-1">
                    <div className="flex items-center justify-between">
                    <span className="flex-1 pr-2 leading-snug font-medium">• {plainText(item)}</span>
                    <span className={`mr-2 text-[11px] font-semibold px-1.5 py-0.5 rounded border ${badge.cls}`} title="Based on commits WIPIT analysed; evidence from rejected or undone matches is not counted">{badge.text}</span>
                    <button
                      type="button"
                      onClick={() => handleRemoveCriterion(idx)}
                      className="text-slate-400 hover:text-rose-500 transition-colors"
                    >
                      <X className="w-3.5 h-3.5" />
                    </button>
                    </div>
                    {counted.length > 0 && (
                      <ul className="pl-3 space-y-0.5 text-[11px] text-slate-500">
                        {counted.map((e, n) => (
                          <li key={n} className="flex items-center gap-1.5 font-mono">
                            <span className="text-purple-700">{e.commit_sha.slice(0, 7)}</span>
                            <span>{e.verdict.toLowerCase()}</span>
                            {e.file && <span className="truncate">{e.file}{e.hunk_header ? ` ${e.hunk_header}` : ''}</span>}
                            <WhyLink decisionId={e.decision_id} />
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>
                  );
                })}
              </div>

              <form onSubmit={handleAddCriterion} className="flex gap-2">
                <input
                  type="text"
                  placeholder="Add acceptance criterion..."
                  value={newCriterion}
                  onChange={(e) => setNewCriterion(e.target.value)}
                  className="flex-1 bg-slate-50 border border-slate-200 text-xs text-slate-800 rounded-xl px-3 py-2 focus:bg-white focus:outline-none focus:ring-2 focus:ring-purple-500/20 focus:border-purple-500 font-medium"
                />
                <button
                  type="submit"
                  className="px-3 py-2 rounded-xl bg-purple-50 hover:bg-purple-100 text-xs font-semibold text-purple-700 border border-purple-200 flex items-center space-x-1 transition-colors"
                >
                  <Plus className="w-3.5 h-3.5" />
                  <span>Add</span>
                </button>
              </form>
            </div>

            <hr className="border-slate-100 my-6" />

            {/* AI Reconciliation Audit Trail & Evidence Receipts */}
            <AuditTrail 
              items={taskDetail?.audit_trail || []} 
              onUndoTransition={() => loadTask(taskId)}
              onInspectDiff={onInspectDiff}
            />
          </fieldset>
        )}

        {/* Footer Actions */}
        <div className="h-16 px-6 border-t border-slate-100 flex items-center justify-between bg-slate-50/60">
          <button
            type="button"
            onClick={requestClose}
            className="px-4 py-2 rounded-xl text-xs font-semibold text-slate-600 hover:text-slate-900 transition-colors"
          >
            {locked ? "Close" : "Cancel"}
          </button>

          {!locked && <button
            type="button"
            onClick={handleSave}
            disabled={saving}
            className="shiny-btn flex items-center space-x-2 px-5 py-2.5 rounded-xl text-white font-semibold text-xs shadow-purple-sm transition-all disabled:opacity-50"
          >
            <Save className="w-4 h-4" />
            <span>{saving ? 'Saving…' : 'Save changes'}</span>
          </button>}
        </div>
      </div>
    </div>
  );
};
