import React, { useState } from 'react';
import { Repository } from '../../types';
import { api, ApiError } from '../../services/api';
import { 
  FolderGit2, 
  Plus, 
  RotateCw, 
  Terminal, 
  Trash2, 
  GitBranch, 
  Folder,
  CheckCircle2,
  X
} from 'lucide-react';

interface RepoViewProps {
  repositories: Repository[];
  onRepoAdded: () => void;
  onRepoDeleted: (id: string) => void;
}

export const RepoView: React.FC<RepoViewProps> = ({
  repositories,
  onRepoAdded,
  onRepoDeleted
}) => {
  const [showAddModal, setShowAddModal] = useState(false);
  const [name, setName] = useState('');
  const [path, setPath] = useState('');
  const [branch, setBranch] = useState('main');
  const [submitting, setSubmitting] = useState(false);
  const [actionStatus, setActionStatus] = useState<{ [repoId: string]: string }>({});

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!name.trim() || !path.trim()) return;

    setSubmitting(true);
    try {
      const payload = {
        name: name.trim(),
        local_path: path.trim(),
        default_branch: branch.trim() || 'main'
      };
      try {
        await api.createRepository(payload);
      } catch (err) {
        // D7: the folder is not a Git repo. Only initialize one with explicit consent.
        if (err instanceof ApiError && err.detail?.state === 'NOT_A_REPO') {
          const ok = window.confirm(`${err.detail.message}

Initialize a new Git repository in this folder?`);
          if (!ok) return;
          await api.createRepository({ ...payload, init_if_missing: true });
        } else {
          throw err;
        }
      }
      setShowAddModal(false);
      setName('');
      setPath('');
      setBranch('main');
      onRepoAdded();
    } catch (err) {
      alert(`Failed to add repository: ${err instanceof Error ? err.message : err}`);
    } finally {
      setSubmitting(false);
    }
  };

  const handleInstallHook = async (repo: Repository) => {
    setActionStatus((prev) => ({ ...prev, [repo.id]: 'Installing hook...' }));
    try {
      const res = await api.installHook(repo.id);
      setActionStatus((prev) => ({ ...prev, [repo.id]: `Hook installed: ${res.hook_path}` }));
      setTimeout(() => {
        setActionStatus((prev) => {
          const next = { ...prev };
          delete next[repo.id];
          return next;
        });
      }, 5000);
    } catch (err) {
      alert(`Failed to install hook: ${err}`);
      setActionStatus((prev) => {
        const next = { ...prev };
        delete next[repo.id];
        return next;
      });
    }
  };

  const handleScan = async (repo: Repository) => {
    setActionStatus((prev) => ({ ...prev, [repo.id]: 'Scanning repository...' }));
    try {
      const res = await api.scanRepository(repo.id);
      setActionStatus((prev) => ({ ...prev, [repo.id]: res.message || 'Scan completed' }));
      setTimeout(() => {
        setActionStatus((prev) => {
          const next = { ...prev };
          delete next[repo.id];
          return next;
        });
      }, 5000);
    } catch (err) {
      alert(`Failed to scan repository: ${err}`);
      setActionStatus((prev) => {
        const next = { ...prev };
        delete next[repo.id];
        return next;
      });
    }
  };

  const handleDelete = async (repo: Repository) => {
    if (!confirm(`Are you sure you want to remove "${repo.name}"? Tasks associated with this repository will also be deleted.`)) {
      return;
    }
    try {
      await api.deleteRepository(repo.id);
      onRepoDeleted(repo.id);
    } catch (err) {
      alert(`Failed to delete repository: ${err}`);
    }
  };

  return (
    <div className="flex-1 overflow-y-auto">
      <div className="px-4 sm:px-7 pt-6 pb-12 w-full max-w-[1600px] mx-auto space-y-6">
      {/* Header */}
      <div className="flex items-end justify-between gap-4 pb-4 border-b-[3px] border-ink">
        <div>
          <h1 className="text-[44px] sm:text-[64px] font-black tracking-[-0.035em] leading-[0.9] text-ink">Repositories</h1>
          <p className="text-[14px] leading-[1.45] text-slate-600 mt-3 max-w-[480px]">
            The Git repositories WIPit reads. Every new commit is matched to the tasks it worked on.
          </p>
        </div>

        <button
          onClick={() => setShowAddModal(true)}
          className="shiny-btn flex items-center space-x-1.5 px-4 py-2 rounded-xl text-white font-semibold text-xs shadow-purple-sm transition-all active:scale-[0.98]"
        >
          <Plus className="w-4 h-4 stroke-[2.5]" />
          <span>Add Repository</span>
        </button>
      </div>

      {/* Repository Cards */}
      {repositories.length === 0 ? (
        <div className="p-16 rounded-2xl bg-white border border-slate-200 shadow-xs text-center space-y-3">
          <FolderGit2 className="w-12 h-12 text-slate-300 mx-auto" />
          <h3 className="text-sm font-semibold text-slate-700">No Repositories Registered</h3>
          <p className="text-xs text-slate-500 max-w-sm mx-auto">
            Click "Add Repository" above to point WIPIT to a local git project directory on your machine.
          </p>
        </div>
      ) : (
        <div className="space-y-4">
          {repositories.map((repo) => (
            <div
              key={repo.id}
              className="p-5 rounded-2xl bg-white border border-slate-200 shadow-card hover:shadow-card-hover transition-all space-y-4"
            >
              <div className="flex items-start justify-between gap-4">
                <div>
                  <div className="flex items-center space-x-2.5">
                    <h3 className="font-semibold text-base text-slate-900">{repo.name}</h3>
                    <span className="flex items-center space-x-1 font-mono text-xs px-2.5 py-0.5 rounded-full bg-purple-50 text-purple-700 border border-purple-200">
                      <GitBranch className="w-3 h-3" />
                      <span>{repo.default_branch}</span>
                    </span>
                  </div>

                  <div className="flex items-center space-x-2 text-xs font-mono text-slate-500 mt-1.5">
                    <Folder className="w-3.5 h-3.5 text-purple-600" />
                    <span className="bg-slate-50 px-2 py-0.5 rounded border border-slate-200/80">
                      {repo.local_path}
                    </span>
                  </div>
                </div>

                <button
                  onClick={() => handleDelete(repo)}
                  className="p-2 rounded-xl text-slate-400 hover:text-rose-600 hover:bg-rose-50 transition-colors"
                  title="Remove repository"
                >
                  <Trash2 className="w-4 h-4" />
                </button>
              </div>

              {/* Status or Hook result banner */}
              {actionStatus[repo.id] && (
                <div className="p-3 rounded-xl bg-purple-50 border border-purple-200 text-xs text-purple-800 flex items-center space-x-2">
                  <CheckCircle2 className="w-4 h-4 text-purple-600 shrink-0" />
                  <span className="font-mono truncate">{actionStatus[repo.id]}</span>
                </div>
              )}

              {/* Action buttons */}
              <div className="flex items-center justify-between pt-2 border-t border-slate-100 text-xs">
                <div className="flex items-center space-x-2 text-slate-400 font-mono text-[11px]">
                  <span>Last SHA:</span>
                  <span className="text-slate-700 font-semibold bg-slate-50 px-2 py-0.5 rounded border border-slate-200">
                    {repo.last_processed_sha ? repo.last_processed_sha.slice(0, 8) : 'None processed'}
                  </span>
                </div>

                <div className="flex items-center space-x-2.5">
                  <button
                    onClick={() => handleScan(repo)}
                    className="flex items-center space-x-1.5 px-3.5 py-1.5 rounded-xl bg-slate-50 hover:bg-slate-100 text-slate-700 border border-slate-200 font-semibold transition-all shadow-xs"
                  >
                    <RotateCw className="w-3.5 h-3.5 text-purple-600" />
                    <span>Scan Now</span>
                  </button>

                  <button
                    onClick={() => handleInstallHook(repo)}
                    className="flex items-center space-x-1.5 px-3.5 py-1.5 rounded-xl bg-purple-50 hover:bg-purple-100 text-purple-700 border border-purple-200 font-semibold transition-all shadow-xs"
                    title="Install zero-latency post-commit hook directly into repo's .git/hooks"
                  >
                    <Terminal className="w-3.5 h-3.5" />
                    <span>Install Git Hook</span>
                  </button>
                </div>
              </div>
            </div>
          ))}
        </div>
      )}

      {/* Add Repo Modal */}
      {showAddModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-900/30 animate-in fade-in duration-150">
          <div className="w-full max-w-lg bg-white border border-slate-200 rounded-2xl p-6 shadow-elevated space-y-5">
            <div className="flex items-center justify-between pb-3 border-b border-slate-100">
              <div>
                <h3 className="text-base font-semibold text-slate-900">Register Local Repository</h3>
                <p className="text-xs text-slate-500 mt-0.5">
                  Provide the local filesystem path to a Git repository on this machine.
                </p>
              </div>
              <button
                onClick={() => setShowAddModal(false)}
                className="p-1.5 rounded-lg text-slate-400 hover:text-slate-600 hover:bg-slate-100"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <form onSubmit={handleCreate} className="space-y-4">
              <div>
                <label className="block text-xs font-semibold text-slate-600 mb-1.5">
                  Display Name
                </label>
                <input
                  type="text"
                  required
                  placeholder="e.g. poc-dashboard"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  className="w-full bg-slate-50 border border-slate-200 text-slate-900 rounded-xl px-3.5 py-2 text-sm focus:bg-white focus:outline-none focus:ring-2 focus:ring-purple-500/20 focus:border-purple-500 font-semibold"
                />
              </div>

              <div>
                <label className="block text-xs font-semibold text-slate-600 mb-1.5">
                  Absolute Local Path
                </label>
                <input
                  type="text"
                  required
                  placeholder="e.g. C:\Users\you\code\my-app"
                  value={path}
                  onChange={(e) => setPath(e.target.value)}
                  className="w-full bg-slate-50 border border-slate-200 font-mono text-xs text-slate-900 rounded-xl px-3.5 py-2 focus:bg-white focus:outline-none focus:ring-2 focus:ring-purple-500/20 focus:border-purple-500"
                />
              </div>

              <div>
                <label className="block text-xs font-semibold text-slate-600 mb-1.5">
                  Default Branch
                </label>
                <input
                  type="text"
                  required
                  value={branch}
                  onChange={(e) => setBranch(e.target.value)}
                  className="w-full bg-slate-50 border border-slate-200 text-slate-900 rounded-xl px-3.5 py-2 text-sm focus:bg-white focus:outline-none focus:ring-2 focus:ring-purple-500/20 focus:border-purple-500 font-mono font-medium"
                />
              </div>

              <div className="flex items-center justify-end space-x-3 pt-3 border-t border-slate-100">
                <button
                  type="button"
                  onClick={() => setShowAddModal(false)}
                  className="px-4 py-2 rounded-xl text-xs font-semibold text-slate-600 hover:text-slate-900"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={submitting}
                  className="shiny-btn px-5 py-2.5 rounded-xl text-white font-semibold text-xs shadow-purple-sm transition-all disabled:opacity-50"
                >
                  {submitting ? 'Adding...' : 'Register Repository'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
      </div>
    </div>
  );
};
