import React, { useState } from 'react';
import { 
  CheckCircle2, 
  AlertCircle, 
  X, 
  Sparkles, 
  FolderGit2, 
  Bot, 
  Users, 
  Layers, 
  ArrowRight
} from 'lucide-react';
import { Project, Repository, Task, User, Commit, SystemHealth } from '../../types';
import { ActiveTab } from '../Layout/Sidebar';

interface SetupHealthCardProps {
  project?: Project | null;
  repo?: Repository | null;
  tasks: Task[];
  users: User[];
  commits: Commit[];
  health: SystemHealth | null;
  onNavigateToTab: (tab: ActiveTab) => void;
  onScanRepo?: () => void;
  onOpenPRDModal?: () => void;
}

export const SetupHealthCard: React.FC<SetupHealthCardProps> = ({
  project,
  repo,
  tasks,
  users,
  commits,
  health,
  onNavigateToTab,
  onScanRepo: _onScanRepo,
  onOpenPRDModal
}) => {
  const [isDismissed, setIsDismissed] = useState(() => {
    return localStorage.getItem(`wipit_dismiss_setup_${project?.id || 'default'}`) === 'true';
  });

  if (isDismissed) return null;

  // 1. Hook / Codebase check
  const isRepoConnected = Boolean(repo || project?.repo_path || project?.repo_id);
  const hookStatus = isRepoConnected;

  // 2. Models check
  const isCloudAI = health?.ai?.mode === 'cloud';
  const isAIConnected = Boolean(health?.ai ? health.ai.connected : health?.ollama?.connected);

  // 3. Team mapped check
  const recentCommits = commits.slice(0, 50);
  const mappedCommitsCount = recentCommits.filter(c => {
    return users.some(u => 
      u.email.toLowerCase() === c.author_email?.toLowerCase() ||
      u.git_usernames?.some(alias => c.author_name?.toLowerCase().includes(alias.toLowerCase()))
    );
  }).length;
  const teamMappedPct = recentCommits.length > 0 
    ? Math.round((mappedCommitsCount / recentCommits.length) * 100) 
    : 100;
  const isTeamMapped = users.length > 0 && (recentCommits.length === 0 || teamMappedPct >= 50);

  // 4. Backlog check
  const hasBacklog = tasks.length > 0;

  const items = [
    {
      id: 'repo',
      label: 'Repository & Observer Hook',
      status: hookStatus,
      detail: isRepoConnected ? (repo?.name || 'Git repository connected') : 'No codebase linked yet',
      fixLabel: 'Connect Repo',
      action: () => onNavigateToTab('repos'),
      icon: FolderGit2
    },
    {
      id: 'ai',
      label: 'AI service',
      status: isAIConnected,
      detail: isAIConnected
        ? 'Connected'
        : isCloudAI ? 'AI service not set up' : 'AI service unavailable',
      fixLabel: 'Check Status',
      action: () => onNavigateToTab('analytics'),
      icon: Bot
    },
    {
      id: 'team',
      label: 'Team Author Mapping',
      status: isTeamMapped,
      detail: users.length > 0 ? `${users.length} members (${teamMappedPct}% commit coverage)` : '0 members added',
      fixLabel: 'Manage Team',
      action: () => onNavigateToTab('team'),
      icon: Users
    },
    {
      id: 'backlog',
      label: 'Synthesized Backlog',
      status: hasBacklog,
      detail: hasBacklog ? `${tasks.length} tasks ready on board` : 'Backlog is empty',
      fixLabel: 'Import requirements',
      action: () => {
        if (onOpenPRDModal) onOpenPRDModal();
        else onNavigateToTab('init');
      },
      icon: Layers
    }
  ];

  const passedCount = items.filter(i => i.status).length;
  const isAllPassing = passedCount === items.length;

  const handleDismiss = () => {
    setIsDismissed(true);
    localStorage.setItem(`wipit_dismiss_setup_${project?.id || 'default'}`, 'true');
  };

  return (
    <div className="bg-white border border-slate-200/90 rounded-2xl p-5 shadow-2xs space-y-4">
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2.5">
          <div className="w-8 h-8 rounded-xl bg-purple-100 text-purple-700 flex items-center justify-center shadow-2xs">
            <Sparkles className="w-4 h-4" />
          </div>
          <div>
            <h3 className="text-sm font-semibold text-slate-900 flex items-center gap-2">
              Workspace Setup & Health Checklist
              <span className={`text-[11px] font-mono px-2 py-0.5 rounded-full ${
                isAllPassing 
                  ? 'bg-emerald-100 text-emerald-800' 
                  : 'bg-purple-100 text-purple-800 font-semibold'
              }`}>
                {passedCount} of {items.length} Ready
              </span>
            </h3>
            <p className="text-xs text-slate-500">
              {isAllPassing 
                ? 'Your project is fully set up: WIPit is watching commits and matching them to tasks.' 
                : 'Finish these steps so WIPit can match commits to tasks and suggest who should do what.'}
            </p>
          </div>
        </div>

        <button
          type="button"
          onClick={handleDismiss}
          className="text-slate-400 hover:text-slate-600 p-1 rounded-lg hover:bg-slate-100 transition-colors"
          title="Dismiss checklist"
        >
          <X className="w-4 h-4" />
        </button>
      </div>

      {/* Progress Bar */}
      <div className="w-full bg-slate-100 h-1.5 rounded-full overflow-hidden">
        <div
          className={`h-full transition-all duration-500 ${
            isAllPassing ? 'bg-emerald-500' : 'bg-purple-600'
          }`}
          style={{ width: `${(passedCount / items.length) * 100}%` }}
        />
      </div>

      {/* Items Grid */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
        {items.map((item) => {
          const Icon = item.icon;

          return (
            <div
              key={item.id}
              className={`p-3 rounded-xl border flex flex-col justify-between transition-all ${
                item.status 
                  ? 'bg-emerald-50/40 border-emerald-100' 
                  : 'bg-amber-50/40 border-amber-200/80 shadow-2xs'
              }`}
            >
              <div>
                <div className="flex items-center justify-between mb-1.5">
                  <div className="flex items-center gap-1.5">
                    <Icon className={`w-3.5 h-3.5 ${item.status ? 'text-emerald-600' : 'text-amber-600'}`} />
                    <span className="text-xs font-semibold text-slate-800">
                      {item.label}
                    </span>
                  </div>
                  {item.status ? (
                    <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0" />
                  ) : (
                    <AlertCircle className="w-4 h-4 text-amber-600 shrink-0" />
                  )}
                </div>
                <p className="text-[11px] text-slate-500 truncate mb-2">
                  {item.detail}
                </p>
              </div>

              {!item.status && (
                <button
                  type="button"
                  onClick={item.action}
                  className="mt-1 text-[11px] font-semibold text-purple-700 hover:text-purple-800 flex items-center gap-1 transition-colors self-start"
                >
                  <span>{item.fixLabel}</span>
                  <ArrowRight className="w-3 h-3" />
                </button>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
};
