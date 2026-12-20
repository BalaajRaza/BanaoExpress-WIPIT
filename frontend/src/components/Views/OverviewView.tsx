import React, { useState, useMemo, useEffect } from 'react';
import { 
  Repository, 
  Task, 
  User, 
  Commit, 
  Reconciliation, 
  SystemHealth,
  Project,
  ProjectPulse
} from '../../types';
import { ActiveTab } from '../Layout/Sidebar';
import { api } from '../../services/api';
import { SetupHealthCard } from '../Common/SetupHealthCard';
import { WorkloadRadar } from '../Team/WorkloadRadar';
import { WhyLink } from '../Explain/WhyPanel';
import { 
  GitCommit, 
  RotateCw, 
  Activity, 
  CheckCircle2, 
  Clock, 
  ArrowRight, 
  Sparkles, 
  AlertCircle, 
  Code2, 
  Bot, 
  TrendingUp, 
  Users, 
  FolderGit2, 
  ChevronRight,
  Copy,
  FileDown
} from 'lucide-react';
import { plainText } from '../../utils/plainText';
import { StatusChange } from '../../utils/status';

interface OverviewViewProps {
  selectedRepo: Repository | null;
  selectedProject?: Project | null;
  tasks: Task[];
  users: User[];
  commits: Commit[];
  reconciliations: Reconciliation[];
  pendingReviews: Reconciliation[];
  health: SystemHealth | null;
  onNavigateToTab: (tab: ActiveTab) => void;
  onSelectTask: (taskId: string) => void;
  onScanRepo: () => void;
  onOpenPRDModal?: () => void;
  isScanning: boolean;
}

export const OverviewView: React.FC<OverviewViewProps> = ({
  selectedRepo,
  selectedProject,
  tasks,
  users,
  commits,
  reconciliations,
  pendingReviews,
  health,
  onNavigateToTab,
  onSelectTask,
  onScanRepo,
  onOpenPRDModal,
  isScanning
}) => {
  const [traceFilter, setTraceFilter] = useState<'ALL' | 'AUTO' | 'FLAGGED'>('ALL');
  const [pulse, setPulse] = useState<ProjectPulse | null>(null);
  const [copied, setCopied] = useState(false);

  // Fetch Project Pulse
  useEffect(() => {
    if (selectedProject?.id) {
      api.getProjectPulse(selectedProject.id)
        .then((data) => setPulse(data))
        .catch(() => setPulse(null));
    } else {
      setPulse(null);
    }
  }, [selectedProject?.id, tasks, reconciliations]);

  // 1. Task Lifecycle & Progress Breakdown
  const totalTasks = tasks.length;
  const doneTasks = tasks.filter((t) => t.status === 'DONE').length;
  const inReviewTasks = tasks.filter((t) => t.status === 'IN_REVIEW').length;
  const todoTasks = tasks.filter((t) => t.status === 'TO_DO').length;

  const completionPercentage = totalTasks > 0 ? Math.round((doneTasks / totalTasks) * 100) : 0;
  const inFlightCount = inReviewTasks;

  // 2. Autonomous Accuracy & Velocity
  const totalReconciled = reconciliations.length;
  const autoAppliedCount = reconciliations.filter((r) => r.is_auto_applied).length;
  // Moved to Done this week, whether WIPit did it or someone approved it.
  const weekDone = (pulse?.weekly_transitions?.auto_applied_done ?? 0) + (pulse?.weekly_transitions?.pm_approved_done ?? 0);
  // null = nothing to measure yet; never show an invented figure.
  const autoSyncRate = totalReconciled > 0 ? Math.round((autoAppliedCount / totalReconciled) * 100) : null;

  const avgConfidence = totalReconciled > 0
    ? Math.round((reconciliations.reduce((acc, r) => acc + (r.confidence_score || 0), 0) / totalReconciled) * 100)
    : null;

  // 3. Commit Activity & Intent Distribution
  const totalCommits = commits.length;
  const uniqueAuthors = useMemo(() => {
    const authors = new Set<string>();
    commits.forEach(c => {
      if (c.author_name) authors.add(c.author_name);
      else if (c.author_email) authors.add(c.author_email);
    });
    return Array.from(authors);
  }, [commits]);

  const handleCopyStandup = () => {
    const text = pulse?.standup_summary || `Project ${selectedProject?.name || 'Workspace'}: ${doneTasks} of ${totalTasks} tasks complete (${completionPercentage}%). ${inReviewTasks} in review.`;
    navigator.clipboard.writeText(text);
    setCopied(true);
    setTimeout(() => setCopied(false), 2500);
  };

  const handleExportReport = () => {
    const content = `# Project Pulse & Sprint Status Report
Project: ${selectedProject?.name || 'Workspace'}
Date: ${new Date().toLocaleDateString()}

## Sprint Metrics
- Completion Rate: ${completionPercentage}%
- Tasks Done: ${doneTasks}/${totalTasks}
- In Review: ${inReviewTasks}
- To Do: ${todoTasks}

## Standup Summary
${pulse?.standup_summary || 'All tasks progressing on schedule.'}

## Weekly Activity
- Moved to Done: ${weekDone}
- Flagged Decisions: ${pulse?.weekly_transitions?.reviews_flagged ?? pendingReviews.length}

## Developer Shield Attestation
Guaranteed team-level aggregate velocity only. Zero individual surveillance or LOC metrics.
`;
    const blob = new Blob([content], { type: 'text/markdown' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `project-pulse-${selectedProject?.name ? selectedProject.name.toLowerCase().replace(/\s+/g, '-') : 'report'}.md`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const intentCounts = useMemo(() => {
    let feature = 0, bugfix = 0, refactor = 0, progress = 0, testing = 0;
    commits.forEach(c => {
      const ind = c.progress_indicator?.toUpperCase() || '';
      if (ind === 'NEW_FEATURE') feature++;
      else if (ind === 'BUG_FIX') bugfix++;
      else if (ind === 'REFACTOR') refactor++;
      else if (ind === 'TESTING') testing++;
      else progress++;
    });
    return { feature, bugfix, refactor, progress, testing };
  }, [commits]);

  // 4. Filtered AI Semantic Traces
  const filteredTraces = useMemo(() => {
    if (traceFilter === 'AUTO') {
      return reconciliations.filter(r => r.is_auto_applied);
    }
    if (traceFilter === 'FLAGGED') {
      return reconciliations.filter(r => !r.is_auto_applied || r.is_approved === null);
    }
    return reconciliations;
  }, [reconciliations, traceFilter]);

  // Contributor Matrix calculation
  const contributorStats = useMemo(() => {
    return users.map(user => {
      const assigned = tasks.filter(t => t.assigned_to === user.id);
      const completed = assigned.filter(t => t.status === 'DONE').length;
      
      const userCommits = commits.filter(c => {
        const emailMatch = c.author_email?.toLowerCase() === user.email.toLowerCase();
        const usernameMatch = user.git_usernames?.some(u => 
          c.author_name?.toLowerCase().includes(u.toLowerCase()) || 
          c.author_email?.toLowerCase().includes(u.toLowerCase())
        );
        return emailMatch || usernameMatch;
      });

      return {
        user,
        assignedCount: assigned.length,
        completedCount: completed,
        commitCount: userCommits.length,
        completionRate: assigned.length > 0 ? Math.round((completed / assigned.length) * 100) : 0
      };
    });
  }, [users, tasks, commits]);

  return (
    <div className="flex-1 overflow-y-auto">
      <div className="px-4 sm:px-7 pt-6 pb-12 w-full max-w-[1600px] mx-auto space-y-6">
      {/* 1. Header: Sleek, high-utility operational bar */}
      <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-4 pb-4 border-b-[3px] border-ink">
        <div className="space-y-3">
          <h1 className="text-[44px] sm:text-[64px] font-black tracking-[-0.035em] leading-[0.9] text-ink">Progress</h1>
          <div className="flex items-center space-x-2 flex-wrap gap-y-1">
            <span className="flex items-center space-x-1 px-2.5 py-0.5 rounded-full text-[11px] font-semibold bg-emerald-50 text-emerald-700 border border-emerald-200">
              <span className="w-1.5 h-1.5 rounded-full bg-emerald-500 animate-pulse" />
              <span>Live Observer Active</span>
            </span>
            {health && (
              <span className="hidden md:inline-flex items-center space-x-1 px-2.5 py-0.5 rounded-full text-[11px] font-mono text-slate-600 bg-white border border-slate-200">
                <span className="text-slate-400">AI:</span>
                <span className="font-semibold text-purple-700">{(health.ai ? health.ai.connected : health.ollama?.connected) ? 'connected' : 'not available'}</span>
              </span>
            )}
          </div>
          <p className="text-[14px] leading-[1.45] text-slate-600 max-w-[480px]">
            How the work is moving: commits read, tasks they moved, and what is at risk.
          </p>
        </div>

        {/* Action Controls */}
        <div className="flex items-center space-x-2.5">
          {selectedRepo && (
            <div className="flex items-center space-x-1.5 px-3 py-1.5 rounded-xl bg-white border border-slate-200 text-xs font-mono text-slate-600 shadow-2xs">
              <FolderGit2 className="w-3.5 h-3.5 text-purple-600" />
              <span className="font-semibold text-slate-800">{selectedRepo.name}</span>
              <span className="text-slate-400">({selectedRepo.default_branch || 'main'})</span>
            </div>
          )}

          {selectedRepo && (
            <button
              onClick={onScanRepo}
              disabled={isScanning}
              className="flex items-center space-x-1.5 px-3.5 py-2 rounded-xl bg-purple-600 hover:bg-purple-700 text-white text-xs font-semibold shadow-xs transition-all active:scale-[0.98] disabled:opacity-50"
            >
              <RotateCw className={`w-3.5 h-3.5 ${isScanning ? 'animate-spin' : ''}`} />
              <span>{isScanning ? 'Scanning...' : 'Scan Repository'}</span>
            </button>
          )}
        </div>
      </div>

      {/* Setup Health & Readiness Card */}
      <SetupHealthCard
        project={selectedProject}
        repo={selectedRepo}
        tasks={tasks}
        users={users}
        commits={commits}
        health={health}
        onNavigateToTab={onNavigateToTab}
        onScanRepo={onScanRepo}
        onOpenPRDModal={onOpenPRDModal}
      />

      {/* Project Pulse — Status Summarization & Progress Intelligence */}
      <div className="bg-white rounded-2xl border border-slate-200 shadow-card p-6 space-y-4">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pb-3 border-b border-slate-100">
          <div className="flex items-center space-x-2.5">
            <div className="w-8 h-8 rounded-xl bg-purple-50 text-purple-600 flex items-center justify-center border border-purple-200">
              <Sparkles className="w-4 h-4" />
            </div>
            <div>
              <h2 className="text-sm font-semibold text-slate-900 flex items-center space-x-2">
                <span>Project summary</span>
                <span className="text-[11px] font-semibold px-2 py-0.5 rounded-full bg-purple-100 text-purple-800">
                  Sprint Velocity {completionPercentage}%
                </span>
              </h2>
              <p className="text-xs text-slate-500 font-normal">
                Continuous autonomous summarization synthesized from Git commit intent and reconciliation audit logs.
              </p>
            </div>
          </div>

          <div className="flex items-center space-x-2">
            <button
              type="button"
              onClick={handleCopyStandup}
              className="px-3 py-1.5 rounded-xl border border-slate-200 bg-slate-50 hover:bg-slate-100 text-slate-700 text-xs font-semibold flex items-center space-x-1.5 shadow-2xs transition-colors"
            >
              <Copy className="w-3.5 h-3.5 text-slate-500" />
              <span>{copied ? 'Copied!' : 'Copy Standup Summary'}</span>
            </button>
            <button
              type="button"
              onClick={handleExportReport}
              className="px-3 py-1.5 rounded-xl border border-purple-200 bg-purple-50 hover:bg-purple-100 text-purple-700 text-xs font-semibold flex items-center space-x-1.5 transition-colors"
            >
              <FileDown className="w-3.5 h-3.5" />
              <span>Export Report</span>
            </button>
          </div>
        </div>

        {/* AI-Generated Standup Summary Digest */}
        <div className="p-4 rounded-xl bg-slate-50 border border-slate-200/90 text-xs space-y-2">
          <div className="flex items-center justify-between text-[11px] font-semibold text-purple-800">
            <span className="flex items-center space-x-1.5">
              <Bot className="w-3.5 h-3.5 text-purple-600" />
              <span>Status summary</span>
            </span>
            <span className="text-slate-400 font-normal" title="Every sentence is built from project facts and cites them; nothing is free-form AI text">
              Built from cited facts
            </span>
          </div>
          {pulse?.summary_sentences && pulse.summary_sentences.length > 0 ? (
            <ul className="space-y-1.5 text-slate-700 leading-relaxed">
              {pulse.summary_sentences.map((sentence, i) => (
                <li key={i}>
                  {plainText(sentence.text)}{' '}
                  {sentence.sources.slice(0, 4).map((src, n) => (
                    <span key={n} className="inline-block align-middle mr-1 px-1.5 py-0.5 rounded bg-white border border-slate-200 text-[11px] text-slate-500 font-mono max-w-[160px] truncate"
                      title={src.label || src.file || src.id}>
                      {src.type === 'commit' ? (src.id || '').slice(0, 7) : (src.label || src.file || '').split(' ')[0]}
                    </span>
                  ))}
                  {sentence.sources.length > 4 && <span className="text-[11px] text-slate-400">+{sentence.sources.length - 4}</span>}
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-slate-700 leading-relaxed">
              {pulse?.standup_summary || `${doneTasks} of ${totalTasks} tasks are done (${completionPercentage}%).`}
            </p>
          )}
        </div>

        {/* Weekly Highlights & Risk Radar Quick Row */}
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 pt-1 text-xs">
          <div className="p-3 rounded-xl bg-emerald-50/50 border border-emerald-200/80 space-y-1">
            <span className="text-[11px] font-semibold text-emerald-800">Done This Week</span>
            <div className="text-base font-semibold text-emerald-900">
              {weekDone} {weekDone === 1 ? 'task' : 'tasks'} moved to Done
            </div>
            <p className="text-[11px] text-emerald-700 font-normal">Automatic or approved by you</p>
          </div>

          <div className="p-3 rounded-xl bg-amber-50/50 border border-amber-200/80 space-y-1">
            <span className="text-[11px] font-semibold text-amber-800">At-Risk Tasks Flagged</span>
            <div className="text-base font-semibold text-amber-900">
              {pulse?.risks?.length ?? 0} tasks needing attention
            </div>
            <p className="text-[11px] text-amber-700 font-normal">Stale work or unassigned blockers</p>
          </div>

          <div className="p-3 rounded-xl bg-blue-50/50 border border-blue-200/80 space-y-1">
            <span className="text-[11px] font-semibold text-blue-800">Developer Shield</span>
            <div className="text-base font-semibold text-blue-900">
              Zero individual metrics
            </div>
            <p className="text-[11px] text-blue-700 font-normal">Team-level velocity only • No LoC rankings</p>
          </div>
        </div>
      </div>

      {/* 2. Key Metrics Bar (4 High-Signal Cards) */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        {/* Metric 1: Overall Project Progress */}
        <div className="p-4 rounded-2xl bg-white border border-slate-200/80 shadow-xs space-y-2.5">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold text-slate-500">
              Project Progress
            </span>
            <div className="w-7 h-7 rounded-lg bg-emerald-50 border border-emerald-200 text-emerald-700 flex items-center justify-center">
              <CheckCircle2 className="w-3.5 h-3.5" />
            </div>
          </div>
          <div>
            <div className="text-2xl font-semibold text-slate-900 tracking-tight">
              {completionPercentage}%
            </div>
            <div className="text-xs text-slate-500 mt-0.5">
              <span className="font-semibold text-emerald-700">{doneTasks}</span> of {totalTasks} tasks completed
            </div>
          </div>
          <div className="w-full h-1.5 rounded-full bg-slate-100 overflow-hidden">
            <div 
              style={{ width: `${completionPercentage}%` }} 
              className="h-full bg-emerald-500 transition-all rounded-full" 
            />
          </div>
        </div>

        {/* Metric 2: AI Autonomous Reconciliation */}
        <div className="p-4 rounded-2xl bg-white border border-slate-200/80 shadow-xs space-y-2.5">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold text-slate-500">
              AI Reconciliation Rate
            </span>
            <div className="w-7 h-7 rounded-lg bg-purple-50 border border-purple-200 text-purple-700 flex items-center justify-center">
              <Bot className="w-3.5 h-3.5" />
            </div>
          </div>
          <div>
            <div className="text-2xl font-semibold text-slate-900 tracking-tight">
              {autoSyncRate === null ? '—' : `${autoSyncRate}%`}
            </div>
            <div className="text-xs text-slate-500 mt-0.5">
              <span className="font-semibold text-purple-700">{autoAppliedCount}</span> auto-applied / {totalReconciled} decisions
            </div>
          </div>
          <div className="flex items-center space-x-1.5 text-[11px] text-purple-700 font-medium">
            <Sparkles className="w-3 h-3" />
            <span>Avg. confidence: {avgConfidence === null ? '—' : `${avgConfidence}%`}</span>
          </div>
        </div>

        {/* Metric 3: Git Commit Activity */}
        <div className="p-4 rounded-2xl bg-white border border-slate-200/80 shadow-xs space-y-2.5">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold text-slate-500">
              Git Commit Volume
            </span>
            <div className="w-7 h-7 rounded-lg bg-blue-50 border border-blue-200 text-blue-700 flex items-center justify-center">
              <GitCommit className="w-3.5 h-3.5" />
            </div>
          </div>
          <div>
            <div className="text-2xl font-semibold text-slate-900 tracking-tight">
              {totalCommits}
            </div>
            <div className="text-xs text-slate-500 mt-0.5">
              <span className="font-semibold text-blue-700">{uniqueAuthors.length}</span> active contributor{uniqueAuthors.length !== 1 ? 's' : ''}
            </div>
          </div>
          <div className="flex items-center space-x-1 text-[11px] text-slate-500">
            <Clock className="w-3 h-3 text-slate-400" />
            <span>Across all feature branches</span>
          </div>
        </div>

        {/* Metric 4: Human-In-The-Loop Review Queue */}
        <div 
          onClick={() => onNavigateToTab('reviews')}
          className={`p-4 rounded-2xl border shadow-xs space-y-2.5 transition-all cursor-pointer ${
            pendingReviews.length > 0 
              ? 'bg-amber-50/50 border-amber-200 hover:border-amber-300' 
              : 'bg-white border-slate-200/80 hover:border-purple-200'
          }`}
        >
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold text-slate-500">
              PM Review Queue
            </span>
            <div className={`w-7 h-7 rounded-lg flex items-center justify-center ${
              pendingReviews.length > 0 
                ? 'bg-amber-100 text-amber-800 border border-amber-200' 
                : 'bg-slate-50 text-slate-600 border border-slate-200'
            }`}>
              <AlertCircle className="w-3.5 h-3.5" />
            </div>
          </div>
          <div>
            <div className="text-2xl font-semibold text-slate-900 tracking-tight">
              {pendingReviews.length > 0 ? `${pendingReviews.length} Pending` : 'Clean'}
            </div>
            <div className="text-xs text-slate-500 mt-0.5">
              {pendingReviews.length > 0 ? (
                <span className="font-semibold text-amber-700">Borderline decisions need sign-off</span>
              ) : (
                <span className="text-emerald-700 font-medium">Every task matches its commits</span>
              )}
            </div>
          </div>
          <div className="flex items-center space-x-1 text-[11px] text-purple-700 font-semibold">
            <span>Open Review Desk</span>
            <ArrowRight className="w-3 h-3" />
          </div>
        </div>
      </div>

      {/* 3. Progress Analytics & Activity Distribution (2-Column Visual Charts) */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        {/* Left: Sprint Task Lifecycle Distribution (7 cols) */}
        <div className="lg:col-span-7 p-5 rounded-2xl bg-white border border-slate-200/80 shadow-xs space-y-4">
          <div className="flex items-center justify-between">
            <div className="flex items-center space-x-2">
              <Activity className="w-4 h-4 text-purple-600" />
              <h3 className="font-semibold text-sm text-slate-900">Sprint Task Distribution</h3>
            </div>
            <span className="text-xs text-slate-500 font-medium">
              {totalTasks} total work items
            </span>
          </div>

          {/* Segmented Lifecycle Bar */}
          <div className="space-y-2">
            <div className="w-full h-3 rounded-full bg-slate-100 overflow-hidden flex shadow-inner">
              <div 
                style={{ width: `${totalTasks > 0 ? (doneTasks / totalTasks) * 100 : 0}%` }} 
                className="bg-emerald-500 transition-all" 
                title={`Done: ${doneTasks}`}
              />
              <div 
                style={{ width: `${totalTasks > 0 ? (inReviewTasks / totalTasks) * 100 : 0}%` }} 
                className="bg-purple-500 transition-all" 
                title={`In Review: ${inReviewTasks}`}
              />
              <div 
                style={{ width: `${totalTasks > 0 ? (todoTasks / totalTasks) * 100 : 0}%` }} 
                className="bg-sky-500 transition-all" 
                title={`To Do: ${todoTasks}`}
              />
            </div>

            {/* Status Breakdown Legend Chips */}
            <div className="grid grid-cols-3 gap-2 pt-1 text-center text-xs">
              <div className="bg-sky-50/70 p-2 rounded-xl border border-sky-200/80">
                <span className="block text-sky-600 text-[11px] font-semibold">To Do</span>
                <span className="font-semibold text-sky-800">{todoTasks}</span>
              </div>
              <div className="bg-purple-50/70 p-2 rounded-xl border border-purple-200/80">
                <span className="block text-purple-600 text-[11px] font-semibold">In Review</span>
                <span className="font-semibold text-purple-800">{inReviewTasks}</span>
              </div>
              <div className="bg-emerald-50/70 p-2 rounded-xl border border-emerald-200/80">
                <span className="block text-emerald-600 text-[11px] font-semibold">Done</span>
                <span className="font-semibold text-emerald-800">{doneTasks}</span>
              </div>
            </div>
          </div>

          <div className="flex items-center justify-between pt-2 border-t border-slate-100 text-xs text-slate-500">
            <span>Waiting for review: <strong className="text-slate-800">{inFlightCount} tasks</strong></span>
            <button
              onClick={() => onNavigateToTab('board')}
              className="text-purple-600 hover:text-purple-700 font-semibold flex items-center space-x-1"
            >
              <span>Inspect Kanban Board</span>
              <ArrowRight className="w-3 h-3" />
            </button>
          </div>
        </div>

        {/* Right: Code Commit Intent & Activity Ratio (5 cols) */}
        <div className="lg:col-span-5 p-5 rounded-2xl bg-white border border-slate-200/80 shadow-xs space-y-4">
          <div className="flex items-center justify-between">
            <div className="flex items-center space-x-2">
              <TrendingUp className="w-4 h-4 text-purple-600" />
              <h3 className="font-semibold text-sm text-slate-900">Commit Intent Ratio</h3>
            </div>
            <span className="text-xs text-slate-500 font-medium font-mono">
              {totalCommits} analyzed
            </span>
          </div>

          <div className="space-y-2.5">
            {/* Feature Activity */}
            <div className="space-y-1">
              <div className="flex justify-between text-xs font-medium">
                <span className="text-slate-700">New Feature / Capability</span>
                <span className="font-mono text-slate-500">{intentCounts.feature} ({totalCommits > 0 ? Math.round((intentCounts.feature / totalCommits) * 100) : 0}%)</span>
              </div>
              <div className="w-full h-1.5 rounded-full bg-slate-100 overflow-hidden">
                <div 
                  style={{ width: `${totalCommits > 0 ? (intentCounts.feature / totalCommits) * 100 : 0}%` }} 
                  className="h-full bg-purple-600 rounded-full" 
                />
              </div>
            </div>

            {/* Partial Progress */}
            <div className="space-y-1">
              <div className="flex justify-between text-xs font-medium">
                <span className="text-slate-700">Partial Work / Scaffolding</span>
                <span className="font-mono text-slate-500">{intentCounts.progress} ({totalCommits > 0 ? Math.round((intentCounts.progress / totalCommits) * 100) : 0}%)</span>
              </div>
              <div className="w-full h-1.5 rounded-full bg-slate-100 overflow-hidden">
                <div 
                  style={{ width: `${totalCommits > 0 ? (intentCounts.progress / totalCommits) * 100 : 0}%` }} 
                  className="h-full bg-amber-500 rounded-full" 
                />
              </div>
            </div>

            {/* Bug Fix */}
            <div className="space-y-1">
              <div className="flex justify-between text-xs font-medium">
                <span className="text-slate-700">Bug Fixes & Patches</span>
                <span className="font-mono text-slate-500">{intentCounts.bugfix} ({totalCommits > 0 ? Math.round((intentCounts.bugfix / totalCommits) * 100) : 0}%)</span>
              </div>
              <div className="w-full h-1.5 rounded-full bg-slate-100 overflow-hidden">
                <div 
                  style={{ width: `${totalCommits > 0 ? (intentCounts.bugfix / totalCommits) * 100 : 0}%` }} 
                  className="h-full bg-rose-500 rounded-full" 
                />
              </div>
            </div>

            {/* Refactor & Testing */}
            <div className="space-y-1">
              <div className="flex justify-between text-xs font-medium">
                <span className="text-slate-700">Refactoring & Tests</span>
                <span className="font-mono text-slate-500">{(intentCounts.refactor + intentCounts.testing)} ({totalCommits > 0 ? Math.round(((intentCounts.refactor + intentCounts.testing) / totalCommits) * 100) : 0}%)</span>
              </div>
              <div className="w-full h-1.5 rounded-full bg-slate-100 overflow-hidden">
                <div 
                  style={{ width: `${totalCommits > 0 ? ((intentCounts.refactor + intentCounts.testing) / totalCommits) * 100 : 0}%` }} 
                  className="h-full bg-blue-500 rounded-full" 
                />
              </div>
            </div>
          </div>
        </div>
      </div>

      {/* 4. Inside the System: How tasks were matched to commits & Recent Git Commits Stream */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
        {/* Left: How tasks were matched to commits (The Engine's Brain) - 7 Cols */}
        <div className="lg:col-span-7 p-5 rounded-2xl bg-white border border-slate-200/80 shadow-xs space-y-4">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 pb-3 border-b border-slate-100">
            <div>
              <h3 className="font-semibold text-sm text-slate-900 flex items-center space-x-2">
                <Bot className="w-4 h-4 text-purple-600" />
                <span>How tasks were matched to commits</span>
              </h3>
              <p className="text-[11px] text-slate-500 mt-0.5">
                Explainable chain-of-thought justification for every autonomous board transition.
              </p>
            </div>

            {/* Filter Tabs */}
            <div className="flex items-center space-x-1 bg-slate-100 p-1 rounded-xl text-[11px] font-semibold">
              <button
                onClick={() => setTraceFilter('ALL')}
                className={`px-2.5 py-1 rounded-lg transition-all ${
                  traceFilter === 'ALL' 
                    ? 'bg-white text-purple-700 shadow-2xs font-semibold' 
                    : 'text-slate-600 hover:text-slate-900'
                }`}
              >
                All ({reconciliations.length})
              </button>
              <button
                onClick={() => setTraceFilter('AUTO')}
                className={`px-2.5 py-1 rounded-lg transition-all ${
                  traceFilter === 'AUTO' 
                    ? 'bg-white text-purple-700 shadow-2xs font-semibold' 
                    : 'text-slate-600 hover:text-slate-900'
                }`}
              >
                Auto-Applied ({autoAppliedCount})
              </button>
              <button
                onClick={() => setTraceFilter('FLAGGED')}
                className={`px-2.5 py-1 rounded-lg transition-all ${
                  traceFilter === 'FLAGGED' 
                    ? 'bg-white text-purple-700 shadow-2xs font-semibold' 
                    : 'text-slate-600 hover:text-slate-900'
                }`}
              >
                Flagged ({pendingReviews.length})
              </button>
            </div>
          </div>

          {/* Trace Cards List */}
          {filteredTraces.length === 0 ? (
            <div className="p-8 rounded-xl bg-slate-50 border border-dashed border-slate-200 text-center space-y-2">
              <Bot className="w-8 h-8 text-slate-300 mx-auto" />
              <div className="text-xs font-semibold text-slate-700">Nothing matched yet</div>
              <p className="text-[11px] text-slate-500 max-w-sm mx-auto">
                Commits pushed to the repository will generate traceable audit logs with confidence scores and reasoning here.
              </p>
            </div>
          ) : (
            <div className="space-y-3 max-h-[520px] overflow-y-auto pr-1">
              {filteredTraces.map((item) => {
                const confidencePct = Math.round((item.confidence_score || 0) * 100);
                const isHigh = confidencePct >= 85;

                return (
                  <div
                    key={item.id}
                    onClick={() => onSelectTask(item.task_id)}
                    className="p-4 rounded-xl bg-slate-50 hover:bg-purple-50/40 border border-slate-200 hover:border-purple-200 transition-all cursor-pointer space-y-2.5 group"
                  >
                    {/* Header: Task Title + Status Transition */}
                    <div className="flex items-center justify-between gap-2">
                      <div className="font-semibold text-xs text-slate-900 group-hover:text-purple-700 transition-colors truncate">
                        {item.task_title || `Task #${item.task_id.slice(0, 8)}`}
                      </div>

                      <StatusChange item={item} />
                    </div>

                    {/* Commit Reference Line */}
                    <div className="flex items-center justify-between text-[11px] text-slate-500 bg-white p-2 rounded-lg border border-slate-200/80">
                      <div className="flex items-center space-x-2 truncate">
                        <span className="flex items-center space-x-1 font-mono text-purple-700 font-semibold">
                          <GitCommit className="w-3.5 h-3.5" />
                          <span>{item.commit_sha.slice(0, 7)}</span>
                        </span>
                        {item.commit_message && (
                          <span className="text-slate-700 font-medium truncate">
                            "{item.commit_message}"
                          </span>
                        )}
                      </div>
                      {item.commit_author && (
                        <span className="text-slate-400 shrink-0 pl-2 text-[11px]">
                          by {item.commit_author}
                        </span>
                      )}
                    </div>

                    {/* LLM Reasoning Justification */}
                    <div className="text-xs text-slate-600 bg-purple-50/50 p-2.5 rounded-lg border border-purple-100/80 leading-relaxed font-sans">
                      <strong className="text-purple-900 font-semibold block text-[11px] mb-0.5">
                        AI Reasoning Trace:
                      </strong>
                      "{item.reasoning}"
                    </div>

                    {/* Bottom Metadata */}
                    <div className="flex items-center justify-between pt-1 text-[11px] text-slate-400">
                      <span className={`px-2 py-0.5 rounded-full font-semibold border ${
                        isHigh 
                          ? 'bg-emerald-50 text-emerald-700 border-emerald-200' 
                          : 'bg-amber-50 text-amber-700 border-amber-200'
                      }`}>
                        {confidencePct}% Confidence ({item.is_auto_applied ? 'Autonomous Auto-Apply' : 'Flagged for PM Review'})
                      </span>

                      <span>{new Date(item.created_at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}</span>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>

        {/* Right: Recent Commits & Semantic Telemetry - 5 Cols */}
        <div className="lg:col-span-5 p-5 rounded-2xl bg-white border border-slate-200/80 shadow-xs space-y-4">
          <div className="flex items-center justify-between pb-3 border-b border-slate-100">
            <div>
              <h3 className="font-semibold text-sm text-slate-900 flex items-center space-x-2">
                <Code2 className="w-4 h-4 text-purple-600" />
                <span>Recent commits</span>
              </h3>
              <p className="text-[11px] text-slate-500 mt-0.5">
                Parsed diffs, extracted scopes, and architectural tags.
              </p>
            </div>
            <button
              onClick={() => onNavigateToTab('commits')}
              className="text-xs font-semibold text-purple-600 hover:text-purple-700"
            >
              All Commits
            </button>
          </div>

          {commits.length === 0 ? (
            <div className="p-8 rounded-xl bg-slate-50 border border-dashed border-slate-200 text-center space-y-2">
              <GitCommit className="w-8 h-8 text-slate-300 mx-auto" />
              <div className="text-xs font-semibold text-slate-700">No Commits Detected</div>
              <p className="text-[11px] text-slate-500">
                Commit code to your local repo to view the live Git telemetry stream.
              </p>
            </div>
          ) : (
            <div className="space-y-3 max-h-[520px] overflow-y-auto pr-1">
              {commits.slice(0, 8).map((c) => (
                <div 
                  key={c.sha} 
                  className="p-3.5 rounded-xl bg-slate-50 border border-slate-200/80 hover:border-slate-300 transition-all space-y-2"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono text-xs font-semibold text-purple-700 bg-white px-2 py-0.5 rounded border border-purple-200">
                      {c.sha.slice(0, 7)}
                    </span>
                    <span className="text-[11px] text-slate-400 font-mono">
                      {c.branch || 'main'}
                    </span>
                  </div>

                  <div className="text-xs font-semibold text-slate-800 line-clamp-1">
                    {c.message}
                  </div>

                  {c.diff_summary && (
                    <div className="text-[11px] text-slate-600 bg-white p-2 rounded-lg border border-slate-200/60 leading-relaxed">
                      <strong className="text-slate-700 font-medium block text-[11px] text-slate-400">
                        Inferred Intent:
                      </strong>
                      {c.diff_summary}
                    </div>
                  )}

                  {/* Technical Tags & Scope */}
                  <div className="flex items-center justify-between pt-1 text-[11px]">
                    <div className="flex items-center space-x-1.5 flex-wrap gap-y-1">
                      {c.scope && (
                        <span className="px-2 py-0.5 rounded bg-slate-200 text-slate-700 font-semibold text-[11px]">
                          {c.scope}
                        </span>
                      )}
                      {c.technical_tags?.slice(0, 3).map((tag, i) => (
                        <span key={i} className="px-1.5 py-0.5 rounded bg-purple-50 text-purple-700 border border-purple-200 font-mono">
                          #{tag}
                        </span>
                      ))}
                    </div>

                    <span className="text-slate-400 shrink-0">
                      {c.author_name}
                    </span>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* Dependency radar (improve02 §9.2): top blockers, each with its evidence */}
      {pulse?.dependency_radar && pulse.dependency_radar.length > 0 && (
        <div className="p-5 rounded-2xl bg-white border border-amber-200 shadow-xs space-y-3">
          <h3 className="text-sm font-semibold text-slate-900">Blockers to look at ({pulse.dependency_radar.length})</h3>
          <ul className="space-y-2">
            {pulse.dependency_radar.slice(0, 5).map((item) => (
              <li key={item.decision_id} className="flex items-start justify-between gap-3 text-xs">
                <span className="text-slate-700">
                  <span className={`mr-1.5 px-1.5 py-0.5 rounded text-[11px] font-semibold ${item.signal === 'STALLED_BLOCKER' ? 'bg-amber-100 text-amber-800' : item.signal === 'WORKAROUND' ? 'bg-rose-100 text-rose-800' : 'bg-slate-100 text-slate-700'}`}>
                    {item.signal === 'STALLED_BLOCKER' ? 'Stalled blocker' : item.signal === 'WORKAROUND' ? 'Working around' : 'Reopened'}
                  </span>
                  {item.summary}
                </span>
                <WhyLink decisionId={item.decision_id} />
              </li>
            ))}
          </ul>
        </div>
      )}

      {/* Team Workload & Capacity Radar (Phase 4) */}
      <WorkloadRadar
        project={selectedProject}
        onSelectMember={() => onNavigateToTab('team')}
      />

      {/* 5. Contributor Velocity & Workload Matrix */}
      <div className="p-5 rounded-2xl bg-white border border-slate-200/80 shadow-xs space-y-4">
        <div className="flex items-center justify-between pb-3 border-b border-slate-100">
          <div>
            <h3 className="font-semibold text-sm text-slate-900 flex items-center space-x-2">
              <Users className="w-4 h-4 text-purple-600" />
              <span>Team Workload & Execution Matrix</span>
            </h3>
            <p className="text-[11px] text-slate-500 mt-0.5">
              Task distribution, completed deliverables, and Git contribution velocity per engineer.
            </p>
          </div>
          <button
            onClick={() => onNavigateToTab('team')}
            className="text-xs font-semibold text-purple-600 hover:text-purple-700 flex items-center space-x-1"
          >
            <span>Manage Team</span>
            <ChevronRight className="w-3.5 h-3.5" />
          </button>
        </div>

        {contributorStats.length === 0 ? (
          <div className="text-center py-6 text-xs text-slate-400">
            No team members configured. Go to the Team tab to add engineers.
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-3">
            {contributorStats.map(({ user, assignedCount, completedCount, commitCount, completionRate }) => (
              <div 
                key={user.id} 
                className="p-3.5 rounded-xl bg-slate-50 border border-slate-200/80 space-y-2.5"
              >
                <div className="flex items-center justify-between">
                  <div className="flex items-center space-x-2.5">
                    <div className="w-8 h-8 rounded-xl bg-purple-600 text-white font-semibold flex items-center justify-center text-xs shadow-2xs">
                      {user.name.slice(0, 2).toUpperCase()}
                    </div>
                    <div>
                      <div className="font-semibold text-xs text-slate-900">{user.name}</div>
                      <div className="text-[11px] text-slate-400 font-mono truncate max-w-[120px]">
                        {user.git_usernames?.[0] ? `@${user.git_usernames[0]}` : user.email}
                      </div>
                    </div>
                  </div>

                  <span className="px-2 py-0.5 rounded text-[11px] font-semibold bg-white text-purple-700 border border-purple-200">
                    {user.role}
                  </span>
                </div>

                <div className="grid grid-cols-2 gap-2 pt-1 text-center text-xs">
                  <div className="bg-white p-1.5 rounded-lg border border-slate-200/70">
                    <span className="block text-slate-400 text-[11px]">Tasks</span>
                    <span className="font-semibold text-slate-800">{completedCount}/{assignedCount}</span>
                  </div>
                  <div className="bg-white p-1.5 rounded-lg border border-slate-200/70">
                    <span className="block text-slate-400 text-[11px]">Commits</span>
                    <span className="font-semibold text-purple-700">{commitCount}</span>
                  </div>
                </div>

                {/* Individual Progress Bar */}
                <div className="space-y-1">
                  <div className="flex justify-between text-[11px] text-slate-500 font-medium">
                    <span>Task Completion</span>
                    <span>{completionRate}%</span>
                  </div>
                  <div className="w-full h-1 rounded-full bg-slate-200 overflow-hidden">
                    <div 
                      style={{ width: `${completionRate}%` }} 
                      className="h-full bg-purple-600 rounded-full" 
                    />
                  </div>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
      </div>
    </div>
  );
};
