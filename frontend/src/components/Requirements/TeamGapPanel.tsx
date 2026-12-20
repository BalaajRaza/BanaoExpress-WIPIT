import React, { useEffect, useState } from 'react';
import { Loader2, UserPlus, Users } from 'lucide-react';
import { api } from '../../services/api';
import { User, WorkScope } from '../../types';

const ROLES = ['BACKEND', 'FRONTEND', 'FULLSTACK', 'DEVOPS', 'QA', 'DESIGN', 'PM'] as const;

interface TeamGapPanelProps {
  scope: WorkScope;
  /** Members owners are suggested from (already loaded by the Backlog). */
  memberRefs: string[];
  /** Called after people were added; the Backlog then suggests owners. */
  onTeamChanged: () => void;
  /** Onboarding only: jump back to the Team step (the plan is kept on the server). */
  onEditTeam?: () => void;
}

/**
 * Shown on the Backlog when nobody is on the team yet. Tasks are planned without owners; adding people here
 * only fills in owners, it never re-plans the tasks.
 */
export const TeamGapPanel: React.FC<TeamGapPanelProps> = ({ scope, memberRefs, onTeamChanged, onEditTeam }) => {
  const [workspace, setWorkspace] = useState<User[]>([]);
  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [role, setRole] = useState<(typeof ROLES)[number]>('BACKEND');
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const projectId = scope.project_id;

  useEffect(() => {
    if (!projectId) return;
    api.getUsers().then(setWorkspace).catch(() => setWorkspace([]));
  }, [projectId]);

  const available = workspace.filter((u) => u.is_active !== false && !memberRefs.includes(u.id));

  const addExisting = async (u: User) => {
    if (!projectId) return;
    setBusy(u.id);
    setError(null);
    try {
      await api.addProjectMember(projectId, { user_id: u.id, project_role: u.role || 'FULLSTACK' });
      onTeamChanged();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not add this person.');
    } finally {
      setBusy(null);
    }
  };

  const addNew = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!projectId) return;
    const cleanEmail = email.trim().toLowerCase();
    if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(cleanEmail)) { setError('Enter a valid email address.'); return; }
    setBusy('new');
    setError(null);
    try {
      await api.addProjectMember(projectId, { email: cleanEmail, name: name.trim() || undefined, project_role: role });
      setName('');
      setEmail('');
      onTeamChanged();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not add this person.');
    } finally {
      setBusy(null);
    }
  };

  return (
    <div className="p-4 rounded-2xl border border-sky-200 bg-sky-50/60 text-xs text-slate-700 space-y-3">
      <div className="flex items-start gap-2">
        <Users className="w-4 h-4 text-sky-700 shrink-0 mt-0.5" />
        <div className="space-y-0.5">
          <p className="font-semibold text-slate-900">No one is on this team yet, so these tasks have no suggested owners.</p>
          <p className="text-slate-600">
            Your plan is saved. Adding people only fills in owners: the tasks, criteria and requirement links stay as they are.
            You can also add the tasks to the board unassigned and assign them later.
          </p>
        </div>
      </div>

      {!projectId ? (
        onEditTeam && (
          <button type="button" onClick={onEditTeam}
            className="ml-6 px-3 py-1.5 rounded-lg bg-sky-700 hover:bg-sky-800 text-white font-semibold flex items-center gap-1.5">
            <UserPlus className="w-3.5 h-3.5" /> Add people in the Team step
          </button>
        )
      ) : (
        <div className="ml-6 space-y-2.5">
          {available.length > 0 && (
            <div className="space-y-1">
              <p className="text-[11px] font-semibold text-slate-600">Already in your workspace</p>
              <div className="flex flex-wrap gap-1.5">
                {available.slice(0, 12).map((u) => (
                  <button key={u.id} type="button" onClick={() => addExisting(u)} disabled={!!busy}
                    className="px-2 py-1 rounded-full border border-slate-200 bg-white hover:border-sky-400 hover:bg-sky-50 flex items-center gap-1 disabled:opacity-50">
                    {busy === u.id ? <Loader2 className="w-3 h-3 animate-spin" /> : <UserPlus className="w-3 h-3 text-sky-700" />}
                    {u.name} <span className="text-slate-400">({(u.role || 'fullstack').toLowerCase()})</span>
                  </button>
                ))}
              </div>
            </div>
          )}
          <form onSubmit={addNew} className="flex flex-wrap items-end gap-1.5">
            <label className="flex-1 min-w-[120px]">
              <span className="block text-[11px] font-semibold text-slate-600 mb-0.5">Name</span>
              <input value={name} onChange={(e) => setName(e.target.value)} placeholder="Sara Khan"
                className="w-full px-2.5 py-1.5 rounded-lg border border-slate-200 bg-white" />
            </label>
            <label className="flex-1 min-w-[160px]">
              <span className="block text-[11px] font-semibold text-slate-600 mb-0.5">Email (as used in Git)</span>
              <input value={email} onChange={(e) => setEmail(e.target.value)} placeholder="sara@company.com" type="email" required
                className="w-full px-2.5 py-1.5 rounded-lg border border-slate-200 bg-white" />
            </label>
            <label>
              <span className="block text-[11px] font-semibold text-slate-600 mb-0.5">Role</span>
              <select value={role} onChange={(e) => setRole(e.target.value as (typeof ROLES)[number])}
                className="px-2 py-1.5 rounded-lg border border-slate-200 bg-white">
                {ROLES.map((r) => <option key={r} value={r}>{r.toLowerCase()}</option>)}
              </select>
            </label>
            <button type="submit" disabled={!!busy || !email.trim()}
              className="px-3 py-1.5 rounded-lg bg-sky-700 hover:bg-sky-800 text-white font-semibold flex items-center gap-1 disabled:opacity-50">
              {busy === 'new' ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <UserPlus className="w-3.5 h-3.5" />} Add
            </button>
          </form>
        </div>
      )}
      {error && <p className="ml-6 text-red-700">{error}</p>}
    </div>
  );
};
