import React, { useLayoutEffect, useRef, useState } from 'react';
import { ArrowLeft, Settings, X } from 'lucide-react';
import { Repository, Project, canManage } from '../../types';
import { usePresence } from '../Common/Pop';

export type ActiveTab =
  | 'init'
  | 'matrix'
  | 'board'
  | 'code'
  | 'reviews'
  | 'activity'
  | 'analytics'
  | 'repos'
  | 'team'
  | 'overview'
  | 'prd'
  | 'commits'
  | 'audit'
  | 'my-progress';

/** What each section holds, shown beside its name so the rail doubles as a table of contents. */
export interface RailCounts {
  tasks?: number;
  commits?: number;
  reviews?: number;
  progress?: number | null;
  activity?: number;
  team?: number;
  repos?: number;
}

interface SidebarProps {
  activeTab: ActiveTab;
  onSelectTab: (tab: ActiveTab) => void;
  pendingReviewsCount: number;
  selectedRepo: Repository | null;
  selectedProject?: Project | null;
  onOpenBatchAddTeam: () => void;
  onOpenProjectSettings?: () => void;
  onBackToProjects?: () => void;
  counts?: RailCounts;
  /** Hub views (no project open). */
  projects?: Project[];
  view?: 'projects' | 'my-tasks' | 'project';
  onOpenMyTasks?: () => void;
  onSelectProject?: (project: Project) => void;
  /** Small screens: the rail slides in over the page. */
  mobileOpen?: boolean;
  onCloseMobile?: () => void;
}

interface RailItem { id: string; label: string; count?: React.ReactNode; alert?: boolean; onClick: () => void; active: boolean }

const n = (value?: number | null) => (value === undefined || value === null ? undefined : value);

/** The black rail: the wordmark, then every section of the open project with its size. */
const RailBody: React.FC<SidebarProps & { onNavigate?: () => void }> = ({
  activeTab, onSelectTab, pendingReviewsCount, selectedRepo, selectedProject, onOpenProjectSettings,
  onBackToProjects, counts = {}, projects = [], view = 'project', onOpenMyTasks, onSelectProject, onNavigate,
}) => {
  const manager = canManage(selectedProject);
  const go = (fn: () => void) => () => { fn(); onNavigate?.(); };

  const isActive = (id: ActiveTab) => {
    if (activeTab === id) return true;
    if (id === 'init' && (activeTab === 'prd' || activeTab === 'matrix')) return true;
    // 'overview' renders the Progress page (App.tsx), as do the commit log and audit views.
    if (id === 'analytics' && (activeTab === 'overview' || activeTab === 'commits' || activeTab === 'audit')) return true;
    return false;
  };
  const tab = (id: ActiveTab, label: string, count?: React.ReactNode, alert?: boolean): RailItem => ({
    id, label, count, alert, onClick: go(() => onSelectTab(id)), active: view === 'project' && isActive(id),
  });

  let main: RailItem[];
  let workspace: RailItem[] = [];
  if (!selectedProject || view !== 'project') {
    main = [
      { id: 'projects', label: 'Projects', count: projects.length, onClick: go(() => onBackToProjects?.()), active: view === 'projects' },
      { id: 'my-tasks', label: 'My tasks', onClick: go(() => onOpenMyTasks?.()), active: view === 'my-tasks' },
    ];
    workspace = projects.slice(0, 8).map((p) => ({
      id: `p-${p.id}`, label: p.name, onClick: go(() => onSelectProject?.(p)), active: false,
    }));
  } else if (manager) {
    main = [
      tab('init', 'Plan', '5 steps'),
      tab('board', 'Board', n(counts.tasks)),
      tab('code', 'Code', n(counts.commits)),
      tab('reviews', 'Reviews', pendingReviewsCount, pendingReviewsCount > 0),
      tab('analytics', 'Progress', counts.progress === null || counts.progress === undefined ? undefined : `${counts.progress}%`),
      tab('activity', 'Activity', n(counts.activity)),
    ];
    workspace = [tab('team', 'Team', n(counts.team)), tab('repos', 'Repositories', n(counts.repos))];
  } else {
    main = [
      tab('board', 'My tasks here', n(counts.tasks)),
      tab('my-progress', 'Progress', counts.progress === null || counts.progress === undefined ? undefined : `${counts.progress}%`),
    ];
    workspace = [tab('team', 'Team', n(counts.team))];
  }

  return (
    <div className="flex flex-col h-full">
      <button
        type="button"
        onClick={go(() => onBackToProjects?.())}
        className="flex items-center gap-2 px-5 pt-5 pb-6 text-left group"
        title="All projects"
      >
        <img src="/WIPIT_logo.png" alt="" className="h-6 w-auto object-contain transition-transform duration-300 ease-out group-hover:-rotate-6" />
        <span className="text-[22px] font-black tracking-[-0.02em] text-white leading-none">
          WIPit<span className="text-violet-500">.</span>
        </span>
      </button>

      {selectedProject && view === 'project' && (
        <div className="px-5 pb-5">
          {onBackToProjects && (
            <button type="button" onClick={go(onBackToProjects)}
              className="group flex items-center gap-1.5 text-[12px] font-semibold text-[#8A8A94] hover:text-white transition-colors">
              <ArrowLeft className="w-3.5 h-3.5 transition-transform duration-200 group-hover:-translate-x-0.5" />
              All projects
            </button>
          )}
          <div className="mt-2 flex items-start gap-2">
            <div className="min-w-0 flex-1">
              <div className="text-[17px] font-extrabold text-white leading-tight tracking-[-0.01em] break-words">
                {selectedProject.name}
              </div>
              <div className="mt-1 mono text-[11px] text-[#8A8A94] truncate">
                {selectedRepo ? `${selectedRepo.name} · ${selectedRepo.default_branch}` : 'No repository yet'}
              </div>
            </div>
            {manager && onOpenProjectSettings && (
              <button type="button" onClick={go(onOpenProjectSettings)} title="Project settings" aria-label="Project settings"
                className="mt-0.5 p-1.5 rounded-md text-[#8A8A94] hover:text-white hover:bg-white/10 transition-colors">
                <Settings className="w-4 h-4" />
              </button>
            )}
          </div>
        </div>
      )}

      <nav className="flex-1 overflow-y-auto rail-scroll pb-4" aria-label="Sections">
        <RailList items={main} />
        {workspace.length > 0 && (
          <>
            <div className="px-5 pt-5 pb-1.5 text-[11px] font-bold text-[#8A8A94]">
              {selectedProject && view === 'project' ? 'Workspace' : 'Open a project'}
            </div>
            <RailList items={workspace} quiet={!selectedProject || view !== 'project'} />
          </>
        )}
      </nav>

      <div className="px-5 py-4 border-t border-white/10 text-[11.5px] leading-snug text-[#8A8A94]">
        <kbd className="mono text-[10.5px] px-1.5 py-0.5 rounded border border-white/15 text-[#C9C9D1]">Ctrl K</kbd>
        <span className="ml-2">search everything</span>
      </div>
    </div>
  );
};

/** Rows with a violet marker that slides to the active one. */
const RailList: React.FC<{ items: RailItem[]; quiet?: boolean }> = ({ items, quiet }) => {
  const listRef = useRef<HTMLUListElement>(null);
  const [marker, setMarker] = useState<{ top: number; height: number } | null>(null);
  const activeIndex = items.findIndex((i) => i.active);

  useLayoutEffect(() => {
    const list = listRef.current;
    if (!list || activeIndex < 0) { setMarker(null); return; }
    const row = list.children[activeIndex + 1] as HTMLElement | undefined; // +1: the marker is the first child
    if (row) setMarker({ top: row.offsetTop, height: row.offsetHeight });
  }, [activeIndex, items.length]);

  return (
    <ul ref={listRef} className="relative">
      <li aria-hidden
        className="absolute left-0 right-0 bg-violet-600 transition-[transform,height,opacity] duration-300 ease-out pointer-events-none"
        style={{ transform: `translateY(${marker?.top ?? 0}px)`, height: marker?.height ?? 0, opacity: marker ? 1 : 0, top: 0 }} />
      {items.map((item) => (
        <li key={item.id} className="relative">
          <button
            type="button"
            onClick={item.onClick}
            aria-current={item.active ? 'page' : undefined}
            className={`w-full flex items-baseline gap-3 px-5 py-[9px] text-left transition-colors duration-200 ${
              item.active ? 'text-white' : quiet ? 'text-[#B9B9C2] hover:text-white hover:bg-white/5' : 'text-[#C9C9D1] hover:text-white hover:bg-white/5'
            } ${quiet ? 'text-[13.5px] font-medium' : 'text-[15px] font-semibold'}`}
          >
            <span className="truncate min-w-0">{item.label}</span>
            {item.count !== undefined && (
              <span className={`ml-auto shrink-0 mono text-[12px] tnum ${
                item.active ? 'text-violet-200' : item.alert ? 'text-amber-300' : 'text-[#8A8A94]'}`}>
                {item.alert && !item.active && <span className="inline-block w-1.5 h-1.5 rounded-full bg-amber-400 mr-1.5 align-middle animate-pulse" />}
                {item.count}
              </span>
            )}
          </button>
        </li>
      ))}
    </ul>
  );
};

export const Sidebar: React.FC<SidebarProps> = (props) => {
  const { mounted, state } = usePresence(Boolean(props.mobileOpen), 280);
  return (
    <>
      <aside className="hidden lg:flex w-[212px] shrink-0 bg-ink text-[#B9B9C2] select-none">
        <div className="w-full"><RailBody {...props} /></div>
      </aside>
      {mounted && (
        <div className="lg:hidden fixed inset-0 z-50" role="dialog" aria-modal="true" aria-label="Sections">
          <div data-state={state} className="scrim absolute inset-0 bg-ink/40 backdrop-blur-[2px]" onClick={props.onCloseMobile} />
          <aside data-state={state}
            className="absolute left-0 top-0 bottom-0 w-[260px] bg-ink text-[#B9B9C2] shadow-elevated transition-transform duration-300 ease-out data-[state=closed]:-translate-x-full">
            <button type="button" onClick={props.onCloseMobile} aria-label="Close menu"
              className="absolute right-3 top-4 p-1.5 rounded-md text-[#8A8A94] hover:text-white hover:bg-white/10">
              <X className="w-4 h-4" />
            </button>
            <RailBody {...props} onNavigate={props.onCloseMobile} />
          </aside>
        </div>
      )}
    </>
  );
};
