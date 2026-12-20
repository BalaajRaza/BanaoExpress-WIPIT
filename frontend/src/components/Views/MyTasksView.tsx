import React, { useEffect, useMemo, useState } from 'react';
import { ArrowLeft } from 'lucide-react';
import { api } from '../../services/api';
import { MyTaskItem } from '../../types';
import { fmtDay, fmtDays, todayIso } from '../Planning/usePlan';

interface Props {
  onOpenTask: (projectId: string, taskId: string) => void;
  /** Back to where My tasks was opened from (a project, or the project list). */
  onBack?: () => void;
  backLabel?: string;
}

type When = 'ALL' | 'TODAY' | 'WEEK' | 'LATE';

const STATUS_LABEL: Record<string, string> = {
  TO_DO: 'To do', IN_REVIEW: 'In review', DONE: 'Done',
};
const STATUS_DOT: Record<string, string> = {
  TO_DO: 'bg-blue-500', IN_REVIEW: 'bg-purple-500', DONE: 'bg-emerald-500',
};

function weekEnd(today: string): string {
  const [y, m, d] = today.split('-').map(Number);
  const dt = new Date(y, m - 1, d);
  const sunday = new Date(dt.getFullYear(), dt.getMonth(), dt.getDate() + (7 - ((dt.getDay() + 6) % 7)) - 1);
  return `${sunday.getFullYear()}-${String(sunday.getMonth() + 1).padStart(2, '0')}-${String(sunday.getDate()).padStart(2, '0')}`;
}

/** Everything assigned to you, across every project, sorted by what's due first. */
export const MyTasksView: React.FC<Props> = ({ onOpenTask, onBack, backLabel = 'Back' }) => {
  const [data, setData] = useState<{ projects: Array<{ id: string; name: string }>; tasks: MyTaskItem[] } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [when, setWhen] = useState<When>('ALL');
  const [projectIds, setProjectIds] = useState<string[]>([]);
  const [showDone, setShowDone] = useState(false);

  useEffect(() => {
    api.getMyTasks().then(setData).catch((e) => setError(e instanceof Error ? e.message : String(e)));
  }, []);

  const today = todayIso();
  const sunday = weekEnd(today);
  const isLate = (t: MyTaskItem) => t.status !== 'DONE' && !!t.planned_end && t.planned_end < today;
  const isToday = (t: MyTaskItem) => t.status !== 'DONE' && !!t.planned_start && t.planned_start <= today && (t.planned_end || t.planned_start) >= today;
  const isWeek = (t: MyTaskItem) => t.status !== 'DONE' && !!t.planned_start && t.planned_start <= sunday && (t.planned_end || t.planned_start) >= today;

  const tasks = data?.tasks || [];
  const inProjects = tasks.filter((t) => !projectIds.length || projectIds.includes(t.project_id));
  const counts = {
    TODAY: inProjects.filter((t) => isToday(t) || isLate(t)).length,
    WEEK: inProjects.filter((t) => isWeek(t) || isLate(t)).length,
    LATE: inProjects.filter(isLate).length,
  };

  const groups = useMemo(() => {
    const open = inProjects.filter((t) => t.status !== 'DONE')
      .filter((t) => when === 'ALL' || (when === 'TODAY' && (isToday(t) || isLate(t)))
        || (when === 'WEEK' && (isWeek(t) || isLate(t))) || (when === 'LATE' && isLate(t)))
      .sort((a, b) => (a.planned_end || '9999').localeCompare(b.planned_end || '9999'));
    const out: Array<{ label: string; items: MyTaskItem[]; tone?: string }> = [
      { label: 'Late', items: open.filter(isLate), tone: 'text-rose-700' },
      { label: 'Today', items: open.filter((t) => !isLate(t) && isToday(t)) },
      { label: 'Later this week', items: open.filter((t) => !isLate(t) && !isToday(t) && isWeek(t)) },
      { label: 'Coming up', items: open.filter((t) => !isLate(t) && !isWeek(t) && !!t.planned_start) },
      { label: 'Not scheduled', items: open.filter((t) => !t.planned_start && !isLate(t)) },
    ];
    return out.filter((g) => g.items.length);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [inProjects, when, today]);
  const done = inProjects.filter((t) => t.status === 'DONE');

  const toggleProject = (id: string) =>
    setProjectIds((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));

  return (
    <div className="flex-1 overflow-y-auto">
      <div className="w-full max-w-[1600px] mx-auto px-4 sm:px-7 pt-6 pb-12 flex flex-col gap-5">
        <header>
          {onBack && (
            <button type="button" onClick={onBack}
              className="mb-3 inline-flex items-center gap-1.5 text-sm font-medium text-slate-600 hover:text-purple-700">
              <ArrowLeft className="w-4 h-4" /> {backLabel}
            </button>
          )}
          <h1 className="text-[44px] sm:text-[64px] font-black tracking-[-0.035em] leading-[0.9] text-ink">My tasks</h1>
          <p className="text-[14px] text-slate-600 mt-3">Everything assigned to you, in every project, with what's due first.</p>
        </header>

        {error && <p role="alert" className="text-sm text-rose-700">{error}</p>}
        {!data && !error && <div className="space-y-3" aria-busy="true" aria-label="Loading your tasks">{[0, 1, 2, 3].map((i) => <div key={i} className="skeleton h-14" />)}</div>}

        {data && (
          <>
            <div className="flex flex-wrap items-center gap-2">
              <div className="flex rounded-lg border border-slate-200 p-0.5 bg-slate-50" role="group" aria-label="When">
                {([['ALL', 'All'], ['TODAY', 'Today'], ['WEEK', 'This week'], ['LATE', 'Late']] as const).map(([id, label]) => (
                  <button key={id} type="button" aria-pressed={when === id} onClick={() => setWhen(id)}
                    className={`px-3 py-1 rounded-md text-sm ${when === id ? 'bg-white text-slate-900 shadow-xs font-medium' : 'text-slate-600 hover:text-slate-900'}`}>
                    {label}
                    {id !== 'ALL' && counts[id] > 0 && <span className={`ml-1 ${id === 'LATE' ? 'text-rose-600' : 'text-slate-400'}`}>{counts[id]}</span>}
                  </button>
                ))}
              </div>
              {data.projects.length > 1 && (
                <div className="flex flex-wrap gap-1.5" role="group" aria-label="Projects">
                  {data.projects.map((p) => {
                    const on = projectIds.includes(p.id);
                    return (
                      <button key={p.id} type="button" aria-pressed={on} onClick={() => toggleProject(p.id)}
                        className={`px-2.5 py-1 rounded-full border text-xs ${on ? 'border-purple-600 bg-purple-50 text-purple-800' : 'border-slate-200 bg-white text-slate-600 hover:bg-slate-50'}`}>
                        {p.name}
                      </button>
                    );
                  })}
                </div>
              )}
            </div>

            {tasks.length === 0 && (
              <div className="p-8 rounded-xl border border-dashed border-slate-300 bg-white text-center text-sm text-slate-600">
                Nothing is assigned to you yet. Tasks show up here when a PM/PO plans work for you.
              </div>
            )}
            {tasks.length > 0 && groups.length === 0 && (
              <p className="text-sm text-slate-600">Nothing here for this filter.</p>
            )}

            {groups.map((g) => (
              <section key={g.label}>
                <h2 className={`text-sm font-semibold mb-2 ${g.tone || 'text-slate-900'}`}>{g.label} <span className="text-slate-400 font-normal">{g.items.length}</span></h2>
                <ul className="rounded-xl border border-slate-200 bg-white divide-y divide-slate-100">
                  {g.items.map((t) => <TaskRow key={t.id} task={t} late={isLate(t)} onOpen={() => onOpenTask(t.project_id, t.id)} />)}
                </ul>
              </section>
            ))}

            {done.length > 0 && (
              <section>
                <button type="button" onClick={() => setShowDone(!showDone)} aria-expanded={showDone}
                  className="text-sm text-slate-600 hover:text-slate-900">
                  {showDone ? 'Hide' : 'Show'} {done.length} done
                </button>
                {showDone && (
                  <ul className="mt-2 rounded-xl border border-slate-200 bg-white divide-y divide-slate-100">
                    {done.map((t) => <TaskRow key={t.id} task={t} late={false} onOpen={() => onOpenTask(t.project_id, t.id)} />)}
                  </ul>
                )}
              </section>
            )}
          </>
        )}
      </div>
    </div>
  );
};

const TaskRow: React.FC<{ task: MyTaskItem; late: boolean; onOpen: () => void }> = ({ task: t, late, onOpen }) => (
  <li>
    <button type="button" onClick={onOpen} className="w-full text-left px-4 py-3 flex items-start gap-3 hover:bg-slate-50">
      <span className={`mt-1.5 size-2 rounded-full shrink-0 ${STATUS_DOT[t.status] || 'bg-slate-300'}`} aria-hidden="true" />
      <span className="flex-1 min-w-0">
        <span className={`block text-sm ${t.status === 'DONE' ? 'text-slate-500 line-through' : 'text-slate-900'}`}>{t.title}</span>
        <span className="block text-xs text-slate-500 mt-0.5 truncate">
          {t.project_name}{t.phase_name ? ` · ${t.phase_name}` : ''}{t.feature_name ? ` · ${t.feature_name}` : ''} · {STATUS_LABEL[t.status] || t.status}
        </span>
      </span>
      <span className="text-right shrink-0">
        <span className={`block text-xs font-medium ${late ? 'text-rose-600' : 'text-slate-700'}`}>
          {t.planned_end ? `${late ? 'Was due' : 'Due'} ${fmtDay(t.planned_end)}` : 'No date'}
        </span>
        {t.estimate_days ? <span className="block text-[11px] text-slate-400">{fmtDays(t.estimate_days)}</span> : null}
      </span>
    </button>
  </li>
);
