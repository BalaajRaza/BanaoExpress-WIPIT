import React, { useState, useEffect } from 'react';
import { 
  Settings, 
  X, 
  FolderGit2, 
  GitBranch, 
  Trash2, 
  Loader2, 
  AlertCircle, 
  Check,
  Building2,
  Rocket,
  Smartphone,
  Cpu,
  FileCode
} from 'lucide-react';
import { Repository, Project, ProjectArchetype } from '../../types';
import { api } from '../../services/api';
import { AIDecision } from '../../types';
import { CloudConsent } from '../Explain/CloudConsent';

interface ProjectSettingsModalProps {
  isOpen: boolean;
  onClose: () => void;
  project: Project | null;
  repositories: Repository[];
  totalProjectsCount?: number;
  onProjectUpdated: (project: Project) => void;
  onProjectDeleted: (projectId: string) => void;
}

const ARCHETYPES: Array<{ id: ProjectArchetype; label: string; icon: React.ElementType }> = [
  { id: 'FINTECH', label: 'Fintech & Ledgers', icon: Building2 },
  { id: 'SAAS', label: 'B2B SaaS Platform', icon: Rocket },
  { id: 'MOBILE', label: 'Mobile & Real-Time Sync', icon: Smartphone },
  { id: 'API', label: 'Microservices & Mesh', icon: Cpu },
  { id: 'CUSTOM', label: 'Custom Canvas', icon: FileCode }
];

export const ProjectSettingsModal: React.FC<ProjectSettingsModalProps> = ({
  isOpen,
  onClose,
  project,
  repositories,
  onProjectUpdated,
  onProjectDeleted
}) => {
  const [name, setName] = useState('');
  const [description, setDescription] = useState('');
  const [archetype, setArchetype] = useState<ProjectArchetype>('CUSTOM');
  const [repoId, setRepoId] = useState<string>('');
  const [defaultBranch, setDefaultBranch] = useState('main');
  const [trustLevel, setTrustLevel] = useState<'SHADOW' | 'ASSISTED' | 'AUTONOMOUS'>('SHADOW');
  const [savedTrustLevel, setSavedTrustLevel] = useState<string | null>(null);
  const [cloudConsent, setCloudConsent] = useState({ cloud_documents_allowed: false, cloud_commits_allowed: false });
  const [savedCloudConsent, setSavedCloudConsent] = useState(cloudConsent);
  const [egress, setEgress] = useState<AIDecision[]>([]);

  const [isSaving, setIsSaving] = useState(false);
  const [isDeleting, setIsDeleting] = useState(false);
  const [confirmingDelete, setConfirmingDelete] = useState(false);
  const [confirmText, setConfirmText] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  useEffect(() => {
    if (project && isOpen) {
      // This modal stays mounted while closed, so state from the last project (e.g. a finished delete) must
      // not carry over: that left "Delete Workspace" spinning and disabled for good.
      setIsDeleting(false);
      setConfirmingDelete(false);
      setConfirmText('');
      setName(project.name);
      setDescription(project.description || '');
      setArchetype(project.archetype);
      setRepoId(project.repo_id || '');
      setDefaultBranch(project.default_branch || 'main');
      setError(null);
      setSuccessMsg(null);
      api.getEgressLog(project.id).then(setEgress).catch(() => setEgress([]));
      api.getProjectSettings(project.id)
        .then((res) => {
          const level = res?.effective?.trust_level || 'SHADOW';
          setTrustLevel(level);
          setSavedTrustLevel(level);
          const consent = {
            cloud_documents_allowed: !!res?.effective?.cloud_documents_allowed,
            cloud_commits_allowed: !!res?.effective?.cloud_commits_allowed,
          };
          setCloudConsent(consent);
          setSavedCloudConsent(consent);

        })
        .catch(() => setSavedTrustLevel(null));
    }
  }, [project, isOpen]);

  if (!isOpen || !project) return null;

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!name.trim()) {
      setError('Project name is required.');
      return;
    }

    setIsSaving(true);
    setError(null);
    setSuccessMsg(null);

    try {
      // 1. Update project entity
      const updatedProj = await api.updateProject(project.id, {
        name: name.trim(),
        description: description.trim() || undefined,
        archetype,
        repo_id: repoId || null,
        default_branch: defaultBranch.trim() || 'main'
      });

      // 2. AI autonomy (stored in project settings)
      const aiUpdates: Record<string, any> = {};
      if (savedTrustLevel !== null && trustLevel !== savedTrustLevel) aiUpdates.trust_level = trustLevel;
      if (cloudConsent.cloud_documents_allowed !== savedCloudConsent.cloud_documents_allowed) aiUpdates.cloud_documents_allowed = cloudConsent.cloud_documents_allowed;
      if (cloudConsent.cloud_commits_allowed !== savedCloudConsent.cloud_commits_allowed) aiUpdates.cloud_commits_allowed = cloudConsent.cloud_commits_allowed;
      if (Object.keys(aiUpdates).length > 0) {
        await api.updateProjectSettings(project.id, aiUpdates);
        if (aiUpdates.trust_level) setSavedTrustLevel(trustLevel);
        setSavedCloudConsent(cloudConsent);
      }

      onProjectUpdated(updatedProj);
      setSuccessMsg('Project settings saved successfully.');
      setTimeout(() => setSuccessMsg(null), 3000);
    } catch (err: any) {
      setError(err.message || 'Failed to update project settings.');
    } finally {
      setIsSaving(false);
    }
  };

  // Typed confirmation, like deleting a GitHub repository.
  const confirmPhrase = `KICKit-${project.name}`;
  const canDelete = confirmText === confirmPhrase && !isDeleting;

  const closeDeleteDialog = () => {
    if (isDeleting) return;
    setConfirmingDelete(false);
    setConfirmText('');
  };

  const handleDelete = async () => {
    if (!canDelete) return;
    setIsDeleting(true);
    setError(null);
    try {
      await api.deleteProject(project.id);
      setConfirmingDelete(false);
      setConfirmText('');
      onProjectDeleted(project.id);
      onClose();
    } catch (err: any) {
      setError(err.message || 'Failed to delete project.');
    } finally {
      setIsDeleting(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 bg-slate-900/40 flex items-center justify-center p-4 animate-in fade-in-0 duration-150">
      <div 
        className="w-full max-w-xl bg-white rounded-2xl shadow-2xl border border-slate-200 overflow-hidden flex flex-col max-h-[90vh] animate-in zoom-in-95 duration-150"
        onClick={e => e.stopPropagation()}
      >
        {/* Header */}
        <div className="flex items-center justify-between px-6 py-4 border-b border-slate-100 bg-slate-50/50">
          <div className="flex items-center space-x-2.5">
            <div className="w-8 h-8 rounded-xl bg-purple-50 border border-purple-100 text-purple-600 flex items-center justify-center">
              <Settings className="w-4 h-4" />
            </div>
            <div>
              <h2 className="text-base font-semibold text-slate-900">Project Workspace Settings</h2>
              <p className="text-xs text-slate-500 font-normal">Scoped thresholds, Git linkage & AI preferences</p>
            </div>
          </div>
          <button 
            onClick={onClose}
            className="p-1.5 rounded-lg text-slate-400 hover:text-slate-600 hover:bg-slate-100 transition-colors"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {error && (
          <div className="mx-6 mt-4 p-3 rounded-xl bg-rose-50 border border-rose-200 text-rose-700 text-xs flex items-center space-x-2">
            <AlertCircle className="w-4 h-4 shrink-0" />
            <span>{error}</span>
          </div>
        )}

        {successMsg && (
          <div className="mx-6 mt-4 p-3 rounded-xl bg-emerald-50 border border-emerald-200 text-emerald-700 text-xs flex items-center space-x-2">
            <Check className="w-4 h-4 shrink-0" />
            <span>{successMsg}</span>
          </div>
        )}

        <form onSubmit={handleSave} className="p-6 space-y-5 overflow-y-auto">
          {/* Project Name & Archetype */}
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <div className="sm:col-span-2 space-y-1.5">
              <label className="text-xs font-semibold text-slate-700">Project Name</label>
              <input
                type="text"
                value={name}
                onChange={e => setName(e.target.value)}
                className="w-full px-3 py-2 rounded-xl border border-slate-200 text-xs text-slate-800 focus:bg-white focus:outline-none focus:ring-2 focus:ring-purple-500/20 focus:border-purple-500 transition-colors font-medium"
                required
              />
            </div>

            <div className="space-y-1.5">
              <label className="text-xs font-semibold text-slate-700">Project type</label>
              <select
                value={archetype}
                onChange={e => setArchetype(e.target.value as ProjectArchetype)}
                className="w-full px-3 py-2 rounded-xl border border-slate-200 text-xs text-slate-800 bg-slate-50 focus:bg-white focus:outline-none focus:ring-2 focus:ring-purple-500/20 focus:border-purple-500 transition-colors font-medium cursor-pointer"
              >
                {ARCHETYPES.map(a => (
                  <option key={a.id} value={a.id}>{a.label}</option>
                ))}
              </select>
            </div>
          </div>

          {/* Description */}
          <div className="space-y-1.5">
            <label className="text-xs font-semibold text-slate-700">Description</label>
            <textarea
              value={description}
              onChange={e => setDescription(e.target.value)}
              rows={2}
              className="w-full px-3 py-2 rounded-xl border border-slate-200 text-xs text-slate-800 focus:bg-white focus:outline-none focus:ring-2 focus:ring-purple-500/20 focus:border-purple-500 transition-colors font-normal resize-none"
            />
          </div>

          {/* Git Linkage */}
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 pt-1 border-t border-slate-100">
            <div className="space-y-1.5">
              <label className="text-xs font-semibold text-slate-700 flex items-center space-x-1.5">
                <FolderGit2 className="w-3.5 h-3.5 text-purple-600" />
                <span>Target Repository</span>
              </label>
              <select
                value={repoId}
                onChange={e => {
                  setRepoId(e.target.value);
                  const matched = repositories.find(r => r.id === e.target.value);
                  if (matched) setDefaultBranch(matched.default_branch);
                }}
                className="w-full px-3 py-2 rounded-xl border border-slate-200 text-xs text-slate-800 bg-slate-50 focus:bg-white focus:outline-none focus:ring-2 focus:ring-purple-500/20 focus:border-purple-500 transition-colors font-medium cursor-pointer"
              >
                <option value="">No Repository Linked</option>
                {repositories.map(r => (
                  <option key={r.id} value={r.id}>{r.name} ({r.default_branch})</option>
                ))}
              </select>
            </div>

            <div className="space-y-1.5">
              <label className="text-xs font-semibold text-slate-700 flex items-center space-x-1.5">
                <GitBranch className="w-3.5 h-3.5 text-purple-600" />
                <span>Observed Branch</span>
              </label>
              <input
                type="text"
                value={defaultBranch}
                onChange={e => setDefaultBranch(e.target.value)}
                className="w-full px-3 py-2 rounded-xl border border-slate-200 text-xs text-slate-800 focus:bg-white focus:outline-none focus:ring-2 focus:ring-purple-500/20 focus:border-purple-500 transition-colors font-medium"
              />
            </div>
          </div>

          {/* AI autonomy (improve02 §4.3) */}
          <fieldset className="space-y-2 pt-2 border-t border-slate-100">
            <legend className="text-xs font-semibold text-slate-700 pt-3">How much WIPIT may do on its own</legend>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
              {([
                ['SHADOW', 'Shadow', 'Suggests only; cards wait in In Review for your approval'],
                ['ASSISTED', 'Assisted', 'Starting work is automatic; completion needs you'],
                ['AUTONOMOUS', 'Autonomous', 'Confident updates on the default branch are automatic'],
              ] as const).map(([id, title, hint]) => (
                <label
                  key={id}
                  className={`p-3 rounded-xl border cursor-pointer text-xs ${
                    trustLevel === id ? 'border-purple-600 bg-purple-50/50' : 'border-slate-200 hover:bg-slate-50'
                  }`}
                >
                  <input
                    type="radio"
                    name="trust_level"
                    value={id}
                    checked={trustLevel === id}
                    onChange={() => setTrustLevel(id)}
                    className="sr-only"
                  />
                  <span className="font-semibold text-slate-900 block">{title}</span>
                  <span className="text-[11px] text-slate-500">{hint}</span>
                </label>
              ))}
            </div>
            <p className="text-[11px] text-slate-400">Fallback (non-AI) results and reassignments always need your approval. Every automatic change can be undone.</p>
            {egress.length > 0 && (
              <details className="text-[11px] text-slate-600">
                <summary className="cursor-pointer font-semibold">AI activity: {egress.length} recent request(s) sent to a cloud provider</summary>
                <ul className="mt-1 space-y-0.5">
                  {egress.map((d) => (
                    <li key={d.id} className="flex justify-between gap-2">
                      <span>{d.kind.replace(/_/g, ' ').toLowerCase()}</span>
                      <span className="text-slate-400">{d.created_at ? new Date(d.created_at).toLocaleString() : ''}</span>
                    </li>
                  ))}
                </ul>
              </details>
            )}
            <CloudConsent
              documentsAllowed={cloudConsent.cloud_documents_allowed}
              commitsAllowed={cloudConsent.cloud_commits_allowed}
              onChange={(u) => setCloudConsent((prev) => ({ ...prev, ...u }))}
            />
          </fieldset>

          {/* Danger Zone: Delete Project */}
          <div className="pt-4 flex items-center justify-between border-t border-slate-100">
            <button
              type="button"
              onClick={() => { setError(null); setConfirmingDelete(true); }}
              className="text-xs text-rose-600 hover:text-rose-700 hover:bg-rose-50 px-3 py-1.5 rounded-xl border border-rose-200 transition-colors flex items-center space-x-1.5"
              title="Delete project workspace"
            >
              <Trash2 className="w-3.5 h-3.5" />
              <span>Delete Workspace</span>
            </button>

            <div className="flex items-center space-x-2">
              <button
                type="button"
                onClick={onClose}
                className="px-4 py-2 rounded-xl border border-slate-200 text-xs font-semibold text-slate-600 hover:bg-slate-50 transition-colors"
              >
                Close
              </button>
              <button
                type="submit"
                disabled={isSaving || !name.trim()}
                className="px-5 py-2 rounded-xl bg-purple-600 hover:bg-purple-700 text-white text-xs font-semibold shadow-purple-sm transition-all flex items-center space-x-1.5 disabled:opacity-50"
              >
                {isSaving ? (
                  <>
                    <Loader2 className="w-3.5 h-3.5 animate-spin" />
                    <span>Saving...</span>
                  </>
                ) : (
                  <>
                    <Check className="w-3.5 h-3.5" />
                    <span>Save Changes</span>
                  </>
                )}
              </button>
            </div>
          </div>
        </form>
      </div>

      {confirmingDelete && (
        <div
          className="fixed inset-0 z-[60] bg-slate-900/50 flex items-center justify-center p-4"
          onClick={closeDeleteDialog}
          onKeyDown={(e) => { if (e.key === 'Escape') closeDeleteDialog(); }}
        >
          <div
            role="alertdialog"
            aria-modal="true"
            aria-labelledby="delete-project-title"
            aria-describedby="delete-project-desc"
            className="w-full max-w-md bg-white rounded-2xl shadow-2xl border border-rose-200 overflow-hidden"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="px-5 py-4 border-b border-rose-100 bg-rose-50 flex items-start gap-2.5">
              <AlertCircle className="w-5 h-5 text-rose-600 shrink-0 mt-0.5" />
              <div>
                <h3 id="delete-project-title" className="text-sm font-semibold text-rose-900">Delete {project.name}?</h3>
                <p className="text-xs text-rose-800">This cannot be undone.</p>
              </div>
            </div>
            <form
              className="p-5 space-y-3 text-xs text-slate-700"
              onSubmit={(e) => { e.preventDefault(); handleDelete(); }}
            >
              <div id="delete-project-desc" className="space-y-1.5">
                <p>This permanently deletes the <span className="font-semibold">{project.name}</span> workspace, including:</p>
                <ul className="list-disc pl-5 space-y-0.5 text-slate-600">
                  <li>{project.tasks_count != null ? `${project.tasks_count} task${project.tasks_count === 1 ? '' : 's'}` : 'All tasks'} on its board</li>
                  <li>Uploaded documents, requirements and backlog proposals</li>
                  <li>AI decisions, review history and the activity log</li>
                </ul>
                <p className="text-slate-500">Linked Git repositories, their commits and team members are kept.</p>
              </div>
              <label className="block space-y-1.5">
                <span>To confirm, type <code className="px-1.5 py-0.5 rounded bg-slate-100 border border-slate-200 font-mono text-slate-900 select-all">{confirmPhrase}</code> below:</span>
                <input
                  autoFocus
                  type="text"
                  value={confirmText}
                  onChange={(e) => setConfirmText(e.target.value)}
                  onPaste={(e) => e.preventDefault()}
                  autoComplete="off"
                  spellCheck={false}
                  disabled={isDeleting}
                  aria-label={`Type ${confirmPhrase} to confirm`}
                  className="w-full px-3 py-2 rounded-xl border border-slate-300 font-mono text-xs focus:outline-none focus:ring-2 focus:ring-rose-500/20 focus:border-rose-500"
                />
              </label>
              {error && (
                <p className="p-2 rounded-lg bg-rose-50 border border-rose-200 text-rose-700">{error}</p>
              )}
              <div className="flex justify-end gap-2 pt-1">
                <button
                  type="button"
                  onClick={closeDeleteDialog}
                  disabled={isDeleting}
                  className="px-4 py-2 rounded-xl border border-slate-200 font-semibold text-slate-600 hover:bg-slate-50 disabled:opacity-50"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={!canDelete}
                  className="px-4 py-2 rounded-xl bg-rose-600 hover:bg-rose-700 text-white font-semibold flex items-center gap-1.5 disabled:opacity-40 disabled:cursor-not-allowed"
                >
                  {isDeleting ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Trash2 className="w-3.5 h-3.5" />}
                  {isDeleting ? 'Deleting…' : 'Delete this workspace'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
};
