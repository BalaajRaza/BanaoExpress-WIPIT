import React, { useEffect, useRef, useState } from 'react';
import { Repository, User, Project, canManage } from '../../types';
import { AlertCircle, Search, Plus, Settings, ChevronDown, FileText, Menu, RotateCw, Check } from 'lucide-react';
import { JobActivityIndicator } from '../Common/JobActivityIndicator';
import { Pop } from '../Common/Pop';
import { Avatar } from '../Common/ui';
import { AccountMenu } from './AccountMenu';

interface HeaderProps {
  projects: Project[];
  selectedProject: Project | null;
  onSelectProject: (project: Project) => void;
  onBackToProjects?: () => void;
  onOpenCreateProject: () => void;
  onOpenProjectSettings: () => void;

  repositories: Repository[];
  selectedRepo: Repository | null;
  users?: User[];
  currentUser?: User | null;
  onSignOut?: () => void;
  onUserUpdated?: (user: User) => void;
  onSelectRepo: (repo: Repository) => void;
  onScanRepo: () => void;
  isScanning: boolean;
  onOpenCreateTask?: () => void;
  onOpenPRDModal?: () => void;
  pendingReviewsCount: number;
  onOpenReviews: () => void;
  onOpenCommandPalette: () => void;
  onOpenMyTasks?: () => void;
  myTasksActive?: boolean;
  /** The notifications bell (rendered next to the account menu). */
  notifications?: React.ReactNode;
  /** Small screens: opens the section rail. */
  onOpenMenu?: () => void;
}

/** Closes a popover on an outside click or Escape. */
function useDismiss(open: boolean, close: () => void) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => { if (ref.current && !ref.current.contains(e.target as Node)) close(); };
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') close(); };
    document.addEventListener('mousedown', onDown);
    document.addEventListener('keydown', onKey);
    return () => { document.removeEventListener('mousedown', onDown); document.removeEventListener('keydown', onKey); };
  }, [open, close]);
  return ref;
}

export const Header: React.FC<HeaderProps> = ({
  projects,
  selectedProject,
  onSelectProject,
  onBackToProjects,
  onOpenCreateProject,
  onOpenProjectSettings,
  selectedRepo,
  users = [],
  currentUser,
  onSignOut,
  onUserUpdated,
  onScanRepo,
  isScanning,
  onOpenPRDModal,
  pendingReviewsCount,
  onOpenReviews,
  onOpenCommandPalette,
  onOpenMyTasks,
  myTasksActive,
  notifications,
  onOpenMenu,
}) => {
  const manager = canManage(selectedProject);
  const [switcherOpen, setSwitcherOpen] = useState(false);
  const [teamOpen, setTeamOpen] = useState(false);
  const switcherRef = useDismiss(switcherOpen, () => setSwitcherOpen(false));
  const activeUsers = users.filter((u) => u.is_active !== false);

  return (
    <header className="h-14 shrink-0 border-b border-rule glass sticky top-0 z-30 px-3 sm:px-7 flex items-center gap-2 sm:gap-3">
      {onOpenMenu && (
        <button type="button" onClick={onOpenMenu} aria-label="Open menu"
          className="lg:hidden -ml-1 p-2 rounded-lg text-slate-700 hover:bg-slate-100">
          <Menu className="w-5 h-5" />
        </button>
      )}

      {/* Where you are */}
      <nav aria-label="Breadcrumb" className="flex items-center gap-1.5 min-w-0 text-[14px]">
        {selectedProject || myTasksActive ? (
          <button type="button" onClick={onBackToProjects}
            className="text-slate-500 hover:text-ink transition-colors hidden sm:inline">Projects</button>
        ) : (
          <span className="font-bold text-ink">Projects <span className="mono text-[12px] font-normal text-slate-500 tnum">{projects.length}</span></span>
        )}
        {myTasksActive && !selectedProject && (
          <><span className="text-slate-300 hidden sm:inline">/</span><span className="font-bold text-ink">My tasks</span></>
        )}
        {selectedProject && (
          <>
            <span className="text-slate-300 hidden sm:inline">/</span>
            <div className="relative min-w-0" ref={switcherRef}>
              <button
                type="button"
                onClick={() => setSwitcherOpen((v) => !v)}
                aria-haspopup="menu"
                aria-expanded={switcherOpen}
                className="flex items-center gap-1 px-1.5 py-1 -mx-1.5 rounded-md font-bold text-ink hover:bg-slate-100 transition-colors min-w-0"
              >
                <span className="truncate max-w-[42vw] sm:max-w-[220px]">{selectedProject.name}</span>
                <ChevronDown className={`w-3.5 h-3.5 text-slate-500 shrink-0 transition-transform duration-200 ${switcherOpen ? 'rotate-180' : ''}`} />
              </button>

              <Pop open={switcherOpen} origin="top-left" role="menu" aria-label="Switch project"
                className="absolute left-0 top-full mt-2 w-72 glass rounded-xl border border-white/60 shadow-pop p-1.5 z-50">
                <div className="px-2.5 pt-1.5 pb-1 text-[11px] font-bold text-slate-500">
                  Switch project <span className="mono font-normal">{projects.length}</span>
                </div>
                <div className="max-h-64 overflow-y-auto">
                  {projects.map((proj) => {
                    const current = selectedProject.id === proj.id;
                    return (
                      <button key={proj.id} type="button" role="menuitem"
                        onClick={() => { onSelectProject(proj); setSwitcherOpen(false); }}
                        className={`w-full flex items-center gap-2 px-2.5 py-2 rounded-lg text-left text-[13.5px] transition-colors ${
                          current ? 'bg-violet-100 text-violet-900 font-bold' : 'text-slate-800 hover:bg-slate-100 font-medium'}`}>
                        <span className="truncate flex-1">{proj.name}</span>
                        {current && <Check className="w-4 h-4 text-violet-600 shrink-0" />}
                      </button>
                    );
                  })}
                </div>
                <div className="mt-1 pt-1 border-t border-slate-200/80">
                  <button type="button" role="menuitem" onClick={() => { setSwitcherOpen(false); onOpenCreateProject(); }}
                    className="w-full flex items-center gap-2 px-2.5 py-2 rounded-lg text-[13.5px] font-semibold text-violet-700 hover:bg-violet-50">
                    <Plus className="w-4 h-4" /> New project
                  </button>
                  {manager && (
                    <button type="button" role="menuitem" onClick={() => { setSwitcherOpen(false); onOpenProjectSettings(); }}
                      className="w-full flex items-center gap-2 px-2.5 py-2 rounded-lg text-[13.5px] font-medium text-slate-700 hover:bg-slate-100">
                      <Settings className="w-4 h-4 text-slate-500" /> Project settings
                    </button>
                  )}
                </div>
              </Pop>
            </div>
            {selectedRepo && (
              <span className="hidden xl:inline-flex items-center gap-1 ml-1 mono text-[11.5px] text-slate-500">
                {selectedRepo.default_branch}
                <button type="button" onClick={onScanRepo} disabled={isScanning} title="Check the repository for new commits"
                  aria-label="Check the repository for new commits"
                  className="p-1 rounded hover:bg-slate-100 hover:text-violet-700 disabled:opacity-50">
                  <RotateCw className={`w-3 h-3 ${isScanning ? 'animate-spin text-violet-600' : ''}`} />
                </button>
              </span>
            )}
          </>
        )}
      </nav>

      {/* Search: the command palette */}
      <button type="button" onClick={onOpenCommandPalette}
        className="hidden md:flex ml-2 lg:ml-5 w-[240px] lg:w-[320px] h-[34px] items-center gap-2 px-3 rounded-lg border border-[#DADAD5] bg-white/90 text-[13px] text-slate-500 hover:border-slate-400 hover:text-slate-700 transition-colors group">
        <Search className="w-3.5 h-3.5 group-hover:text-violet-600 transition-colors" />
        <span className="truncate">Search tasks, keys or people…</span>
        <kbd className="ml-auto mono text-[10.5px] px-1.5 py-px rounded border border-slate-200 text-slate-500">Ctrl K</kbd>
      </button>

      <div className="ml-auto flex items-center gap-1.5 sm:gap-2.5">
        <JobActivityIndicator projectId={manager ? selectedProject?.id : undefined} />

        <button type="button" onClick={onOpenCommandPalette} title="Search (Ctrl+K)" aria-label="Search"
          className="md:hidden p-2 rounded-lg text-slate-700 hover:bg-slate-100">
          <Search className="w-[18px] h-[18px]" />
        </button>

        {/* The team on this project: initials, with names and roles on hover */}
        {selectedProject && activeUsers.length > 0 && (
          <div className="relative hidden lg:block" onMouseEnter={() => setTeamOpen(true)} onMouseLeave={() => setTeamOpen(false)}>
            <div className="flex items-center -space-x-1.5 py-1 px-0.5 cursor-default" tabIndex={0}
              onFocus={() => setTeamOpen(true)} onBlur={() => setTeamOpen(false)} aria-label={`${activeUsers.length} people on this project`}>
              {activeUsers.slice(0, 3).map((u) => (
                <span key={u.id} className="ring-2 ring-white rounded-full"><Avatar name={u.name} size="md" /></span>
              ))}
              {activeUsers.length > 3 && (
                <span className="w-7 h-7 rounded-full ring-2 ring-white bg-slate-100 text-slate-700 mono text-[10.5px] flex items-center justify-center">
                  +{activeUsers.length - 3}
                </span>
              )}
            </div>
            <Pop open={teamOpen} className="absolute right-0 top-full mt-2 w-72 glass rounded-xl border border-white/60 shadow-pop p-2 z-50">
              <div className="px-2 pt-1 pb-2 flex items-baseline justify-between">
                <span className="text-[13px] font-bold text-ink">Team</span>
                <span className="mono text-[11px] text-slate-500">{activeUsers.length} active</span>
              </div>
              <ul className="max-h-60 overflow-y-auto">
                {activeUsers.map((u) => (
                  <li key={u.id} className="flex items-center gap-2.5 px-2 py-1.5 rounded-lg">
                    <Avatar name={u.name} size="md" />
                    <span className="min-w-0 flex-1">
                      <span className="block text-[13px] font-semibold text-ink truncate">{u.name}</span>
                      <span className="block text-[11.5px] text-slate-500 truncate">{u.email}</span>
                    </span>
                    <span className="mono text-[10.5px] text-violet-700">{u.role}</span>
                  </li>
                ))}
              </ul>
            </Pop>
          </div>
        )}

        {/* Matches waiting on a person (on the hub, only loaded for managers: App.tsx hubManager) */}
        {(manager || !selectedProject) && pendingReviewsCount > 0 && (
          <button type="button" onClick={onOpenReviews}
            className="flex items-center gap-1.5 h-9 px-3 rounded-lg bg-amber-50 border border-amber-200 text-amber-900 hover:bg-amber-100 transition-colors font-semibold text-[13px]">
            <AlertCircle className="w-4 h-4 text-amber-600" />
            <span className="tnum">{pendingReviewsCount}</span>
            <span className="hidden sm:inline">to review</span>
          </button>
        )}

        {onOpenMyTasks && (
          <button type="button" onClick={onOpenMyTasks} aria-pressed={myTasksActive}
            className={`hidden sm:flex items-center h-9 px-3.5 rounded-lg border-[1.5px] text-[13.5px] font-bold transition-colors ${
              myTasksActive ? 'border-violet-600 bg-violet-50 text-violet-800' : 'border-ink text-ink hover:bg-ink hover:text-white'}`}>
            My tasks
          </button>
        )}

        {selectedProject && manager && onOpenPRDModal ? (
          <button type="button" onClick={onOpenPRDModal} title="Add a PRD or spec on the Plan page"
            className="hidden sm:flex items-center gap-1.5 h-9 px-3.5 rounded-lg shiny-btn text-white text-[13.5px] font-bold shadow-purple-sm hover:shadow-purple-md">
            <FileText className="w-4 h-4" /> <span className="hidden md:inline">Add a document</span>
          </button>
        ) : !selectedProject && !myTasksActive ? (
          <button type="button" onClick={onOpenCreateProject}
            className="hidden sm:flex items-center gap-1.5 h-9 px-3.5 rounded-lg shiny-btn text-white text-[13.5px] font-bold shadow-purple-sm hover:shadow-purple-md">
            <Plus className="w-4 h-4" /> New project
          </button>
        ) : null}

        {notifications}

        {currentUser && onSignOut && onUserUpdated && (
          <AccountMenu user={currentUser} onSignOut={onSignOut} onUserUpdated={onUserUpdated} />
        )}
      </div>
    </header>
  );
};
