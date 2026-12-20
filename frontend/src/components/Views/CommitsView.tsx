import React, { useState, useEffect } from 'react';
import { Commit, Repository } from '../../types';
import { api } from '../../services/api';
import { 
  Clock, 
  User, 
  CheckCircle2, 
  AlertTriangle, 
  Loader2,
  RotateCw,
  FolderGit2
} from 'lucide-react';

interface CommitsViewProps {
  selectedRepo: Repository | null;
}

export const CommitsView: React.FC<CommitsViewProps> = ({ selectedRepo }) => {
  const [commits, setCommits] = useState<Commit[]>([]);
  const [loading, setLoading] = useState(false);
  const [filterTag, setFilterTag] = useState<string>('ALL');

  const fetchCommits = async () => {
    setLoading(true);
    try {
      const data = await api.getCommits(selectedRepo?.id);
      setCommits(data);
    } catch (err) {
      console.error('Failed to load commits:', err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchCommits();
  }, [selectedRepo]);

  // Extract unique technical tags across commits
  const allTags = Array.from(
    new Set(commits.flatMap((c) => c.technical_tags || []))
  );

  const filteredCommits = commits.filter((c) => {
    if (filterTag === 'ALL') return true;
    return c.technical_tags?.includes(filterTag);
  });

  return (
    <div className="flex-1 overflow-y-auto">
      <div className="px-4 sm:px-7 pt-6 pb-12 w-full max-w-[1600px] mx-auto space-y-6">
      {/* View Header */}
      <div className="flex items-end justify-between gap-4 pb-4 border-b-[3px] border-ink">
        <div>
          <h1 className="text-[44px] sm:text-[64px] font-black tracking-[-0.035em] leading-[0.9] text-ink">Commits</h1>
          <p className="text-[14px] leading-[1.45] text-slate-600 mt-3 max-w-[480px]">
            Every commit WIPit has read, what it changed and which task it moved.
          </p>
        </div>

        <button
          onClick={fetchCommits}
          disabled={loading}
          className="flex items-center space-x-1.5 px-3.5 py-2 rounded-xl bg-white hover:bg-slate-50 border border-slate-200 text-xs font-semibold text-slate-700 hover:text-slate-900 transition-all shadow-xs disabled:opacity-50"
        >
          <RotateCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin text-purple-600' : ''}`} />
          <span>Refresh</span>
        </button>
      </div>

      {/* Filter Bar */}
      {allTags.length > 0 && (
        <div className="flex items-center space-x-2 overflow-x-auto pb-1">
          <span className="text-xs text-slate-500 font-semibold">Filter Tag:</span>
          <button
            onClick={() => setFilterTag('ALL')}
            className={`px-3 py-1 rounded-xl text-xs font-semibold transition-all ${
              filterTag === 'ALL'
                ? 'bg-purple-600 text-white shadow-purple-sm'
                : 'bg-white text-slate-600 border border-slate-200 hover:bg-slate-50'
            }`}
          >
            All ({commits.length})
          </button>
          {allTags.map((tag) => (
            <button
              key={tag}
              onClick={() => setFilterTag(tag)}
              className={`px-3 py-1 rounded-xl text-xs font-semibold transition-all ${
                filterTag === tag
                  ? 'bg-purple-600 text-white shadow-purple-sm'
                  : 'bg-white text-slate-600 border border-slate-200 hover:bg-slate-50'
              }`}
            >
              #{tag}
            </button>
          ))}
        </div>
      )}

      {/* Commits List */}
      {loading ? (
        <div className="p-16 text-center text-slate-400 text-sm flex items-center justify-center space-x-2">
          <Loader2 className="w-4 h-4 animate-spin text-purple-600" />
          <span>Loading processed commits...</span>
        </div>
      ) : filteredCommits.length === 0 ? (
        <div className="p-16 rounded-2xl bg-white border border-slate-200 shadow-xs text-center space-y-2">
          <FolderGit2 className="w-10 h-10 text-slate-300 mx-auto" />
          <h3 className="text-sm font-semibold text-slate-700">No Commits Found</h3>
          <p className="text-xs text-slate-500 max-w-sm mx-auto">
            Run a repository scan or push commits with the WIPIT Git post-commit hook installed to view real-time diff extractions.
          </p>
        </div>
      ) : (
        <div className="space-y-3">
          {filteredCommits.map((commit) => {
            const isProcessed = commit.processing_status === 'PROCESSED';
            const isPending = commit.processing_status === 'PENDING';
            const isFailed = commit.processing_status === 'FAILED';

            return (
              <div
                key={commit.sha}
                className="p-5 rounded-2xl bg-white border border-slate-200 shadow-card hover:shadow-card-hover transition-all space-y-3"
              >
                {/* Header row */}
                <div className="flex items-start justify-between gap-4">
                  <div className="flex items-center space-x-2.5 min-w-0">
                    <span className="font-mono text-xs font-semibold text-purple-700 bg-purple-50 px-2.5 py-1 rounded-lg border border-purple-200 shrink-0">
                      {commit.sha.slice(0, 7)}
                    </span>
                    <span className="font-semibold text-sm text-slate-900 truncate">
                      {commit.message}
                    </span>
                  </div>

                  {/* Processing Status badge */}
                  <span
                    className={`px-2.5 py-0.5 rounded-full text-[11px] font-semibold shrink-0 border flex items-center space-x-1 ${
                      isProcessed
                        ? 'bg-emerald-50 text-emerald-700 border-emerald-200'
                        : isPending
                        ? 'bg-amber-50 text-amber-700 border-amber-200'
                        : 'bg-rose-50 text-rose-700 border-rose-200'
                    }`}
                  >
                    {isProcessed && <CheckCircle2 className="w-3 h-3" />}
                    {isPending && <Clock className="w-3 h-3 animate-spin" />}
                    {isFailed && <AlertTriangle className="w-3 h-3" />}
                    <span>{commit.processing_status}</span>
                  </span>
                </div>

                {/* Diff Summary */}
                {commit.diff_summary && (
                  <p className="text-xs text-slate-700 leading-relaxed bg-slate-50 p-3 rounded-xl border border-slate-200/80">
                    {commit.diff_summary}
                  </p>
                )}

                {/* Meta details & tags */}
                <div className="flex items-center justify-between pt-1 text-[11px] text-slate-500 flex-wrap gap-2">
                  <div className="flex items-center space-x-3">
                    <span className="flex items-center space-x-1">
                      <User className="w-3 h-3 text-slate-400" />
                      <span className="text-slate-700 font-semibold">{commit.author_name}</span>
                    </span>
                    <span>•</span>
                    <span>{new Date(commit.committed_at).toLocaleString()}</span>
                    <span>•</span>
                    <span className="font-mono text-purple-700 bg-purple-50 px-1.5 py-0.5 rounded border border-purple-100">
                      {commit.branch}
                    </span>
                  </div>

                  {/* Tags */}
                  {commit.technical_tags && commit.technical_tags.length > 0 && (
                    <div className="flex items-center space-x-1.5 flex-wrap">
                      {commit.technical_tags.map((tag) => (
                        <span
                          key={tag}
                          className="px-2 py-0.5 rounded-lg bg-purple-50 text-purple-700 border border-purple-200 text-[11px] font-mono font-semibold"
                        >
                          #{tag}
                        </span>
                      ))}
                    </div>
                  )}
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
