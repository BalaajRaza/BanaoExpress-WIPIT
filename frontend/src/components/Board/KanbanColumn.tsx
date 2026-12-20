import React, { useState } from 'react';
import { Task, User, TaskStatus, Reconciliation, TaskRiskItem } from '../../types';
import { TaskCard } from './TaskCard';
import { Plus } from 'lucide-react';

interface KanbanColumnProps {
  status: TaskStatus;
  title: string;
  badgeBg: string;
  badgeText: string;
  dotColor: string;
  tasks: Task[];
  users: User[];
  reconciliations: Reconciliation[];
  selectedTaskIds?: Set<string>;
  risksByTaskId?: Map<string, TaskRiskItem>;
  openBlockersByTaskId?: Map<string, string[]>;
  onToggleSelectTask?: (taskId: string, e: React.MouseEvent) => void;
  onTaskClick: (task: Task) => void;
  onDropTask: (taskId: string, newStatus: TaskStatus) => void;
  onAddTaskClick: (status: TaskStatus) => void;
  onDecisionResolved?: () => void;
  /** Team members (not PM/PO) can look but not change anything. */
  readOnly?: boolean;
}

export const KanbanColumn: React.FC<KanbanColumnProps> = ({
  status,
  title,
  badgeBg,
  badgeText,
  dotColor: _dotColor,
  tasks,
  users,
  reconciliations,
  selectedTaskIds = new Set(),
  risksByTaskId = new Map(),
  openBlockersByTaskId = new Map(),
  onToggleSelectTask,
  onTaskClick,
  onDropTask,
  onAddTaskClick,
  readOnly = false,
  onDecisionResolved,
}) => {
  const [isDragOver, setIsDragOver] = useState(false);

  const handleDragOver = (e: React.DragEvent) => {
    e.preventDefault();
    setIsDragOver(true);
  };

  const handleDragLeave = () => {
    setIsDragOver(false);
  };

  const handleDrop = (e: React.DragEvent) => {
    e.preventDefault();
    setIsDragOver(false);
    const taskId = e.dataTransfer.getData('text/plain');
    if (taskId) {
      onDropTask(taskId, status);
    }
  };

  return (
    <section
      aria-label={`${title}, ${tasks.length} ${tasks.length === 1 ? 'task' : 'tasks'}`}
      onDragOver={handleDragOver}
      onDragLeave={handleDragLeave}
      onDrop={readOnly ? undefined : handleDrop}
      className={`flex-1 min-w-[17.5rem] flex flex-col max-h-full px-3.5 first:pl-0 last:pr-0 border-l border-rule first:border-l-0 transition-colors duration-200 ${
        isDragOver ? 'bg-violet-50/70' : ''}`}
    >
      {/* Column head: a band in the status colour, the name and its count */}
      <div className="shrink-0">
        <div className={`h-1.5 ${badgeBg} transition-[height] duration-200 ${isDragOver ? 'h-2.5' : ''}`} />
        <div className="mt-3 mb-3 flex items-start justify-between gap-2">
          <div className="min-w-0">
            <h2 className="flex items-baseline gap-2 text-[15px] font-extrabold text-ink">
              {title}
              <span className="mono text-[12px] font-medium text-slate-500 tnum">{tasks.length}</span>
            </h2>
            <p className="text-[12px] text-slate-500 truncate">{badgeText}</p>
          </div>
          {!readOnly && <button
            type="button"
            onClick={() => onAddTaskClick(status)}
            title={`Add a task to ${title}`}
            aria-label={`Add a task to ${title}`}
            className="p-1.5 rounded-md text-slate-500 hover:text-violet-700 hover:bg-violet-50 transition-colors"
          >
            <Plus className="w-4 h-4" />
          </button>}
        </div>
      </div>

      {/* Cards */}
      <div className={`flex-1 overflow-y-auto space-y-2.5 -mx-1 px-1 pb-4 rounded-lg ${isDragOver ? 'outline-dashed outline-2 outline-violet-400 outline-offset-2' : ''}`}>
        {tasks.map((task) => {
          const taskRecon = reconciliations.find((r) => r.task_id === task.id);
          const risk = risksByTaskId.get(task.id);
          const isSelected = selectedTaskIds.has(task.id);

          return (
            <TaskCard
              key={task.id}
              task={task}
              users={users}
              reconciliation={taskRecon}
              riskItem={risk}
              openBlockers={openBlockersByTaskId.get(task.id)}
              isSelected={isSelected}
              onToggleSelect={readOnly ? undefined : onToggleSelectTask}
              draggable={!readOnly}
              onClick={() => onTaskClick(task)}
              onDecisionResolved={onDecisionResolved}
            />
          );
        })}

        {tasks.length === 0 && (
          <div className="py-8 px-4 text-center rounded-lg border border-dashed border-slate-300 text-[12.5px] text-slate-500">
            {isDragOver ? 'Drop to move here' : 'Nothing here yet'}
          </div>
        )}

        {!readOnly && tasks.length > 0 && <button
          type="button"
          onClick={() => onAddTaskClick(status)}
          className="w-full py-2 rounded-lg text-slate-500 hover:text-violet-700 hover:bg-white text-[12.5px] font-semibold flex items-center justify-center gap-1.5 border border-dashed border-transparent hover:border-violet-300 transition-colors"
        >
          <Plus className="w-3.5 h-3.5" />
          Add task
        </button>}
      </div>
    </section>
  );
};
