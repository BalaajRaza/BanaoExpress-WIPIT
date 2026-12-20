import React, { useState } from 'react';
import { Reconciliation, Commit, Task } from '../../types';
import { 
  Bot, 
  UserCheck, 
  GitCommit, 
  ShieldCheck, 
  Sparkles,
  Search
} from 'lucide-react';
import { StatusChange, reviewState, REVIEW_STATE_LABEL } from '../../utils/status';

interface ActivityFeedViewProps {
  reconciliations: Reconciliation[];
  commits: Commit[];
  tasks: Task[];
  onSelectTask: (taskId: string) => void;
  onNavigateToTab?: (tab: any) => void;
}

export const ActivityFeedView: React.FC<ActivityFeedViewProps> = ({
  reconciliations,
  commits: _commits,
  tasks,
  onSelectTask,
  onNavigateToTab: _onNavigateToTab
}) => {
  const [filterType, setFilterType] = useState<'ALL' | 'WAITING' | 'AI' | 'HUMAN'>('ALL');
  const [searchQuery, setSearchQuery] = useState('');

  // Map tasks for quick lookup
  const taskMap = new Map<string, Task>();
  tasks.forEach((t) => taskMap.set(t.id, t));

  // Filter items
  const filteredItems = reconciliations.filter((item) => {
    const state = reviewState(item);
    if (filterType === 'AI' && state !== 'APPLIED') return false;
    if (filterType === 'WAITING' && state !== 'WAITING') return false;
    if (filterType === 'HUMAN' && state !== 'APPROVED' && state !== 'REJECTED') return false;

    if (searchQuery.trim()) {
      const q = searchQuery.toLowerCase();
      const matchesReason = item.reasoning.toLowerCase().includes(q);
      const matchesTitle = item.task_title?.toLowerCase().includes(q) || false;
      const matchesAuthor = item.commit_author?.toLowerCase().includes(q) || false;
      const matchesSha = item.commit_sha.toLowerCase().includes(q);
      return matchesReason || matchesTitle || matchesAuthor || matchesSha;
    }
    return true;
  });

  return (
    <div className="flex-1 overflow-y-auto">
      <div className="px-4 sm:px-7 pt-6 pb-12 w-full max-w-[1600px] mx-auto space-y-6">
      {/* Header Banner */}
      <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-4 pb-4 border-b-[3px] border-ink">
        <div>
          <h1 className="text-[44px] sm:text-[64px] font-black tracking-[-0.035em] leading-[0.9] text-ink">Activity</h1>
          <p className="text-[14px] leading-[1.45] text-slate-600 mt-3 max-w-[480px]">
            What WIPit suggested or changed from your commits, and what your team decided.
          </p>
        </div>

        <div className="flex items-center space-x-2">
          {/* Filter Pills */}
          <div className="flex items-center bg-white p-1 rounded-xl border border-slate-200 text-xs shadow-2xs">
            <button
              type="button"
              onClick={() => setFilterType('ALL')}
              className={`px-3 py-1 rounded-lg font-semibold transition-colors ${
                filterType === 'ALL' ? 'bg-purple-600 text-white shadow-xs' : 'text-slate-600 hover:text-slate-900'
              }`}
            >
              All Events ({reconciliations.length})
            </button>
            <button
              type="button"
              onClick={() => setFilterType('WAITING')}
              className={`px-3 py-1 rounded-lg font-semibold transition-colors whitespace-nowrap ${
                filterType === 'WAITING' ? 'bg-purple-600 text-white shadow-xs' : 'text-slate-600 hover:text-slate-900'
              }`}
            >
              Waiting
            </button>
            <button
              type="button"
              onClick={() => setFilterType('AI')}
              className={`px-3 py-1 rounded-lg font-semibold transition-colors flex items-center space-x-1 ${
                filterType === 'AI' ? 'bg-purple-600 text-white shadow-xs' : 'text-slate-600 hover:text-slate-900'
              }`}
            >
              <Bot className="w-3.5 h-3.5" />
              <span>Done by WIPit</span>
            </button>
            <button
              type="button"
              onClick={() => setFilterType('HUMAN')}
              className={`px-3 py-1 rounded-lg font-semibold transition-colors flex items-center space-x-1 ${
                filterType === 'HUMAN' ? 'bg-purple-600 text-white shadow-xs' : 'text-slate-600 hover:text-slate-900'
              }`}
            >
              <UserCheck className="w-3.5 h-3.5" />
              <span>Reviewed</span>
            </button>
          </div>
        </div>
      </div>

      {/* Search Input Bar */}
      <div className="relative">
        <Search className="w-4 h-4 text-slate-400 absolute left-3.5 top-1/2 -translate-y-1/2" />
        <input
          type="text"
          value={searchQuery}
          onChange={(e) => setSearchQuery(e.target.value)}
          placeholder="Search activity by task title, reasoning, commit hash, or author..."
          className="w-full pl-10 pr-4 py-2.5 rounded-xl border border-slate-200 bg-white text-xs text-slate-800 placeholder-slate-400 focus:outline-none focus:ring-2 focus:ring-purple-500/20 focus:border-purple-500"
        />
      </div>

      {/* Timeline List */}
      {filteredItems.length === 0 ? (
        <div className="p-16 rounded-2xl bg-white border border-slate-200 shadow-xs text-center space-y-3">
          <Sparkles className="w-8 h-8 text-slate-400 mx-auto" />
          <h3 className="text-sm font-semibold text-slate-800">No Activity Events Found</h3>
          <p className="text-xs text-slate-500 max-w-sm mx-auto">
            {searchQuery ? 'Try clearing your search query or filter.' : 'Changes made by people and by WIPit show up here as commits come in.'}
          </p>
        </div>
      ) : (
        <div className="relative pl-6 space-y-6 before:content-[''] before:absolute before:left-2.5 before:top-3 before:bottom-3 before:w-0.5 before:bg-slate-200">
          {filteredItems.map((item, idx) => {
            const state = reviewState(item);
            const isHuman = state !== 'APPLIED';
            const confidencePct = Math.round(item.confidence_score * 100);
            const task = taskMap.get(item.task_id);

            return (
              <div key={item.id || idx} className="relative group">
                {/* Timeline Node Icon */}
                <div
                  className={`absolute -left-6 top-1 w-5 h-5 rounded-full border-2 bg-white flex items-center justify-center transition-transform group-hover:scale-110 ${
                    isHuman
                      ? 'border-amber-500 text-amber-600'
                      : 'border-purple-600 text-purple-600'
                  }`}
                >
                  <div className={`w-2 h-2 rounded-full ${isHuman ? 'bg-amber-500' : 'bg-purple-600'}`} />
                </div>

                {/* Event Card */}
                <div className="bg-white rounded-2xl border border-slate-200 p-4 md:p-5 shadow-card hover:border-purple-300 transition-all space-y-3">
                  <div className="flex items-center justify-between flex-wrap gap-2">
                    <div className="flex items-center space-x-2">
                      <span
                        className={`text-[11px] font-semibold px-2 py-0.5 rounded-full border flex items-center space-x-1 ${
                          isHuman
                            ? 'bg-amber-50 text-amber-800 border-amber-200'
                            : 'bg-purple-50 text-purple-700 border-purple-200'
                        }`}
                      >
                        {isHuman ? <UserCheck className="w-3 h-3" /> : <Bot className="w-3 h-3" />}
                        <span>{REVIEW_STATE_LABEL[state]}</span>
                      </span>

                      <button
                        type="button"
                        onClick={() => onSelectTask(item.task_id)}
                        className="text-xs font-semibold text-slate-900 hover:text-purple-600 transition-colors underline decoration-dotted"
                      >
                        {task ? task.title : item.task_title || `Task #${item.task_id.slice(0, 8)}`}
                      </button>
                    </div>

                    <div className="flex items-center space-x-2 text-xs">
                      <StatusChange item={item} />
                      <span className="text-[11px] text-slate-400">
                        {new Date(item.created_at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}
                      </span>
                    </div>
                  </div>

                  {/* Commit info line */}
                  <div className="flex items-center space-x-2 text-xs text-slate-600 bg-slate-50 px-3 py-1.5 rounded-xl border border-slate-100">
                    <span className="font-mono text-purple-700 font-semibold flex items-center space-x-1">
                      <GitCommit className="w-3.5 h-3.5" />
                      <span>{item.commit_sha.slice(0, 7)}</span>
                    </span>
                    {item.commit_message && (
                      <span className="truncate font-medium text-slate-700">
                        "{item.commit_message}"
                      </span>
                    )}
                    {item.commit_author && (
                      <span className="text-slate-400 shrink-0 ml-auto text-[11px]">
                        by {item.commit_author}
                      </span>
                    )}
                  </div>

                  {/* Decision Explanation */}
                  <div className="text-xs text-slate-600 leading-relaxed font-normal pl-1">
                    <p>{item.reasoning}</p>
                  </div>

                  {/* Footer confidence & date */}
                  <div className="flex items-center justify-between text-[11px] text-slate-400 pt-1 border-t border-slate-100">
                    <span className="flex items-center space-x-1 text-purple-700 font-medium">
                      <ShieldCheck className="w-3.5 h-3.5 text-purple-600" />
                      <span>AI confidence: {confidencePct}%</span>
                    </span>
                    <span>{new Date(item.created_at).toLocaleDateString()}</span>
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      )}
      </div>
    </div>
  );
};

