import React, { useState, useMemo, useEffect } from 'react';
import { Task, User, TaskStatus, TaskPriority, Reconciliation, TaskRiskItem, PlanSnapshot } from '../../types';
import { fmtShort, todayIso } from '../Planning/usePlan';
import { KanbanColumn } from './KanbanColumn';
import { Search, X, Sparkles, AlertTriangle, Trash2 } from 'lucide-react';
import { api } from '../../services/api';

interface KanbanBoardProps {
  tasks: Task[];
  users: User[];
  reconciliations: Reconciliation[];
  selectedProjectId?: string | null;
  onTaskClick: (task: Task) => void;
  onMoveTask: (taskId: string, newStatus: TaskStatus) => void;
  onOpenCreateTask: (status?: TaskStatus) => void;
  onTasksUpdated?: () => void;
  /** Team members see their own tasks, read-only. */
  readOnly?: boolean;
}

const COLUMNS: { 
  status: TaskStatus; 
  title: string; 
  badgeBg: string; 
  badgeText: string; 
  dotColor: string; 
}[] = [
  { 
    status: 'TO_DO', 
    title: 'To Do', 
    badgeBg: 'bg-ink',
    badgeText: 'Not started',
    dotColor: 'bg-slate-400'
  },
  { 
    status: 'IN_REVIEW', 
    title: 'In Review', 
    badgeBg: 'bg-violet-600',
    badgeText: 'Code landed, waiting on a person',
    dotColor: 'bg-violet-600'
  },
  { 
    status: 'DONE', 
    title: 'Done', 
    badgeBg: 'bg-stage-task',
    badgeText: 'Every criterion has evidence',
    dotColor: 'bg-stage-task'
  },
];

export const KanbanBoard: React.FC<KanbanBoardProps> = ({
  tasks,
  users,
  reconciliations,
  selectedProjectId,
  onTaskClick,
  onMoveTask,
  onOpenCreateTask,
  onTasksUpdated,
  readOnly = false,
}) => {
  const [searchQuery, setSearchQuery] = useState('');
  const [filterAssignee, setFilterAssignee] = useState<string>('ALL');
  const [filterPriority, setFilterPriority] = useState<string>('ALL');
  const [filterAutonomousOnly, setFilterAutonomousOnly] = useState(false);
  const [filterAtRiskOnly, setFilterAtRiskOnly] = useState(false);
  const [filterWhen, setFilterWhen] = useState<'ALL' | 'TODAY' | 'WEEK' | 'OVERDUE'>('ALL');
  const [filterPhase, setFilterPhase] = useState<string>('ALL');
  const [filterFeature, setFilterFeature] = useState<string>('ALL');
  const [plan, setPlan] = useState<PlanSnapshot | null>(null);

  // The project's plan (phases, features), plus a once-a-day re-plan when tasks have slipped.
  useEffect(() => {
    if (!selectedProjectId) { setPlan(null); return; }
    let cancelled = false;
    (readOnly ? Promise.resolve({ replanned: false }) : api.replanProject(selectedProjectId))
      .then((r) => { if (r.replanned) onTasksUpdated?.(); })
      .catch(() => null)
      .finally(() => {
        api.getPlan({ project_id: selectedProjectId })
          .then((p) => { if (!cancelled) setPlan(p); })
          .catch(() => { if (!cancelled) setPlan(null); });
      });
    return () => { cancelled = true; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedProjectId]);

  const today = todayIso();
  const weekBounds = useMemo(() => {
    const d = new Date();
    const monday = new Date(d.getFullYear(), d.getMonth(), d.getDate() - ((d.getDay() + 6) % 7));
    const sunday = new Date(monday.getFullYear(), monday.getMonth(), monday.getDate() + 6);
    const iso = (x: Date) => `${x.getFullYear()}-${String(x.getMonth() + 1).padStart(2, '0')}-${String(x.getDate()).padStart(2, '0')}`;
    return [iso(monday), iso(sunday)];
  }, []);
  const isToday = (t: Task) => !!t.planned_start && t.planned_start <= today && (t.planned_end || t.planned_start) >= today;
  const isThisWeek = (t: Task) => !!t.planned_start && t.planned_start <= weekBounds[1] && (t.planned_end || t.planned_start) >= weekBounds[0];
  const isOverdue = (t: Task) => t.status !== 'DONE' && !!t.planned_end && t.planned_end < today;
  const hasSchedule = tasks.some((t) => t.planned_start);
  const phases = plan?.phases || [];
  const features = (plan?.features || []).filter((f) => f.status === 'PROPOSED');

  // Bulk operations state
  const [selectedTaskIds, setSelectedTaskIds] = useState<Set<string>>(new Set());
  const [isBulkOperating, setIsBulkOperating] = useState(false);

  // Risk Radar state
  const [risks, setRisks] = useState<TaskRiskItem[]>([]);

  useEffect(() => {
    if (selectedProjectId && !readOnly) {
      api.getProjectRisks(selectedProjectId)
        .then((data) => setRisks(data))
        .catch(() => setRisks([]));
    } else {
      setRisks([]);
    }
  }, [selectedProjectId, tasks]);

  // Only blockers that are not done count (a finished dependency no longer blocks anything).
  const openBlockersByTaskId = useMemo(() => {
    const byId = new Map(tasks.map((t) => [t.id, t]));
    const out = new Map<string, string[]>();
    tasks.forEach((t) => {
      const open = (t.blocked_by || [])
        .map((id) => byId.get(id))
        .filter((b): b is Task => !!b && b.status !== 'DONE')
        .map((b) => b.key || b.title);
      if (open.length) out.set(t.id, open);
    });
    return out;
  }, [tasks]);

  const risksByTaskId = useMemo(() => {
    const map = new Map<string, TaskRiskItem>();
    risks.forEach((r) => map.set(r.task_id, r));
    return map;
  }, [risks]);

  // Set of task IDs that have been reconciled by the AI
  const autonomousTaskIds = useMemo(() => {
    return new Set(reconciliations.map((r) => r.task_id));
  }, [reconciliations]);

  // Toggle selection
  const handleToggleSelectTask = (taskId: string, e: React.MouseEvent) => {
    e.stopPropagation();
    setSelectedTaskIds((prev) => {
      const next = new Set(prev);
      if (next.has(taskId)) {
        next.delete(taskId);
      } else {
        next.add(taskId);
      }
      return next;
    });
  };

  const handleSelectAllVisible = () => {
    const next = new Set<string>();
    filteredTasks.forEach((t) => next.add(t.id));
    setSelectedTaskIds(next);
  };

  const handleClearSelection = () => {
    setSelectedTaskIds(new Set());
  };

  // Bulk actions
  const handleBulkReassign = async (newAssigneeId: string) => {
    if (selectedTaskIds.size === 0) return;
    setIsBulkOperating(true);
    try {
      await Promise.all(
        Array.from(selectedTaskIds).map((id) =>
          api.updateTask(id, { assigned_to: newAssigneeId || undefined })
        )
      );
      if (onTasksUpdated) onTasksUpdated();
      handleClearSelection();
    } catch (err: any) {
      alert(`Bulk reassign failed: ${err.message || err}`);
    } finally {
      setIsBulkOperating(false);
    }
  };

  const handleBulkReprioritize = async (newPriority: TaskPriority) => {
    if (selectedTaskIds.size === 0) return;
    setIsBulkOperating(true);
    try {
      await Promise.all(
        Array.from(selectedTaskIds).map((id) =>
          api.updateTask(id, { priority: newPriority })
        )
      );
      if (onTasksUpdated) onTasksUpdated();
      handleClearSelection();
    } catch (err: any) {
      alert(`Bulk reprioritize failed: ${err.message || err}`);
    } finally {
      setIsBulkOperating(false);
    }
  };

  const handleBulkMove = async (newStatus: TaskStatus) => {
    if (selectedTaskIds.size === 0) return;
    setIsBulkOperating(true);
    try {
      await Promise.all(
        Array.from(selectedTaskIds).map((id) =>
          api.updateTaskStatus(id, newStatus, 'Bulk PM Move')
        )
      );
      if (onTasksUpdated) onTasksUpdated();
      handleClearSelection();
    } catch (err: any) {
      alert(`Bulk move failed: ${err.message || err}`);
    } finally {
      setIsBulkOperating(false);
    }
  };

  const handleBulkDelete = async () => {
    if (selectedTaskIds.size === 0) return;
    if (!confirm(`Are you sure you want to delete ${selectedTaskIds.size} selected tasks?`)) return;
    setIsBulkOperating(true);
    try {
      await Promise.all(
        Array.from(selectedTaskIds).map((id) => api.deleteTask(id))
      );
      if (onTasksUpdated) onTasksUpdated();
      handleClearSelection();
    } catch (err: any) {
      alert(`Bulk delete failed: ${err.message || err}`);
    } finally {
      setIsBulkOperating(false);
    }
  };

  // Filter tasks based on search, selectors, & autonomous tag
  const filteredTasks = useMemo(() => {
    return tasks.filter((t) => {
      // Search title or description
      const matchesSearch =
        searchQuery.trim() === '' ||
        t.title.toLowerCase().includes(searchQuery.toLowerCase()) ||
        (t.description && t.description.toLowerCase().includes(searchQuery.toLowerCase()));

      // Assignee filter
      const matchesAssignee =
        filterAssignee === 'ALL' ||
        (filterAssignee === 'UNASSIGNED' && !t.assigned_to) ||
        t.assigned_to === filterAssignee;

      // Priority filter
      const matchesPriority =
        filterPriority === 'ALL' || t.priority === filterPriority;

      // Autonomous filter
      const matchesAutonomous = !filterAutonomousOnly || autonomousTaskIds.has(t.id);

      // Risk Radar filter
      const matchesRisk = !filterAtRiskOnly || risksByTaskId.has(t.id);

      // Plan filters: "Today" and "This week" also show late work, since that is what needs doing now.
      const matchesWhen = filterWhen === 'ALL'
        || (filterWhen === 'TODAY' && (isToday(t) || isOverdue(t)))
        || (filterWhen === 'WEEK' && (isThisWeek(t) || isOverdue(t)))
        || (filterWhen === 'OVERDUE' && isOverdue(t));
      const matchesPhase = filterPhase === 'ALL' || t.phase_id === filterPhase;
      const matchesFeature = filterFeature === 'ALL' || t.feature_id === filterFeature;

      return matchesSearch && matchesAssignee && matchesPriority && matchesAutonomous && matchesRisk
        && matchesWhen && matchesPhase && matchesFeature;
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tasks, searchQuery, filterAssignee, filterPriority, filterAutonomousOnly, filterAtRiskOnly, autonomousTaskIds,
    risksByTaskId, filterWhen, filterPhase, filterFeature, today]);

  const whenCounts = {
    TODAY: tasks.filter((t) => (isToday(t) && t.status !== 'DONE') || isOverdue(t)).length,
    WEEK: tasks.filter((t) => (isThisWeek(t) && t.status !== 'DONE') || isOverdue(t)).length,
    OVERDUE: tasks.filter(isOverdue).length,
  };

  return (
    <div className="flex-1 flex flex-col overflow-hidden relative">
      <header className="px-4 sm:px-7 pt-6 pb-4 flex flex-wrap items-end gap-x-7 gap-y-3">
        <h1 className="text-[48px] sm:text-[64px] font-black tracking-[-0.035em] leading-[0.9] text-ink">{readOnly ? 'My tasks' : 'Board'}</h1>
        <p className="text-[14px] leading-[1.45] text-slate-600 max-w-[460px]">
          {readOnly
            ? 'Your tasks on this project. A commit that mentions one moves it to In review.'
            : 'Commits move a card to In review. It reaches Done when every criterion has evidence or you approve it.'}
        </p>
        {tasks.length > 0 && (
          <div className="ml-auto text-right">
            <b className="block text-[28px] font-black tracking-[-0.02em] text-ink leading-tight tnum">
              {Math.round((100 * tasks.filter((t) => t.status === 'DONE').length) / tasks.length)}%
            </b>
            <span className="text-[13px] text-slate-600 tnum">
              {tasks.filter((t) => t.status === 'DONE').length} of {tasks.length} done
            </span>
          </div>
        )}
      </header>
      {/* Board Controls & Filters Bar */}
      <div className="py-2.5 px-4 sm:px-7 border-y border-rule bg-white/70 flex items-center justify-between gap-3 flex-wrap">
        {/* Search Input */}
        <div className="relative flex-1 max-w-sm">
          <Search className="w-4 h-4 text-slate-400 absolute left-3.5 top-1/2 -translate-y-1/2" />
          <input
            type="text"
            placeholder="Search tasks, acceptance criteria..."
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            className="w-full bg-white border border-[#DADAD5] text-[13px] rounded-lg pl-9 pr-8 h-8 text-ink placeholder:text-slate-500 focus:outline-none focus:ring-2 focus:ring-violet-200 focus:border-violet-500 transition-all"
          />
          {searchQuery && (
            <button
              onClick={() => setSearchQuery('')}
              className="absolute right-3 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-600"
            >
              <X className="w-3.5 h-3.5" />
            </button>
          )}
        </div>

        {/* Dropdown Filters & Toggles */}
        <div className="flex items-center space-x-2 text-xs flex-wrap gap-y-1.5">
          {!readOnly && (<>
          {/* Autonomous Filter Toggle */}
          <button
            onClick={() => setFilterAutonomousOnly(!filterAutonomousOnly)}
            className={`flex items-center space-x-1.5 px-2.5 py-1.5 rounded-lg border text-xs font-semibold transition-all ${
              filterAutonomousOnly
                ? 'bg-purple-100 text-purple-800 border-purple-300 shadow-xs'
                : 'bg-slate-50 text-slate-600 border-slate-200 hover:bg-slate-100'
            }`}
          >
            <Sparkles className="w-3.5 h-3.5 text-purple-600" />
            <span>Updated from commits</span>
          </button>

          {/* Risk Radar Filter Toggle */}
          <button
            onClick={() => setFilterAtRiskOnly(!filterAtRiskOnly)}
            className={`flex items-center space-x-1.5 px-2.5 py-1.5 rounded-lg border text-xs font-semibold transition-all ${
              filterAtRiskOnly
                ? 'bg-amber-100 text-amber-800 border-amber-300 shadow-xs'
                : 'bg-slate-50 text-slate-600 border-slate-200 hover:bg-slate-100'
            }`}
          >
            <AlertTriangle className="w-3.5 h-3.5 text-amber-600" />
            <span>At risk ({risks.length})</span>
          </button>

          {/* Assignee Filter */}
          <div className="flex items-center space-x-1.5 bg-slate-50 border border-slate-200 rounded-lg px-2.5 py-1 shadow-xs">
            <span className="text-slate-400 text-[11px] font-medium">Assignee:</span>
            <select
              value={filterAssignee}
              onChange={(e) => setFilterAssignee(e.target.value)}
              className="bg-transparent text-slate-800 focus:outline-none font-semibold text-xs cursor-pointer"
            >
              <option value="ALL">Everyone</option>
              <option value="UNASSIGNED">Unassigned</option>
              {users.map((u) => (
                <option key={u.id} value={u.id}>
                  {u.name}
                </option>
              ))}
            </select>
          </div>
          </>)}

          {/* Priority Filter */}
          <div className="flex items-center space-x-1.5 bg-slate-50 border border-slate-200 rounded-lg px-2.5 py-1 shadow-xs">
            <span className="text-slate-400 text-[11px] font-medium">Priority:</span>
            <select
              value={filterPriority}
              onChange={(e) => setFilterPriority(e.target.value)}
              className="bg-transparent text-slate-800 focus:outline-none font-semibold text-xs cursor-pointer"
            >
              <option value="ALL">Any</option>
              <option value="LOW">Low</option>
              <option value="MEDIUM">Medium</option>
              <option value="HIGH">High</option>
              <option value="CRITICAL">Critical</option>
            </select>
          </div>

          {!readOnly && (<>
          {/* Multi-Select Helper */}
          <button
            onClick={selectedTaskIds.size > 0 && selectedTaskIds.size === filteredTasks.length ? handleClearSelection : handleSelectAllVisible}
            className="text-xs px-2.5 py-1.5 rounded-lg border border-slate-200 bg-slate-50 hover:bg-slate-100 text-slate-600 font-semibold"
          >
            {selectedTaskIds.size > 0 && selectedTaskIds.size === filteredTasks.length ? 'Clear selection' : 'Select all'}
          </button>
          </>)}

          {(searchQuery || filterAssignee !== 'ALL' || filterPriority !== 'ALL' || filterAutonomousOnly || filterAtRiskOnly
            || filterWhen !== 'ALL' || filterPhase !== 'ALL' || filterFeature !== 'ALL') && (
            <button
              onClick={() => {
                setFilterWhen('ALL');
                setFilterPhase('ALL');
                setFilterFeature('ALL');
                setSearchQuery('');
                setFilterAssignee('ALL');
                setFilterPriority('ALL');
                setFilterAutonomousOnly(false);
                setFilterAtRiskOnly(false);
              }}
              className="text-xs text-purple-600 hover:text-purple-700 font-semibold px-1.5 py-1 transition-colors"
            >
              Reset
            </button>
          )}
        </div>
      </div>

      {/* Plan bar: what to work on now, and where each phase stands */}
      {(hasSchedule || phases.length > 0) && (
        <div className="px-4 sm:px-7 py-2.5 border-b border-rule flex flex-col gap-2">
          <div className="flex flex-wrap items-center gap-2">
            {hasSchedule && (
              <div className="flex rounded-lg border border-slate-200 p-0.5 bg-slate-50" role="group" aria-label="When">
                {([['ALL', 'All tasks'], ['TODAY', 'Today'], ['WEEK', 'This week'], ['OVERDUE', 'Late']] as const).map(([id, label]) => (
                  <button key={id} type="button" aria-pressed={filterWhen === id} onClick={() => setFilterWhen(id)}
                    className={`px-2.5 py-1 rounded-md text-xs font-medium ${filterWhen === id ? 'bg-white text-slate-900 shadow-xs' : 'text-slate-600 hover:text-slate-900'}`}>
                    {label}
                    {id !== 'ALL' && whenCounts[id] > 0 && (
                      <span className={`ml-1 ${id === 'OVERDUE' ? 'text-rose-600' : 'text-slate-400'}`}>{whenCounts[id]}</span>
                    )}
                  </button>
                ))}
              </div>
            )}
            {features.length > 0 && (
              <select aria-label="Feature" value={filterFeature} onChange={(e) => setFilterFeature(e.target.value)}
                className="px-2 py-1 rounded-lg border border-slate-200 bg-white text-xs text-slate-700 max-w-[14rem]">
                <option value="ALL">All features</option>
                {features.map((f) => <option key={f.id} value={f.id}>{f.name}</option>)}
              </select>
            )}
          </div>
          {phases.length > 0 && (
            <div className="flex gap-1.5 overflow-x-auto" role="group" aria-label="Phases">
              {phases.map((p) => {
                const inPhase = tasks.filter((t) => t.phase_id === p.id);
                const done = inPhase.filter((t) => t.status === 'DONE').length;
                const current = !!p.start_date && !!p.end_date && p.start_date <= today && p.end_date >= today;
                const selected = filterPhase === p.id;
                const pct = inPhase.length ? Math.round((100 * done) / inPhase.length) : 0;
                return (
                  <button key={p.id} type="button" aria-pressed={selected}
                    onClick={() => setFilterPhase(selected ? 'ALL' : p.id)}
                    className={`shrink-0 min-w-[9rem] text-left px-2.5 py-1.5 rounded-lg border text-xs ${
                      selected ? 'border-purple-600 bg-purple-50' : current ? 'border-purple-200 bg-white' : 'border-slate-200 bg-white hover:bg-slate-50'}`}>
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-medium text-slate-900 truncate">{p.name}</span>
                      {current && <span className="text-[11px] text-purple-700 font-medium">Now</span>}
                    </div>
                    <div className="text-[11px] text-slate-500">
                      {p.start_date ? `${fmtShort(p.start_date)} – ${fmtShort(p.end_date)} · ` : ''}{done}/{inPhase.length} done
                    </div>
                    <div className="mt-1 h-1 rounded-full bg-slate-100 overflow-hidden">
                      <div className="h-full bg-stage-task transition-[width] duration-500 ease-out" style={{ width: `${pct}%` }} />
                    </div>
                  </button>
                );
              })}
            </div>
          )}
        </div>
      )}

      {/* Empty State Banner if no tasks */}
      {tasks.length === 0 && (
        <div className="mx-5 mt-4 p-5 rounded-2xl bg-purple-50/90 border border-purple-200/80 flex flex-col sm:flex-row items-center justify-between gap-4 shadow-2xs">
          <div className="flex items-center space-x-3.5">
            <div className="w-10 h-10 rounded-lg bg-purple-600 text-white flex items-center justify-center shrink-0 shadow-purple-sm">
              <Sparkles className="w-5 h-5" />
            </div>
            <div>
              <h4 className="text-sm font-semibold text-slate-900">{readOnly ? 'Nothing assigned to you yet' : 'No tasks yet'}</h4>
              <p className="text-xs text-slate-500 font-normal">
                {readOnly ? 'Your tasks on this project show up here once the PM/PO plans them.' : 'Plan the project from a document in Plan, or add the first task yourself.'}
              </p>
            </div>
          </div>
          {!readOnly && <button
            onClick={() => onOpenCreateTask('TO_DO')}
            className="px-4 py-2 rounded-lg bg-purple-600 hover:bg-purple-700 text-white font-semibold text-xs shadow-purple-sm transition-all shrink-0"
          >
            Add a task
          </button>}
        </div>
      )}

      {/* Kanban Columns Horizontal Scroll Canvas */}
      <div className="flex-1 overflow-x-auto px-4 sm:px-7 pt-4 flex items-stretch pb-6">
        {COLUMNS.map((col) => {
          const colTasks = filteredTasks.filter((t) => t.status === col.status);
          return (
            <KanbanColumn
              key={col.status}
              status={col.status}
              title={col.title}
              badgeBg={col.badgeBg}
              badgeText={col.badgeText}
              dotColor={col.dotColor}
              tasks={colTasks}
              users={users}
              reconciliations={reconciliations}
              selectedTaskIds={selectedTaskIds}
              risksByTaskId={risksByTaskId}
              openBlockersByTaskId={openBlockersByTaskId}
              onToggleSelectTask={handleToggleSelectTask}
              onTaskClick={onTaskClick}
              onDropTask={onMoveTask}
              onAddTaskClick={onOpenCreateTask}
              readOnly={readOnly}
              onDecisionResolved={onTasksUpdated}
            />
          );
        })}
      </div>

      {/* Floating Bulk Operations Action Bar */}
      {selectedTaskIds.size > 0 && (
        <div className="absolute bottom-6 left-1/2 -translate-x-1/2 glass-dark text-white px-5 py-3 rounded-2xl shadow-elevated flex items-center space-x-4 z-40 border border-white/10 animate-in fade-in-0 slide-in-from-bottom-4 zoom-in-95 duration-200">
          <div className="flex items-center space-x-2 text-xs font-semibold pr-2 border-r border-slate-700">
            <span className="w-5 h-5 rounded-full bg-purple-500 text-white text-[11px] flex items-center justify-center">
              {selectedTaskIds.size}
            </span>
            <span>Tasks Selected</span>
          </div>

          <div className="flex items-center space-x-2 text-xs">
            {/* Reassign dropdown */}
            <select
              disabled={isBulkOperating}
              onChange={(e) => {
                if (e.target.value) handleBulkReassign(e.target.value);
              }}
              className="bg-slate-800 text-white border border-slate-700 rounded-lg px-2.5 py-1 text-xs focus:outline-none cursor-pointer"
            >
              <option value="">Reassign To...</option>
              {users.map((u) => (
                <option key={u.id} value={u.id}>{u.name}</option>
              ))}
            </select>

            {/* Reprioritize dropdown */}
            <select
              disabled={isBulkOperating}
              onChange={(e) => {
                if (e.target.value) handleBulkReprioritize(e.target.value as TaskPriority);
              }}
              className="bg-slate-800 text-white border border-slate-700 rounded-lg px-2.5 py-1 text-xs focus:outline-none cursor-pointer"
            >
              <option value="">Set Priority...</option>
              <option value="LOW">Low</option>
              <option value="MEDIUM">Medium</option>
              <option value="HIGH">High</option>
              <option value="CRITICAL">Critical</option>
            </select>

            {/* Move Status dropdown */}
            <select
              disabled={isBulkOperating}
              onChange={(e) => {
                if (e.target.value) handleBulkMove(e.target.value as TaskStatus);
              }}
              className="bg-slate-800 text-white border border-slate-700 rounded-lg px-2.5 py-1 text-xs focus:outline-none cursor-pointer"
            >
              <option value="">Move Column...</option>
              <option value="TO_DO">To Do</option>
              <option value="IN_REVIEW">In Review</option>
              <option value="DONE">Done</option>
            </select>

            {/* Delete button */}
            <button
              type="button"
              disabled={isBulkOperating}
              onClick={handleBulkDelete}
              className="px-3 py-1 rounded-lg bg-rose-600 hover:bg-rose-700 text-white font-semibold transition-colors flex items-center space-x-1"
            >
              <Trash2 className="w-3.5 h-3.5" />
              <span>Delete</span>
            </button>
          </div>

          <button
            type="button"
            onClick={handleClearSelection}
            className="text-slate-400 hover:text-white pl-2 border-l border-slate-700"
            title="Clear selection"
          >
            <X className="w-4 h-4" />
          </button>
        </div>
      )}
    </div>
  );
};
