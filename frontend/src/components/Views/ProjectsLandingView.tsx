import { session } from '../../services/session';
import React, { useState, useMemo } from 'react';
import { 
  Project, 
  Repository, 
  User, 
  Reconciliation, 
  ProjectArchetype 
} from '../../types';
import { 
  Plus, 
  Search, 
  Building2, 
  Rocket, 
  Smartphone, 
  Cpu, 
  FileCode, 
  GitBranch, 
  FolderGit2, 
  ArrowRight, 
  Activity, 
  GitCommit, 
  Bot 
} from 'lucide-react';
import { StatusChange } from '../../utils/status';

interface ProjectsLandingViewProps {
  projects: Project[];
  repositories: Repository[];
  users?: User[];
  reconciliations: Reconciliation[];
  onSelectProject: (project: Project) => void;
  onOpenCreateProject: () => void;
  onOpenProjectSettings?: (project: Project) => void;
}

const ARCHETYPE_ICONS: Record<ProjectArchetype, React.ElementType> = {
  FINTECH: Building2,
  SAAS: Rocket,
  MOBILE: Smartphone,
  API: Cpu,
  CUSTOM: FileCode
};

const ARCHETYPE_COLORS: Record<ProjectArchetype, { bg: string; text: string; border: string; iconBg: string }> = {
  FINTECH: { bg: 'bg-emerald-50', text: 'text-emerald-700', border: 'border-emerald-200', iconBg: 'bg-emerald-100 text-emerald-700' },
  SAAS: { bg: 'bg-purple-50', text: 'text-purple-700', border: 'border-purple-200', iconBg: 'bg-purple-100 text-purple-700' },
  MOBILE: { bg: 'bg-sky-50', text: 'text-sky-700', border: 'border-sky-200', iconBg: 'bg-sky-100 text-sky-700' },
  API: { bg: 'bg-amber-50', text: 'text-amber-700', border: 'border-amber-200', iconBg: 'bg-amber-100 text-amber-700' },
  CUSTOM: { bg: 'bg-purple-50', text: 'text-purple-700', border: 'border-purple-200', iconBg: 'bg-purple-100 text-purple-700' }
};

export const ProjectsLandingView: React.FC<ProjectsLandingViewProps> = ({
  projects,
  repositories,
  users: _users,
  reconciliations,
  onSelectProject,
  onOpenCreateProject,
}) => {
  const [mainSearchQuery, setMainSearchQuery] = useState('');
  const firstName = (session.user()?.name || '').trim().split(/\s+/)[0];
  const [selectedArchetypeFilter, setSelectedArchetypeFilter] = useState<string>('ALL');

  // Greeting based on time of day
  const greeting = useMemo(() => {
    const hour = new Date().getHours();
    if (hour < 12) return 'Good morning';
    if (hour < 18) return 'Good afternoon';
    return 'Good evening';
  }, []);

  // Filter projects for left sidebar

  // Filter projects for main card grid
  const mainFilteredProjects = useMemo(() => {
    return projects.filter(p => {
      const matchesSearch = !mainSearchQuery.trim() || 
        p.name.toLowerCase().includes(mainSearchQuery.toLowerCase()) ||
        (p.description && p.description.toLowerCase().includes(mainSearchQuery.toLowerCase())) ||
        (p.repo_name && p.repo_name.toLowerCase().includes(mainSearchQuery.toLowerCase()));
      const matchesArchetype = selectedArchetypeFilter === 'ALL' || p.archetype === selectedArchetypeFilter;
      return matchesSearch && matchesArchetype;
    });
  }, [projects, mainSearchQuery, selectedArchetypeFilter]);

  // Map repo by ID
  const repoMap = useMemo(() => {
    const map = new Map<string, Repository>();
    repositories.forEach(r => map.set(r.id, r));
    return map;
  }, [repositories]);

  // Projects you created vs. projects other people shared with you by adding you to a team.
  const ownedProjects = mainFilteredProjects.filter((p) => !p.access || p.access === 'OWNER');
  const sharedProjects = mainFilteredProjects.filter((p) => p.access && p.access !== 'OWNER');

  const renderProject = (proj: Project) => {
              const Icon = ARCHETYPE_ICONS[proj.archetype] || FileCode;
    const style = ARCHETYPE_COLORS[proj.archetype] || ARCHETYPE_COLORS.CUSTOM;
    const linkedRepo = proj.repo_id ? repoMap.get(proj.repo_id) : null;
    const doneCount = proj.tasks_done_count ?? 0;
    const inProgressCount = proj.tasks_in_progress_count ?? 0;
    const totalCount = proj.tasks_count ?? 0;
    const completionPct = totalCount > 0 ? Math.round((doneCount / totalCount) * 100) : 0;

    return (
      <div
        key={proj.id}
        onClick={() => onSelectProject(proj)}
        className="p-6 rounded-3xl bg-white border border-slate-200 shadow-xs hover:shadow-card-hover hover:border-purple-200 cursor-pointer transition-all flex flex-col justify-between space-y-4 group"
      >
        {/* Top Bar: Icon + Name + Archetype Pill */}
        <div className="space-y-3">
          <div className="flex items-start justify-between gap-3">
            <div className="flex items-center space-x-3 min-w-0">
              <div className={`w-10 h-10 rounded-2xl ${style.iconBg} flex items-center justify-center shrink-0 shadow-2xs`}>
                <Icon className="w-5 h-5" />
              </div>
              <div className="min-w-0">
                <h3 className="text-base font-semibold text-slate-900 group-hover:text-purple-700 truncate transition-colors">
                  {proj.name}
                </h3>
                <span className={`inline-block text-[11px] font-semibold px-2 py-0.5 rounded-full ${style.bg} ${style.text} border ${style.border}`}>
                  {proj.archetype}
                </span>
                {proj.access && proj.access !== 'OWNER' && (
                  <span className="block text-[11px] text-slate-500 mt-1">
                    {proj.access === 'MANAGER' ? 'You help run it' : `You're on a team${proj.my_open_tasks ? ` · ${proj.my_open_tasks} open task${proj.my_open_tasks === 1 ? '' : 's'}` : ''}`}
                    {proj.owner_name ? ` · by ${proj.owner_name}` : ''}
                  </span>
                )}
              </div>
            </div>
          </div>

          {/* Description */}
          <p className="text-xs text-slate-600 line-clamp-2 leading-relaxed font-normal min-h-[36px]">
            {proj.description || 'No description yet.'}
          </p>
        </div>

        {/* Middle: Linked Repo & Branch */}
        <div className="p-2.5 rounded-2xl bg-slate-50 border border-slate-200/80 space-y-1.5 text-xs">
          <div className="flex items-center justify-between text-slate-600">
            <div className="flex items-center space-x-1.5 truncate">
              <FolderGit2 className="w-3.5 h-3.5 text-purple-600 shrink-0" />
              <span className="font-semibold text-slate-800 truncate">
                {linkedRepo ? linkedRepo.name : (proj.repo_name || 'No repository')}
              </span>
            </div>
            <span className="inline-flex items-center space-x-1 text-[11px] text-slate-500 font-mono">
              <GitBranch className="w-3 h-3 text-slate-400" />
              <span>{proj.default_branch || 'main'}</span>
            </span>
          </div>

          {/* Progress Bar */}
          <div className="space-y-1 pt-1">
            <div className="flex items-center justify-between text-[11px]">
              <span className="text-slate-500 font-medium">Progress</span>
              <span className="font-semibold text-purple-700">{completionPct}%</span>
            </div>
            <div className="w-full h-2 rounded-full bg-slate-200 overflow-hidden flex">
              <div 
                className="h-full bg-emerald-500 transition-all duration-300" 
                style={{ width: `${completionPct}%` }} 
              />
              <div 
                className="h-full bg-amber-400 transition-all duration-300" 
                style={{ width: totalCount > 0 ? `${(inProgressCount / totalCount) * 100}%` : '0%' }} 
              />
            </div>
          </div>
        </div>

        {/* Bottom Stats & Launch Arrow */}
        <div className="flex items-center justify-between pt-1 border-t border-slate-100 text-xs">
          <div className="flex items-center space-x-3 text-slate-500">
            <span><strong className="text-slate-800">{totalCount}</strong> tasks</span>
            <span><strong className="text-emerald-600">{doneCount}</strong> done</span>
          </div>

          <div className="flex items-center space-x-1 text-purple-600 group-hover:text-purple-700 font-semibold text-xs">
            <span>Open</span>
            <ArrowRight className="w-3.5 h-3.5 group-hover:translate-x-1 transition-transform" />
          </div>
        </div>
      </div>
    );
  };

  return (
    <div className="flex-1 flex overflow-hidden bg-slate-50">
      {/* ========================================================================= */}
      {/* CENTER & RIGHT: GitHub-style Projects Dashboard & Activity Hub           */}
      {/* ========================================================================= */}
      <main className="flex-1 overflow-y-auto p-6 md:p-10 space-y-8 w-full max-w-7xl mx-auto">
        {/* Welcome Greeting Banner */}
        <div className="p-6 md:p-8 rounded-3xl bg-white border border-slate-200/90 shadow-xs relative overflow-hidden">
          <div className="space-y-1.5 max-w-2xl">
            <h1 className="text-2xl md:text-3xl font-semibold text-slate-900 tracking-tight">
              {greeting}{firstName ? `, ${firstName}` : ''}
            </h1>
            <p className="text-xs md:text-sm text-slate-600 leading-relaxed font-normal">
              Open a project to see its board, or start a new one.
            </p>
          </div>
        </div>

        {/* ======================================================================= */}
        {/* PROJECTS SECTION: Filter Pills & Cards Grid                            */}
        {/* ======================================================================= */}
        <div className="space-y-4">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
            <div className="flex items-center space-x-2">
              <h2 className="text-lg font-semibold text-slate-900 tracking-tight whitespace-nowrap">
                Your projects
              </h2>
              <span className="text-xs font-semibold px-2 py-0.5 rounded-full bg-purple-100 text-purple-700">
                {ownedProjects.length}
              </span>
            </div>

            {/* Search & Filter Pills */}
            <div className="flex items-center space-x-2 flex-wrap gap-y-2">
              <div className="relative">
                <Search className="w-3.5 h-3.5 text-slate-400 absolute left-2.5 top-1/2 -translate-y-1/2" />
                <input
                  type="text"
                  placeholder="Filter projects"
                  value={mainSearchQuery}
                  onChange={(e) => setMainSearchQuery(e.target.value)}
                  className="bg-white border border-slate-200 text-xs rounded-xl pl-8 pr-3 py-1 text-slate-800 placeholder-slate-400 focus:outline-none focus:ring-2 focus:ring-purple-500/20 focus:border-purple-500 font-medium"
                />
              </div>

              {['ALL', 'FINTECH', 'SAAS', 'MOBILE', 'API', 'CUSTOM'].map((arch) => (
                <button
                  key={arch}
                  onClick={() => setSelectedArchetypeFilter(arch)}
                  className={`px-3 py-1 rounded-xl text-xs font-semibold transition-all ${
                    selectedArchetypeFilter === arch
                      ? 'bg-purple-600 text-white shadow-xs'
                      : 'bg-white border border-slate-200 text-slate-600 hover:bg-slate-50'
                  }`}
                >
                  {arch === 'ALL' ? 'All types' : arch}
                </button>
              ))}
            </div>
          </div>

          {/* Cards Grid */}
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-5">
            {/* Create New Project Card */}
            <div
              onClick={onOpenCreateProject}
              className="p-6 rounded-3xl border-2 border-dashed border-slate-200 hover:border-purple-300 bg-white/60 hover:bg-purple-50/20 cursor-pointer transition-all flex flex-col items-center justify-center text-center space-y-3 group min-h-[220px]"
            >
              <div className="w-12 h-12 rounded-2xl bg-purple-50 text-purple-600 border border-purple-200 flex items-center justify-center group-hover:scale-110 transition-transform shadow-xs">
                <Plus className="w-6 h-6 stroke-[2.5]" />
              </div>
              <div className="space-y-1">
                <div className="text-sm font-semibold text-slate-800 group-hover:text-purple-700 transition-colors">
                  Create New Project
                </div>
                <p className="text-xs text-slate-500 max-w-xs font-normal">
                  Connect a Git repository, and WIPit turns your requirements into tasks.
                </p>
              </div>
            </div>

            {/* Projects you created */}
            {ownedProjects.map(renderProject)}
          </div>
        </div>

        {sharedProjects.length > 0 && (
          <section className="flex flex-col gap-4" aria-labelledby="shared-heading">
            <div className="flex items-center gap-2">
              <h2 id="shared-heading" className="text-lg font-semibold text-slate-900">Shared with you</h2>
              <span className="text-xs font-semibold px-2 py-0.5 rounded-full bg-slate-100 text-slate-700">{sharedProjects.length}</span>
            </div>
            <p className="text-sm text-slate-600 -mt-2">Projects other people created where you're on a team.</p>
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-5">
              {sharedProjects.map(renderProject)}
            </div>
          </section>
        )}

        {/* ======================================================================= */}
        {/* RECENT SYSTEM FEED: Live reconciliations across the workspace          */}
        {/* ======================================================================= */}
        <div className="p-6 rounded-3xl bg-white border border-slate-200 shadow-xs space-y-4">
          <div className="flex items-center justify-between">
            <div className="flex items-center space-x-2.5">
              <Activity className="w-4 h-4 text-purple-600" />
              <h2 className="text-sm font-semibold text-slate-900 tracking-tight">
                Recent commits
              </h2>
            </div>
            <span className="text-[11px] font-mono text-slate-400">
              Live
            </span>
          </div>

          {reconciliations.length === 0 ? (
            <div className="p-8 text-center space-y-2 rounded-2xl bg-slate-50 border border-slate-100">
              <Bot className="w-8 h-8 text-slate-300 mx-auto" />
              <p className="text-xs text-slate-600 font-medium">No recent commits processed yet.</p>
              <p className="text-[11px] text-slate-400 max-w-sm mx-auto">
                When someone commits to a linked repository, the commit and any task it moved show up here.
              </p>
            </div>
          ) : (
            <div className="space-y-2">
              {reconciliations.slice(0, 5).map((r, idx) => (
                <div
                  key={r.id || idx}
                  className="p-3.5 rounded-2xl bg-slate-50/70 border border-slate-200/80 flex flex-col sm:flex-row sm:items-center justify-between gap-2.5 hover:bg-slate-50 transition-colors"
                >
                  <div className="flex items-center space-x-3 min-w-0">
                    <div className="w-7 h-7 rounded-xl bg-purple-100 text-purple-700 flex items-center justify-center shrink-0">
                      <GitCommit className="w-3.5 h-3.5" />
                    </div>
                    <div className="min-w-0">
                      <div className="text-xs font-semibold text-slate-900 truncate">
                        {r.task_title || `Reconciled Task #${r.task_id.slice(0, 8)}`}
                      </div>
                      <div className="text-[11px] text-slate-500 truncate font-mono">
                        Commit {r.commit_sha.slice(0, 8)} • {r.commit_author || 'Developer'}
                      </div>
                    </div>
                  </div>

                  <div className="flex items-center space-x-2 text-xs shrink-0">
                    <StatusChange item={r} />
                    <span className="text-[11px] font-semibold text-purple-700 bg-purple-50 px-2 py-0.5 rounded-full border border-purple-200">
                      {Math.round(r.confidence_score * 100)}%
                    </span>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </main>
    </div>
  );
};
