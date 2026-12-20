import React, { useState, useEffect, useMemo } from 'react';
import { 
  Repository, 
  Task, 
  Commit, 
  Reconciliation 
} from '../../types';
import { api } from '../../services/api';
import { ActiveTab } from '../Layout/Sidebar';
import { 
  Code2, 
  GitCommit, 
  RotateCw, 
  Bot, 
  CheckCircle2, 
  FileCode, 
  Layers, 
  ExternalLink,
  FolderGit2,
  Activity
} from 'lucide-react';
import { StatusChange, reviewState, statusLabel, REVIEW_STATE_LABEL } from '../../utils/status';

interface CodeIntelligenceViewProps {
  selectedRepo: Repository | null;
  commits: Commit[];
  tasks: Task[];
  reconciliations: Reconciliation[];
  onSelectTask: (taskId: string) => void;
  onNavigateToTab: (tab: ActiveTab) => void;
  onScanRepo: () => void;
  isScanning: boolean;
}

interface ParsedDiffLine {
  type: 'add' | 'del' | 'hunk' | 'header' | 'context';
  text: string;
  oldNum?: number;
  newNum?: number;
}

export const CodeIntelligenceView: React.FC<CodeIntelligenceViewProps> = ({
  selectedRepo,
  commits,
  tasks,
  reconciliations,
  onSelectTask,
  onNavigateToTab: _onNavigateToTab,
  onScanRepo,
  isScanning
}) => {
  const [selectedSha, setSelectedSha] = useState<string | null>(null);
  const [commitDetail, setCommitDetail] = useState<any>(null);
  const [loadingDetail, setLoadingDetail] = useState(false);
  const [activeFileIndex, setActiveFileIndex] = useState(0);
  const [searchQuery, setSearchQuery] = useState('');

  // Auto-select latest commit if none selected
  useEffect(() => {
    if (commits.length > 0 && !selectedSha) {
      setSelectedSha(commits[0].sha);
    }
  }, [commits, selectedSha]);

  // Fetch full commit diff and changed files when selectedSha changes
  useEffect(() => {
    if (!selectedSha) {
      setCommitDetail(null);
      return;
    }

    let isCurrent = true;
    setLoadingDetail(true);
    setCommitDetail(null);  // never show the previous commit's changes under this one

    api.getCommitDetail(selectedSha)
      .then((data) => {
        if (isCurrent) {
          setCommitDetail(data);
          setActiveFileIndex(0);
        }
      })
      .catch((err) => {
        console.error('Failed to load commit detail:', err);
      })
      .finally(() => {
        if (isCurrent) {
          setLoadingDetail(false);
        }
      });

    return () => {
      isCurrent = false;
    };
  }, [selectedSha]);

  // Selected commit object
  const currentCommit = useMemo(() => {
    return commits.find((c) => c.sha === selectedSha) || commits[0] || null;
  }, [commits, selectedSha]);

  // Reconciliation record matching this commit
  const matchingRecon = useMemo(() => {
    if (!selectedSha) return null;
    return reconciliations.find((r) => r.commit_sha === selectedSha) || null;
  }, [reconciliations, selectedSha]);

  // Matched task (if any)
  const matchedTask = useMemo(() => {
    if (!matchingRecon) return null;
    return tasks.find((t) => t.id === matchingRecon.task_id) || null;
  }, [matchingRecon, tasks]);

  // Filtered commits list
  const filteredCommits = useMemo(() => {
    if (!searchQuery.trim()) return commits;
    const q = searchQuery.toLowerCase();
    return commits.filter(
      (c) =>
        c.message.toLowerCase().includes(q) ||
        c.sha.toLowerCase().includes(q) ||
        c.author_name?.toLowerCase().includes(q) ||
        c.diff_summary?.toLowerCase().includes(q)
    );
  }, [commits, searchQuery]);

  // Parse Raw Git Diff into interactive colored lines
  const parsedDiffLines = useMemo(() => {
    const rawDiff: string = commitDetail?.diff || '';
    if (!rawDiff) return [];

    const lines = rawDiff.split('\n');
    const result: ParsedDiffLine[] = [];
    let oldCounter = 1;
    let newCounter = 1;

    for (const line of lines) {
      if (line.startsWith('diff --git') || line.startsWith('index ') || line.startsWith('--- ') || line.startsWith('+++ ')) {
        result.push({ type: 'header', text: line });
      } else if (line.startsWith('@@')) {
        // Parse hunk header: @@ -1,5 +1,12 @@
        const match = line.match(/@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@/);
        if (match) {
          oldCounter = parseInt(match[1], 10);
          newCounter = parseInt(match[2], 10);
        }
        result.push({ type: 'hunk', text: line });
      } else if (line.startsWith('+')) {
        result.push({ type: 'add', text: line.substring(1), newNum: newCounter++ });
      } else if (line.startsWith('-')) {
        result.push({ type: 'del', text: line.substring(1), oldNum: oldCounter++ });
      } else {
        result.push({ type: 'context', text: line.startsWith(' ') ? line.substring(1) : line, oldNum: oldCounter++, newNum: newCounter++ });
      }
    }
    return result;
  }, [commitDetail]);

  // Extracted entities from diff summary & technical tags
  const extractedEntities = useMemo(() => {
    if (!currentCommit) return [];
    const entities: Array<{ type: string; label: string }> = [];

    // Infer endpoints
    const diff = commitDetail?.diff || '';
    const endpointMatches = diff.match(/(?:GET|POST|PUT|DELETE|PATCH)\s+([/a-zA-Z0-9_-]+)/g);
    if (endpointMatches) {
      endpointMatches.slice(0, 3).forEach((ep: string) => {
        entities.push({ type: 'ENDPOINT', label: ep });
      });
    }

    // Infer functions or classes
    const funcMatches = diff.match(/def\s+([a-zA-Z0-9_]+)\s*\(/g);
    if (funcMatches) {
      funcMatches.slice(0, 3).forEach((fn: string) => {
        const name = fn.replace('def ', '').replace('(', '').trim();
        entities.push({ type: 'FUNCTION', label: `${name}()` });
      });
    }

    const classMatches = diff.match(/class\s+([a-zA-Z0-9_]+)/g);
    if (classMatches) {
      classMatches.slice(0, 2).forEach((cl: string) => {
        const name = cl.replace('class ', '').trim();
        entities.push({ type: 'CLASS', label: name });
      });
    }

    // Fallback to tags if regex didn't find specific AST code
    if (entities.length === 0 && currentCommit.technical_tags) {
      currentCommit.technical_tags.forEach((tag) => {
        entities.push({ type: 'MODULE', label: tag });
      });
    }

    return entities;
  }, [currentCommit, commitDetail]);

  const changedFiles = commitDetail?.changed_files || [];
  const confidenceScore = matchingRecon ? Math.round(matchingRecon.confidence_score * 100) : 0;

  return (
    <div className="flex-1 overflow-y-auto">
      <div className="px-4 sm:px-7 pt-6 pb-12 w-full max-w-[1600px] mx-auto space-y-6">
      {/* 1. Header: Operational Breadcrumbs & Context Header */}
      <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-4 pb-4 border-b-[3px] border-ink">
        <div>
          <h1 className="text-[44px] sm:text-[64px] font-black tracking-[-0.035em] leading-[0.9] text-ink">Code</h1>
          <p className="text-[14px] leading-[1.45] text-slate-600 mt-3 max-w-[480px]">
            What each commit changed, what it was for, and which acceptance criteria it meets.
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

      {/* 2. Three-Column Spatial Architecture */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
        
        {/* ================= COLUMN 1: Ingested Commits Stream (3.5 Cols) ================= */}
        <div className="lg:col-span-4 p-4 rounded-2xl bg-white border border-slate-200/80 shadow-xs space-y-3">
          <div className="flex items-center justify-between pb-2 border-b border-slate-100">
            <div className="flex items-center space-x-2">
              <GitCommit className="w-4 h-4 text-purple-600" />
              <h3 className="font-semibold text-xs text-slate-900">
                Commits ({commits.length})
              </h3>
            </div>
          </div>

          {/* Search Box */}
          <input
            type="text"
            placeholder="Search commits or intent..."
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            className="w-full px-3 py-1.5 rounded-xl bg-slate-50 border border-slate-200 text-xs text-slate-800 placeholder-slate-400 focus:bg-white focus:outline-none focus:ring-2 focus:ring-purple-500/20 focus:border-purple-500 transition-all font-sans"
          />

          {/* Commits List */}
          <div className="space-y-2 max-h-[640px] overflow-y-auto pr-1">
            {filteredCommits.length === 0 ? (
              <div className="p-8 text-center text-xs text-slate-400">
                No commits found matching query.
              </div>
            ) : (
              filteredCommits.map((c) => {
                const isSelected = c.sha === selectedSha;
                const matchedRecon = reconciliations.find((r) => r.commit_sha === c.sha);

                return (
                  <div
                    key={c.sha}
                    onClick={() => setSelectedSha(c.sha)}
                    className={`p-3 rounded-xl border transition-all cursor-pointer space-y-2 ${
                      isSelected
                        ? 'bg-purple-50/70 border-purple-300 ring-2 ring-purple-500/10 shadow-xs'
                        : 'bg-slate-50/70 hover:bg-slate-100/60 border-slate-200/80'
                    }`}
                  >
                    <div className="flex items-center justify-between gap-1">
                      <span className="font-mono text-[11px] font-semibold text-purple-700 bg-white px-1.5 py-0.5 rounded border border-purple-200">
                        {c.sha.slice(0, 7)}
                      </span>
                      <span className="text-[11px] text-slate-400 font-mono">
                        {c.branch || 'main'}
                      </span>
                    </div>

                    <div className="text-xs font-semibold text-slate-900 line-clamp-1">
                      {c.message}
                    </div>

                    {c.diff_summary && (
                      <div className="text-[11px] text-slate-500 line-clamp-2 leading-relaxed">
                        {c.diff_summary}
                      </div>
                    )}

                    {/* Footer Tags & Task Link */}
                    <div className="flex items-center justify-between pt-1 border-t border-slate-200/60 text-[11px]">
                      <span className="text-slate-500 font-medium">
                        {c.author_name}
                      </span>

                      {matchedRecon ? (
                        <span className="flex items-center space-x-1 font-semibold text-purple-700 bg-purple-100/80 px-2 py-0.5 rounded-full">
                          <CheckCircle2 className="w-3 h-3 text-purple-600" />
                          <span>{reviewState(matchedRecon) === 'WAITING' ? 'Waiting for approval' : 'Linked to a task'}</span>
                        </span>
                      ) : (
                        <span className="text-slate-400">No task</span>
                      )}
                    </div>
                  </div>
                );
              })
            )}
          </div>
        </div>

        {/* ================= COLUMN 2: Code Diff & LLM Semantic Extraction (5 Cols) ================= */}
        <div className="lg:col-span-5 space-y-4">
          {/* Top Panel: LLM Inferred Intent Callout Banner */}
          <div className="p-4 rounded-2xl bg-white border border-slate-200/80 shadow-xs space-y-3">
            <div className="flex items-center justify-between">
              <div className="flex items-center space-x-2">
                <Bot className="w-4 h-4 text-purple-600" />
                <span className="text-xs font-semibold text-slate-900">
                  What this commit does
                </span>
              </div>
              {currentCommit?.progress_indicator && (
                <span className="px-2 py-0.5 rounded text-[11px] font-mono font-semibold bg-purple-50 text-purple-700 border border-purple-200">
                  {currentCommit.progress_indicator.replace(/_/g, ' ').toLowerCase()}
                </span>
              )}
            </div>

            {currentCommit?.diff_summary ? (
              <div className="p-3 rounded-xl bg-purple-50/60 border border-purple-100/90 text-xs text-slate-700 leading-relaxed space-y-1">
                <p>"{currentCommit.diff_summary}"</p>
              </div>
            ) : (
              <div className="text-xs text-slate-500 italic p-3 rounded-xl bg-slate-50 border border-slate-200">
                Analysing the code change...
              </div>
            )}

            {/* Scope & Tags */}
            <div className="flex items-center space-x-2 flex-wrap gap-y-1 text-xs">
              {currentCommit?.scope && (
                <span className="px-2 py-0.5 rounded bg-slate-200 text-slate-700 font-semibold text-[11px]">
                  {currentCommit.scope}
                </span>
              )}
              {currentCommit?.technical_tags?.map((tag, i) => (
                <span key={i} className="px-2 py-0.5 rounded bg-purple-50 text-purple-700 border border-purple-200 text-[11px] font-mono font-semibold">
                  #{tag}
                </span>
              ))}
            </div>
          </div>

          {/* Main Panel: Interactive Code Diff Viewer */}
          <div className="p-4 rounded-2xl bg-white border border-slate-200/80 shadow-xs space-y-3">
            <div className="flex items-center justify-between pb-2 border-b border-slate-100">
              <div className="flex items-center space-x-2">
                <FileCode className="w-4 h-4 text-purple-600" />
                <span className="font-mono text-xs font-semibold text-slate-800">
                  {changedFiles.length > 0 
                    ? changedFiles[activeFileIndex]?.path || changedFiles[0]?.path 
                    : 'Code changes'}
                </span>
              </div>
              <div className="flex items-center space-x-2 text-[11px] font-mono">
                {changedFiles.length > 0 && (
                  <span className="text-emerald-700 font-semibold">
                    +{changedFiles[activeFileIndex]?.lines_added || 0}
                  </span>
                )}
                {changedFiles.length > 0 && (
                  <span className="text-rose-600 font-semibold">
                    -{changedFiles[activeFileIndex]?.lines_deleted || 0}
                  </span>
                )}
              </div>
            </div>

            {/* Multiple files tab switcher if applicable */}
            {changedFiles.length > 1 && (
              <div className="flex items-center space-x-1.5 overflow-x-auto pb-1 text-[11px] font-mono">
                {changedFiles.map((f: any, idx: number) => (
                  <button
                    key={idx}
                    onClick={() => setActiveFileIndex(idx)}
                    className={`px-2.5 py-1 rounded-lg border transition-all truncate max-w-[180px] ${
                      activeFileIndex === idx
                        ? 'bg-purple-100 text-purple-800 border-purple-300 font-semibold'
                        : 'bg-slate-50 text-slate-600 border-slate-200 hover:bg-slate-100'
                    }`}
                  >
                    {f.path.split('/').pop()}
                  </button>
                ))}
              </div>
            )}

            {/* Diff Lines Terminal View */}
            <div className="rounded-xl bg-[#0D1117] text-slate-200 font-mono text-[11px] max-h-[460px] overflow-y-auto overflow-x-auto p-3 shadow-inner space-y-0.5 select-text">
              {loadingDetail ? (
                <div className="text-slate-400 py-8 text-center">Loading code diff...</div>
              ) : parsedDiffLines.length === 0 ? (
                <div className="text-slate-400 py-8 text-center italic">
                  {!currentCommit ? 'Select a commit to view its changes.'
                    : commitDetail?.diff_error || (commitDetail ? 'This commit changes no lines.' : "The changes couldn't be loaded. Select the commit again.")}
                </div>
              ) : (
                parsedDiffLines.map((line, idx) => {
                  if (line.type === 'add') {
                    return (
                      <div key={idx} className="flex items-center bg-[#1F3A2B] text-[#7EE787] px-1 rounded-xs">
                        <span className="w-8 text-right text-slate-500 shrink-0 select-none pr-2 text-[11px]">
                          {line.newNum}
                        </span>
                        <span className="w-4 text-emerald-400 shrink-0 select-none">+</span>
                        <span className="whitespace-pre">{line.text}</span>
                      </div>
                    );
                  }
                  if (line.type === 'del') {
                    return (
                      <div key={idx} className="flex items-center bg-[#3D1D24] text-[#FFA198] px-1 rounded-xs">
                        <span className="w-8 text-right text-slate-500 shrink-0 select-none pr-2 text-[11px]">
                          {line.oldNum}
                        </span>
                        <span className="w-4 text-rose-400 shrink-0 select-none">-</span>
                        <span className="whitespace-pre">{line.text}</span>
                      </div>
                    );
                  }
                  if (line.type === 'hunk') {
                    return (
                      <div key={idx} className="text-[#79C0FF] bg-[#161B22] px-1 py-0.5 rounded text-[11px] my-1 font-semibold select-none">
                        {line.text}
                      </div>
                    );
                  }
                  return (
                    <div key={idx} className="flex items-center text-slate-300 px-1 hover:bg-[#161B22]">
                      <span className="w-8 text-right text-slate-600 shrink-0 select-none pr-2 text-[11px]">
                        {line.newNum || line.oldNum}
                      </span>
                      <span className="w-4 text-transparent shrink-0 select-none"> </span>
                      <span className="whitespace-pre">{line.text}</span>
                    </div>
                  );
                })
              )}
            </div>
          </div>
        </div>

        {/* ================= COLUMN 3: Real-Time Context Graph & Task Impact (3 Cols) ================= */}
        <div className="lg:col-span-3 space-y-4">
          
          {/* Card A: Extracted Code Entities (AST) */}
          <div className="p-4 rounded-2xl bg-white border border-slate-200/80 shadow-xs space-y-3">
            <div className="flex items-center justify-between pb-2 border-b border-slate-100">
              <div className="flex items-center space-x-1.5">
                <Code2 className="w-4 h-4 text-purple-600" />
                <h4 className="font-semibold text-xs text-slate-900">Code touched</h4>
              </div>
            </div>

            {extractedEntities.length === 0 ? (
              <div className="text-xs text-slate-400 italic py-2">
                No high-level entities extracted.
              </div>
            ) : (
              <div className="space-y-2">
                {extractedEntities.map((ent, idx) => (
                  <div key={idx} className="flex items-center justify-between p-2 rounded-xl bg-slate-50 border border-slate-200/70 text-xs">
                    <span className="font-mono text-slate-800 font-semibold truncate max-w-[150px]">
                      {ent.label}
                    </span>
                    <span className="text-[11px] font-semibold px-1.5 py-0.5 rounded font-mono bg-white text-purple-700 border border-purple-200 shadow-2xs">
                      {ent.type}
                    </span>
                  </div>
                ))}
              </div>
            )}
          </div>

          {/* Card B: Affected Kanban Task & Acceptance Verification */}
          <div className="p-4 rounded-2xl bg-white border border-slate-200/80 shadow-xs space-y-3">
            <div className="flex items-center justify-between pb-2 border-b border-slate-100">
              <div className="flex items-center space-x-1.5">
                <Layers className="w-4 h-4 text-purple-600" />
                <h4 className="font-semibold text-xs text-slate-900">Linked task</h4>
              </div>
              {matchedTask && (
                <span className="text-[11px] font-semibold text-emerald-700 bg-emerald-50 px-2 py-0.5 rounded-full border border-emerald-200">
                  {confidenceScore}% Match
                </span>
              )}
            </div>

            {matchedTask ? (
              <div className="space-y-3">
                <div className="p-3 rounded-xl bg-purple-50/60 border border-purple-200 space-y-2">
                  <div className="flex items-center justify-between">
                    <span className="text-[11px] font-semibold text-purple-700 font-mono">
                      #{matchedTask.id.slice(0, 8)}
                    </span>
                    <span className="px-2 py-0.5 rounded text-[11px] font-semibold bg-white text-purple-800 border border-purple-200">
                      {statusLabel(matchedTask.status)}
                    </span>
                  </div>

                  <h5 className="text-xs font-semibold text-slate-900">
                    {matchedTask.title}
                  </h5>

                  {matchingRecon && (
                    <div className="flex items-center justify-between gap-2 pt-1 border-t border-purple-100">
                      <StatusChange item={matchingRecon} />
                      <span className="text-[11px] text-slate-500">{REVIEW_STATE_LABEL[reviewState(matchingRecon)]}</span>
                    </div>
                  )}
                </div>

                {/* The task's acceptance criteria (no verdicts here: those are under Why) */}
                {matchedTask.acceptance_criteria && matchedTask.acceptance_criteria.length > 0 && (
                  <div className="space-y-1.5">
                    <span className="text-[11px] font-semibold text-slate-500 block">
                      Acceptance criteria:
                    </span>
                    <div className="space-y-1">
                      {matchedTask.acceptance_criteria.map((crit, idx) => (
                        <div key={idx} className="flex items-start space-x-1.5 text-[11px] text-slate-700">
                          <span className="text-slate-400 shrink-0">•</span>
                          <span className="line-clamp-2">{crit}</span>
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                <button
                  onClick={() => onSelectTask(matchedTask.id)}
                  className="w-full flex items-center justify-center space-x-1.5 px-3 py-1.5 rounded-xl bg-slate-100 hover:bg-purple-50 text-purple-700 font-semibold text-xs transition-all border border-slate-200"
                >
                  <span>Open Task Details</span>
                  <ExternalLink className="w-3 h-3" />
                </button>
              </div>
            ) : (
              <div className="p-5 text-center text-xs text-slate-400 space-y-1">
                <p>No task directly tied to this commit.</p>
                <p className="text-[11px]">Infrastructure, dependency, or general documentation update.</p>
              </div>
            )}
          </div>

          {/* Card C: Agent Autonomous Action Trace */}
          <div className="p-4 rounded-2xl bg-white border border-slate-200/80 shadow-xs space-y-3">
            <div className="flex items-center space-x-1.5 pb-2 border-b border-slate-100">
              <Activity className="w-4 h-4 text-purple-600" />
              <h4 className="font-semibold text-xs text-slate-900">What WIPit did</h4>
            </div>

            <div className="space-y-2 text-xs">
              <div className="flex items-start space-x-2">
                <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600 shrink-0 mt-0.5" />
                <div>
                  <div className="font-semibold text-slate-800 text-[11px]">Secrets removed</div>
                  <div className="text-[11px] text-slate-400">Before the change is read</div>
                </div>
              </div>

              <div className="flex items-start space-x-2">
                <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600 shrink-0 mt-0.5" />
                <div>
                  <div className="font-semibold text-slate-800 text-[11px]">Change summarised</div>
                  <div className="text-[11px] text-slate-400">WIPit AI</div>
                </div>
              </div>

              <div className="flex items-start space-x-2">
                <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600 shrink-0 mt-0.5" />
                <div>
                  <div className="font-semibold text-slate-800 text-[11px]">Board</div>
                  <div className="text-[11px] text-slate-400">
                    {!matchingRecon ? 'No task linked to this commit'
                      : reviewState(matchingRecon) === 'WAITING' ? `Suggested ${statusLabel(matchingRecon.new_status)}: waiting for approval`
                      : reviewState(matchingRecon) === 'REJECTED' ? 'Suggestion rejected'
                      : `Moved to ${statusLabel(matchingRecon.new_status)}`}
                  </div>
                </div>
              </div>
            </div>
          </div>

        </div>
      </div>
      </div>
    </div>
  );
};
