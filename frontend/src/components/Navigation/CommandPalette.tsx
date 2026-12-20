import React, { useState, useEffect, useRef, useMemo } from 'react';
import { 
  Search, 
  Sparkles, 
  CheckSquare, 
  GitCommit, 
  Users, 
  FolderGit2, 
  Activity, 
  LayoutDashboard, 
  Code2, 
  AlertCircle, 
  Plus, 
  Settings,
  Layers,
  RotateCw
} from 'lucide-react';
import { Task, Commit, User, Project } from '../../types';
import { ActiveTab } from '../Layout/Sidebar';
import { plainText } from '../../utils/plainText';

interface CommandPaletteProps {
  isOpen: boolean;
  onClose: () => void;
  tasks: Task[];
  commits: Commit[];
  users: User[];
  projects: Project[];
  selectedProject: Project | null;
  onSelectTask: (taskId: string) => void;
  onNavigateToTab: (tab: ActiveTab) => void;
  onOpenCreateTask: () => void;
  onOpenCreateProject: () => void;
  onOpenProjectSettings: () => void;
  onSelectProject: (project: Project) => void;
  onScanRepo: () => void;
  onOpenPRDModal?: () => void;
}

export const CommandPalette: React.FC<CommandPaletteProps> = ({
  isOpen,
  onClose,
  tasks,
  commits,
  users,
  projects,
  selectedProject,
  onSelectTask,
  onNavigateToTab,
  onOpenCreateTask,
  onOpenCreateProject,
  onOpenProjectSettings,
  onSelectProject,
  onScanRepo,
  onOpenPRDModal
}) => {
  const [query, setQuery] = useState('');
  const [selectedIndex, setSelectedIndex] = useState(0);
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (isOpen) {
      setQuery('');
      setSelectedIndex(0);
      setTimeout(() => inputRef.current?.focus(), 50);
    }
  }, [isOpen]);

  // Compute matched items
  const filteredItems = useMemo(() => {
    const q = query.trim().toLowerCase();

    const actions = [
      {
        id: 'action-create-task',
        type: 'ACTION' as const,
        title: 'Create New Task',
        subtitle: 'Add a new story or task to current project',
        icon: Plus,
        shortcut: 'Ctrl+N',
        run: () => { onClose(); onOpenCreateTask(); }
      },
      {
        id: 'action-create-project',
        type: 'ACTION' as const,
        title: 'Create New Project',
        subtitle: 'Initialize a new multi-project workspace',
        icon: Sparkles,
        run: () => { onClose(); onOpenCreateProject(); }
      },
      {
        id: 'action-project-settings',
        type: 'ACTION' as const,
        title: 'Project Settings',
        subtitle: `Configure thresholds and branch for ${selectedProject?.name || 'project'}`,
        icon: Settings,
        run: () => { onClose(); onOpenProjectSettings(); }
      },
      {
        id: 'action-scan-repo',
        type: 'ACTION' as const,
        title: 'Scan Repository',
        subtitle: 'Poll Git repository for new commits now',
        icon: RotateCw,
        run: () => { onClose(); onScanRepo(); }
      },
      ...(onOpenPRDModal ? [{
        id: 'action-ingest-prd',
        type: 'ACTION' as const,
        title: 'Import requirements',
        subtitle: 'Turn requirements into tasks on the board',
        icon: Layers,
        run: () => { onClose(); onOpenPRDModal(); }
      }] : [])
    ].filter(a => !q || a.title.toLowerCase().includes(q) || a.subtitle.toLowerCase().includes(q));

    const navigation = [
      { id: 'nav-board', title: 'Autonomous Kanban Board', tab: 'board' as ActiveTab, icon: LayoutDashboard },
      { id: 'nav-code', title: 'Code', tab: 'code' as ActiveTab, icon: Code2 },
      { id: 'nav-reviews', title: 'Reviews', tab: 'reviews' as ActiveTab, icon: AlertCircle },
      { id: 'nav-matrix', title: 'Requirements & Backlog Review', tab: 'matrix' as ActiveTab, icon: Layers },
      { id: 'nav-init', title: 'Project Genesis / Sprint Init', tab: 'init' as ActiveTab, icon: Sparkles },
      { id: 'nav-team', title: 'Team Members & Affinity', tab: 'team' as ActiveTab, icon: Users },
      { id: 'nav-repos', title: 'Repositories & Hooks', tab: 'repos' as ActiveTab, icon: FolderGit2 },
      { id: 'nav-analytics', title: 'Analytics & Observer Health', tab: 'analytics' as ActiveTab, icon: Activity },
    ].filter(n => !q || n.title.toLowerCase().includes(q));

    // Matching Projects
    const matchedProjects = projects.filter(p =>
      q && (p.name.toLowerCase().includes(q) || (p.description && p.description.toLowerCase().includes(q)) || p.archetype.toLowerCase().includes(q))
    );

    // Matching Tasks (limit to 6)
    const matchedTasks = tasks.filter(t =>
      q && (t.title.toLowerCase().includes(q) || (t.description && t.description.toLowerCase().includes(q)) || t.status.toLowerCase().includes(q) || t.id.toLowerCase().includes(q))
    ).slice(0, 6);

    // Matching Commits (limit to 5)
    const matchedCommits = commits.filter(c =>
      q && (c.message.toLowerCase().includes(q) || c.sha.toLowerCase().startsWith(q) || c.author_name.toLowerCase().includes(q))
    ).slice(0, 5);

    // Matching Users (limit to 4)
    const matchedUsers = users.filter(u =>
      q && (u.name.toLowerCase().includes(q) || u.email.toLowerCase().includes(q) || u.role.toLowerCase().includes(q))
    ).slice(0, 4);

    return {
      actions,
      navigation,
      projects: matchedProjects,
      tasks: matchedTasks,
      commits: matchedCommits,
      users: matchedUsers,
    };
  }, [query, tasks, commits, users, projects, selectedProject, onOpenCreateTask, onOpenCreateProject, onOpenProjectSettings, onScanRepo, onOpenPRDModal, onClose]);

  // Flattened array for keyboard arrow navigation
  const flatItems = useMemo(() => {
    const list: Array<{ id: string; select: () => void }> = [];

    filteredItems.actions.forEach(a => list.push({ id: a.id, select: a.run }));
    filteredItems.projects.forEach(p => list.push({ id: `proj-${p.id}`, select: () => { onClose(); onSelectProject(p); } }));
    filteredItems.tasks.forEach(t => list.push({ id: `task-${t.id}`, select: () => { onClose(); onSelectTask(t.id); } }));
    filteredItems.navigation.forEach(n => list.push({ id: n.id, select: () => { onClose(); onNavigateToTab(n.tab); } }));
    filteredItems.commits.forEach(c => list.push({ id: `commit-${c.sha}`, select: () => { onClose(); onNavigateToTab('commits'); } }));
    filteredItems.users.forEach(u => list.push({ id: `user-${u.id}`, select: () => { onClose(); onNavigateToTab('team'); } }));

    return list;
  }, [filteredItems, onClose, onSelectProject, onSelectTask, onNavigateToTab]);

  useEffect(() => {
    setSelectedIndex(0);
  }, [query]);

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === 'ArrowDown') {
      e.preventDefault();
      setSelectedIndex(prev => (prev + 1) % Math.max(1, flatItems.length));
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      setSelectedIndex(prev => (prev - 1 + flatItems.length) % Math.max(1, flatItems.length));
    } else if (e.key === 'Enter') {
      e.preventDefault();
      if (flatItems[selectedIndex]) {
        flatItems[selectedIndex].select();
      }
    } else if (e.key === 'Escape') {
      e.preventDefault();
      onClose();
    }
  };

  if (!isOpen) return null;

  return (
    <div 
      className="fixed inset-0 z-[70] bg-slate-900/30 flex items-start justify-center pt-[12vh] px-4"
      role="dialog" aria-modal="true" aria-label="Search"
      onClick={onClose}
    >
      <div 
        className="w-full max-w-2xl glass rounded-2xl shadow-pop border border-white/60 overflow-hidden flex flex-col max-h-[70vh]"
        onClick={e => e.stopPropagation()}
      >
        {/* Search Input Bar */}
        <div className="flex items-center px-5 py-4 border-b border-slate-200/70">
          <Search className="w-5 h-5 text-purple-600 shrink-0 mr-3" />
          <input
            ref={inputRef}
            type="text"
            value={query}
            onChange={e => setQuery(e.target.value)}
            onKeyDown={handleKeyDown}
            placeholder="Search tasks, keys, commits, people or actions"
            className="w-full bg-transparent text-[17px] text-ink placeholder:text-slate-500 focus:outline-none font-semibold"
          />
          <div className="flex items-center space-x-1.5 ml-2">
            <span className="text-[11px] font-mono px-2 py-0.5 rounded bg-slate-200/80 text-slate-600 font-semibold">
              ESC
            </span>
          </div>
        </div>

        {/* Results Stream */}
        <div className="flex-1 overflow-y-auto p-2 space-y-4">
          {/* Quick Actions */}
          {filteredItems.actions.length > 0 && (
            <div>
              <div className="text-[11px] font-semibold text-slate-400 px-3 py-1">
                Quick Actions
              </div>
              <div className="space-y-0.5">
                {filteredItems.actions.map(action => {
                  const itemIndex = flatItems.findIndex(i => i.id === action.id);
                  const isSelected = itemIndex === selectedIndex;
                  const Icon = action.icon;
                  return (
                    <div
                      key={action.id}
                      onClick={action.run}
                      onMouseEnter={() => setSelectedIndex(itemIndex)}
                      className={`flex items-center justify-between px-3 py-2 rounded-xl cursor-pointer text-xs transition-colors ${
                        isSelected ? 'bg-purple-50 text-purple-900 font-semibold' : 'text-slate-700 hover:bg-slate-50'
                      }`}
                    >
                      <div className="flex items-center space-x-2.5 min-w-0">
                        <div className={`w-6 h-6 rounded-lg flex items-center justify-center ${isSelected ? 'bg-purple-600 text-white' : 'bg-slate-100 text-slate-600'}`}>
                          <Icon className="w-3.5 h-3.5" />
                        </div>
                        <div className="truncate">
                          <span className="font-semibold text-slate-800">{action.title}</span>
                          <span className="text-[11px] text-slate-400 font-normal ml-2">{action.subtitle}</span>
                        </div>
                      </div>
                      {action.shortcut && (
                        <span className="text-[11px] font-mono px-2 py-0.5 rounded bg-slate-100 text-slate-500 font-semibold">
                          {action.shortcut}
                        </span>
                      )}
                    </div>
                  );
                })}
              </div>
            </div>
          )}

          {/* Projects */}
          {filteredItems.projects.length > 0 && (
            <div>
              <div className="text-[11px] font-semibold text-slate-400 px-3 py-1">
                Projects
              </div>
              <div className="space-y-0.5">
                {filteredItems.projects.map(proj => {
                  const itemIndex = flatItems.findIndex(i => i.id === `proj-${proj.id}`);
                  const isSelected = itemIndex === selectedIndex;
                  return (
                    <div
                      key={proj.id}
                      onClick={() => { onClose(); onSelectProject(proj); }}
                      onMouseEnter={() => setSelectedIndex(itemIndex)}
                      className={`flex items-center justify-between px-3 py-2 rounded-xl cursor-pointer text-xs transition-colors ${
                        isSelected ? 'bg-purple-50 text-purple-900 font-semibold' : 'text-slate-700 hover:bg-slate-50'
                      }`}
                    >
                      <div className="flex items-center space-x-2.5 min-w-0">
                        <Sparkles className="w-4 h-4 text-purple-600 shrink-0" />
                        <span className="truncate font-semibold text-slate-800">{proj.name}</span>
                        <span className="text-[11px] px-1.5 py-0.5 rounded bg-purple-100 text-purple-700 font-semibold">
                          {proj.archetype}
                        </span>
                      </div>
                      <span className="text-[11px] text-slate-400">Switch Workspace →</span>
                    </div>
                  );
                })}
              </div>
            </div>
          )}

          {/* Tasks */}
          {filteredItems.tasks.length > 0 && (
            <div>
              <div className="text-[11px] font-semibold text-slate-400 px-3 py-1">
                Tasks ({filteredItems.tasks.length})
              </div>
              <div className="space-y-0.5">
                {filteredItems.tasks.map(task => {
                  const itemIndex = flatItems.findIndex(i => i.id === `task-${task.id}`);
                  const isSelected = itemIndex === selectedIndex;
                  return (
                    <div
                      key={task.id}
                      onClick={() => { onClose(); onSelectTask(task.id); }}
                      onMouseEnter={() => setSelectedIndex(itemIndex)}
                      className={`flex items-center justify-between px-3 py-2 rounded-xl cursor-pointer text-xs transition-colors ${
                        isSelected ? 'bg-purple-50 text-purple-900 font-semibold' : 'text-slate-700 hover:bg-slate-50'
                      }`}
                    >
                      <div className="flex items-center space-x-2.5 min-w-0">
                        <CheckSquare className="w-4 h-4 text-slate-400 shrink-0" />
                        <span className="truncate font-medium text-slate-800">{plainText(task.title)}</span>
                      </div>
                      <div className="flex items-center space-x-1.5 shrink-0">
                        <span className="text-[11px] px-2 py-0.5 rounded-full bg-slate-100 text-slate-600 font-semibold">
                          {task.status}
                        </span>
                        <span className={`text-[11px] px-1.5 py-0.5 rounded font-semibold ${
                          task.priority === 'CRITICAL' ? 'bg-rose-50 text-rose-700' :
                          task.priority === 'HIGH' ? 'bg-amber-50 text-amber-700' :
                          'bg-slate-50 text-slate-600'
                        }`}>
                          {task.priority}
                        </span>
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          )}

          {/* Navigation Views */}
          {filteredItems.navigation.length > 0 && (
            <div>
              <div className="text-[11px] font-semibold text-slate-400 px-3 py-1">
                Navigation
              </div>
              <div className="grid grid-cols-2 gap-1">
                {filteredItems.navigation.map(nav => {
                  const itemIndex = flatItems.findIndex(i => i.id === nav.id);
                  const isSelected = itemIndex === selectedIndex;
                  const Icon = nav.icon;
                  return (
                    <div
                      key={nav.id}
                      onClick={() => { onClose(); onNavigateToTab(nav.tab); }}
                      onMouseEnter={() => setSelectedIndex(itemIndex)}
                      className={`flex items-center space-x-2 px-3 py-2 rounded-xl cursor-pointer text-xs transition-colors ${
                        isSelected ? 'bg-purple-50 text-purple-900 font-semibold' : 'text-slate-700 hover:bg-slate-50'
                      }`}
                    >
                      <Icon className="w-3.5 h-3.5 text-slate-400 shrink-0" />
                      <span className="truncate">{nav.title}</span>
                    </div>
                  );
                })}
              </div>
            </div>
          )}

          {/* Commits */}
          {filteredItems.commits.length > 0 && (
            <div>
              <div className="text-[11px] font-semibold text-slate-400 px-3 py-1">
                Commits
              </div>
              <div className="space-y-0.5">
                {filteredItems.commits.map(commit => {
                  const itemIndex = flatItems.findIndex(i => i.id === `commit-${commit.sha}`);
                  const isSelected = itemIndex === selectedIndex;
                  return (
                    <div
                      key={commit.sha}
                      onClick={() => { onClose(); onNavigateToTab('commits'); }}
                      onMouseEnter={() => setSelectedIndex(itemIndex)}
                      className={`flex items-center justify-between px-3 py-2 rounded-xl cursor-pointer text-xs transition-colors ${
                        isSelected ? 'bg-purple-50 text-purple-900 font-semibold' : 'text-slate-700 hover:bg-slate-50'
                      }`}
                    >
                      <div className="flex items-center space-x-2.5 min-w-0">
                        <GitCommit className="w-4 h-4 text-slate-400 shrink-0" />
                        <span className="font-mono text-[11px] text-purple-700 font-semibold">{commit.sha.substring(0, 7)}</span>
                        <span className="truncate text-slate-700 font-normal">{commit.message}</span>
                      </div>
                      <span className="text-[11px] text-slate-400 shrink-0 font-medium">{commit.author_name}</span>
                    </div>
                  );
                })}
              </div>
            </div>
          )}

          {/* Team Members */}
          {filteredItems.users.length > 0 && (
            <div>
              <div className="text-[11px] font-semibold text-slate-400 px-3 py-1">
                Team
              </div>
              <div className="space-y-0.5">
                {filteredItems.users.map(user => {
                  const itemIndex = flatItems.findIndex(i => i.id === `user-${user.id}`);
                  const isSelected = itemIndex === selectedIndex;
                  return (
                    <div
                      key={user.id}
                      onClick={() => { onClose(); onNavigateToTab('team'); }}
                      onMouseEnter={() => setSelectedIndex(itemIndex)}
                      className={`flex items-center justify-between px-3 py-2 rounded-xl cursor-pointer text-xs transition-colors ${
                        isSelected ? 'bg-purple-50 text-purple-900 font-semibold' : 'text-slate-700 hover:bg-slate-50'
                      }`}
                    >
                      <div className="flex items-center space-x-2.5 min-w-0">
                        <div className="w-5 h-5 rounded-md bg-purple-100 text-purple-700 font-semibold text-[11px] flex items-center justify-center">
                          {user.name.substring(0, 2).toUpperCase()}
                        </div>
                        <span className="font-semibold text-slate-800">{user.name}</span>
                        <span className="text-[11px] text-slate-400 font-mono">{user.email}</span>
                      </div>
                      <span className="text-[11px] px-2 py-0.5 rounded font-semibold bg-slate-100 text-purple-700">
                        {user.role}
                      </span>
                    </div>
                  );
                })}
              </div>
            </div>
          )}
        </div>

        {/* Footer Hint Bar */}
        <div className="px-4 py-2 border-t border-slate-100 bg-slate-50/80 flex items-center justify-between text-[11px] text-slate-400">
          <div className="flex items-center space-x-3">
            <span>↑↓ Navigate</span>
            <span>↵ Select</span>
            <span>ESC Close</span>
          </div>
          <div className="flex items-center space-x-1.5 font-medium">
            <span className="w-1.5 h-1.5 rounded-full bg-emerald-500" />
            <span>Active Project: {selectedProject?.name || 'Default'}</span>
          </div>
        </div>
      </div>
    </div>
  );
};
