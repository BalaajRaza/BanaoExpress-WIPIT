import React, { useEffect, useState } from 'react';
import { CalendarRange, CheckCircle2, FileSearch, History, LayoutGrid, ListChecks, MessageSquareReply } from 'lucide-react';
import { api } from '../../services/api';
import { PlanHistoryItem, PlanSnapshot, WorkScope } from '../../types';

export type HistoryStage = 'UNDERSTAND' | 'TIMELINE' | 'FEATURES' | 'TASKS';

interface Props {
  scope: WorkScope;
  snapshot: PlanSnapshot | null;
  onOpen: (stage: HistoryStage) => void;
}

const WHEN = new Intl.DateTimeFormat(undefined, { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' });
const DAY = new Intl.DateTimeFormat(undefined, { day: 'numeric', month: 'short', year: 'numeric' });
const when = (iso?: string | null) => (iso ? WHEN.format(new Date(iso.endsWith('Z') || iso.includes('+') ? iso : `${iso}Z`)) : '');
const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? '' : 's'}`;

function describe(item: PlanHistoryItem): { icon: React.ElementType; text: string; detail?: string; stage: HistoryStage } {
  const d = item.data || {};
  switch (item.type) {
    case 'plan_understood':
      return { icon: FileSearch, stage: 'UNDERSTAND', text: `Read the documents: ${plural(Number(d.capabilities || 0), 'capability')} found` };
    case 'plan_questions_answered':
      return {
        icon: MessageSquareReply, stage: 'UNDERSTAND', text: `Answered ${plural(Number(d.answered || 0), 'open question')}`,
        detail: (d.changed || []).length ? `Updated: ${(d.changed as string[]).join(', ')}` : undefined,
      };
    case 'plan_timeline_confirmed':
      return {
        icon: CalendarRange, stage: 'TIMELINE',
        text: `Timeline set${d.deadline ? `: until ${DAY.format(new Date(`${d.deadline}T00:00:00`))}` : ''}${d.phases ? `, ${plural(Number(d.phases), 'phase')}` : ''}`,
      };
    case 'plan_features_generated':
      return {
        icon: LayoutGrid, stage: 'FEATURES',
        text: `Planned ${plural(Number(d.features || 0), 'feature')} in ${plural(Number(d.phases || 0), 'phase')}`,
        detail: d.guidance ? `Your guidance: “${d.guidance}”` : undefined,
      };
    case 'plan_tasks_generated':
      return {
        icon: ListChecks, stage: 'TASKS',
        text: `Broke features into ${plural(Number(d.tasks || 0), 'task')}${d.failed ? ` (${d.failed} feature${d.failed === 1 ? '' : 's'} failed)` : ''}`,
        detail: d.guidance ? `Your guidance: “${d.guidance}”` : undefined,
      };
    case 'plan_committed':
      return { icon: CheckCircle2, stage: 'TASKS', text: `Added ${plural(Number(d.tasks || 0), 'task')} to the board` };
    default:
      return { icon: History, stage: 'UNDERSTAND', text: item.type.replace(/^plan_/, '').replace(/_/g, ' ') };
  }
}

/**
 * What happened to this plan, so it can be revisited after its tasks are on the board: each entry opens the step
 * it changed, where the result is still shown.
 */
export const PlanHistory: React.FC<Props> = ({ scope, snapshot, onOpen }) => {
  const [items, setItems] = useState<PlanHistoryItem[] | null>(null);
  const info = snapshot?.plan;
  const stamp = `${info?.brief_status}|${info?.timeline_confirmed}|${snapshot?.features.length}|${info?.tasks_on_board}|${JSON.stringify(info?.brief && 'answered_questions' in info.brief ? info.brief.answered_questions?.length : 0)}`;

  useEffect(() => {
    let alive = true;
    api.getPlanHistory(scope).then((h) => alive && setItems(h)).catch(() => alive && setItems([]));
    return () => { alive = false; };
  }, [scope.project_id, scope.draft_id, stamp]); // eslint-disable-line react-hooks/exhaustive-deps

  const onBoard = info?.tasks_on_board || 0;
  // Plans launched from onboarding reach the board without a "committed" entry: show it from the board itself.
  const rows = [...(items || [])];
  if (onBoard && info?.added_to_board_at && !rows.some((r) => r.type === 'plan_committed')) {
    rows.unshift({ id: -1, type: 'plan_committed', at: info.added_to_board_at, data: { tasks: onBoard } });
  }
  if (!onBoard && rows.length === 0) return null;

  return (
    <div className="flex flex-col gap-2">
      {onBoard > 0 && (
        <div className="p-3 rounded-xl border border-emerald-200 bg-emerald-50 text-sm text-emerald-900 flex items-start gap-2.5">
          <CheckCircle2 className="w-4 h-4 mt-0.5 shrink-0 text-emerald-600" />
          <div>
            <span className="font-medium">This plan is on the board</span>: {plural(onBoard, 'task')}
            {info?.added_to_board_at ? `, added ${when(info.added_to_board_at)}` : ''}. Every step below still shows what
            was decided. Open any of them to review it or plan more; work already on the board is changed on the board.
          </div>
        </div>
      )}
      {rows.length > 0 && (
        <details className="rounded-xl border border-slate-200 bg-white">
          <summary className="px-3.5 py-2.5 text-sm font-medium text-slate-800 cursor-pointer select-none flex items-center gap-2">
            <History className="w-4 h-4 text-purple-600" /> Planning history
            <span className="text-xs font-normal text-slate-500">({rows.length})</span>
          </summary>
          <ol className="px-3.5 pb-3 flex flex-col">
            {rows.map((r) => {
              const { icon: Icon, text, detail, stage } = describe(r);
              return (
                <li key={`${r.id}-${r.type}`} className="relative pl-6 py-1.5 border-l border-slate-200 ml-2">
                  <Icon className="w-3.5 h-3.5 absolute -left-[7.5px] top-2.5 bg-white text-purple-600" aria-hidden="true" />
                  <button type="button" onClick={() => onOpen(stage)} className="text-left group">
                    <span className="text-sm text-slate-800 group-hover:text-purple-800 group-hover:underline">{text}</span>
                    <span className="ml-2 text-xs text-slate-500">{when(r.at)}</span>
                    {detail && <span className="block text-xs text-slate-600 mt-0.5 line-clamp-2">{detail}</span>}
                  </button>
                </li>
              );
            })}
          </ol>
        </details>
      )}
    </div>
  );
};
