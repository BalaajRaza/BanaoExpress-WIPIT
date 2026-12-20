import React, { useState, useEffect } from 'react';
import { createPortal } from 'react-dom';
import { Job } from '../../types';
import { api } from '../../services/api';
import { useSSE } from '../../hooks/useSSE';
import { session } from '../../services/session';
import { Loader2, AlertTriangle, RefreshCw, X } from 'lucide-react';

interface JobActivityIndicatorProps {
  projectId?: string | null;
}

export const JobActivityIndicator: React.FC<JobActivityIndicatorProps> = ({ projectId }) => {
  const [jobs, setJobs] = useState<Job[]>([]);
  const [isOpen, setIsOpen] = useState(false);
  const [isRetrying, setIsRetrying] = useState<string | null>(null);

  const fetchJobs = async () => {
    try {
      const activeJobs = await api.getJobs({ project_id: projectId || undefined });
      setJobs(activeJobs);
    } catch {
      // Ignore background fetch error
    }
  };

  useEffect(() => {
    fetchJobs();
    const interval = setInterval(fetchJobs, 10000);
    return () => clearInterval(interval);
  }, [projectId]);

  useSSE({
    onJobProgress: () => fetchJobs(),
    onJobFinished: () => fetchJobs(),
    onJobFailed: () => fetchJobs(),
  }, session.token());

  const runningJob = jobs.find((j) => j.status === 'RUNNING');
  const queuedJobs = jobs.filter((j) => j.status === 'QUEUED');
  const failedJobs = jobs.filter((j) => j.status === 'FAILED');

  const handleRetry = async (jobId: string) => {
    try {
      setIsRetrying(jobId);
      await api.retryJob(jobId);
      await fetchJobs();
    } catch (err: any) {
      alert(`Failed to retry job: ${err.message || err}`);
    } finally {
      setIsRetrying(null);
    }
  };

  return (
    <>
      {/* Activity Pill */}
      {runningJob ? (
        <button
          onClick={() => setIsOpen(true)}
          className="flex items-center space-x-2 px-3 py-1 rounded-full bg-purple-50 hover:bg-purple-100 border border-purple-200 text-purple-700 text-xs font-medium transition-all shadow-2xs"
          title="Click to view background job details"
        >
          <Loader2 className="w-3.5 h-3.5 animate-spin text-purple-600" />
          <span className="truncate max-w-[160px] sm:max-w-[220px]">
            {runningJob.progress_message || `Running ${runningJob.job_type}`}
            {queuedJobs.length > 0 && ` (${queuedJobs.length} queued)`}
          </span>
        </button>
      ) : failedJobs.length > 0 ? (
        <button
          onClick={() => setIsOpen(true)}
          className="flex items-center space-x-1.5 px-2.5 py-1 rounded-full bg-red-50 hover:bg-red-100 border border-red-200 text-red-700 text-xs font-semibold transition-all shadow-2xs"
          title="Click to inspect failed background jobs"
        >
          <AlertTriangle className="w-3.5 h-3.5 text-red-500" />
          <span className="whitespace-nowrap">{failedJobs.length} failed job{failedJobs.length > 1 ? 's' : ''}</span>
        </button>
      ) : null}

      {/* Background Jobs Inspector Modal */}
      {isOpen && createPortal(
        <div className="fixed inset-0 z-50 bg-slate-900/40 flex items-center justify-center p-4 animate-in fade-in-0 duration-150">
          <div className="bg-white w-full max-w-lg rounded-2xl shadow-2xl border border-slate-200 overflow-hidden flex flex-col max-h-[80vh]">
            <div className="px-5 py-4 border-b border-slate-100 flex items-center justify-between">
              <div>
                <h3 className="font-semibold text-sm text-slate-900">Background work</h3>
                <p className="text-xs text-slate-500">Matching commits to tasks and indexing your code</p>
              </div>
              <button
                onClick={() => setIsOpen(false)}
                className="p-1 rounded-lg text-slate-400 hover:text-slate-600 hover:bg-slate-100 transition-colors"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <div className="p-5 overflow-y-auto space-y-3 flex-1">
              {jobs.length === 0 ? (
                <div className="py-8 text-center text-slate-400 text-xs">
                  No background jobs recorded yet.
                </div>
              ) : (
                jobs.slice(0, 15).map((job) => (
                  <div
                    key={job.id}
                    className={`p-3 rounded-xl border text-xs space-y-1.5 ${
                      job.status === 'RUNNING'
                        ? 'bg-purple-50/60 border-purple-200'
                        : job.status === 'FAILED'
                        ? 'bg-red-50/60 border-red-200'
                        : job.status === 'SUCCEEDED'
                        ? 'bg-slate-50 border-slate-200'
                        : 'bg-amber-50/60 border-amber-200'
                    }`}
                  >
                    <div className="flex items-center justify-between">
                      <span className="font-semibold text-slate-900 font-mono">{job.job_type}</span>
                      <div className="flex items-center space-x-2">
                        <span
                          className={`px-2 py-0.5 rounded-full font-semibold text-[11px] ${
                            job.status === 'RUNNING'
                              ? 'bg-purple-100 text-purple-700'
                              : job.status === 'FAILED'
                              ? 'bg-red-100 text-red-700'
                              : job.status === 'SUCCEEDED'
                              ? 'bg-emerald-100 text-emerald-700'
                              : 'bg-amber-100 text-amber-700'
                          }`}
                        >
                          {job.status}
                        </span>
                        {job.status === 'FAILED' && (
                          <button
                            onClick={() => handleRetry(job.id)}
                            disabled={isRetrying === job.id}
                            className="px-2 py-0.5 rounded bg-white hover:bg-slate-100 border border-slate-200 text-slate-700 font-semibold text-[11px] flex items-center space-x-1"
                          >
                            <RefreshCw className={`w-3 h-3 ${isRetrying === job.id ? 'animate-spin' : ''}`} />
                            <span>Retry</span>
                          </button>
                        )}
                      </div>
                    </div>

                    <p className="text-slate-600 text-[11px]">{job.progress_message || 'No details'}</p>

                    {job.error && (
                      <div className="p-2 rounded bg-red-100/70 text-red-800 text-[11px] font-mono whitespace-pre-wrap">
                        {job.error}
                      </div>
                    )}

                    <div className="text-[11px] text-slate-400 font-mono">
                      Created: {new Date(job.created_at).toLocaleTimeString()}
                      {job.attempts > 1 && ` • Attempts: ${job.attempts}`}
                    </div>
                  </div>
                ))
              )}
            </div>

            <div className="px-5 py-3 border-t border-slate-100 flex items-center justify-end bg-slate-50">
              <button
                onClick={() => setIsOpen(false)}
                className="px-4 py-1.5 rounded-xl bg-purple-600 hover:bg-purple-700 text-white font-semibold text-xs shadow-xs"
              >
                Close
              </button>
            </div>
          </div>
        </div>,
        document.body,
      )}
    </>
  );
};
