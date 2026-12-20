import React, { useCallback, useEffect, useState } from 'react';
import { GitBranch, Loader2, Plus, Search, Trash2, UserPlus, X } from 'lucide-react';
import { api } from '../../services/api';
import { InvitationInfo, PersonResult, ProjectTeams, TeamInfo, TeamRole, User } from '../../types';
import { MemberProfileDrawer } from '../Team/MemberProfileDrawer';
import { ContributorsPanel } from '../Team/ContributorsPanel';

interface Props {
  projectId: string;
  currentUserId?: string;
  /** People in the project, for opening a member's profile (skills, commit identities). */
  users?: User[];
  /** Called when membership changes, so assignee lists can refresh. */
  onChanged?: () => void;
}

export const TEAM_ROLE_LABEL: Record<TeamRole, string> = {
  PM: 'PM / PO', BACKEND: 'Backend', FRONTEND: 'Frontend', FULLSTACK: 'Full-stack', DEVOPS: 'DevOps', QA: 'Testing', DESIGN: 'Design',
};
const ALL_ROLES = Object.keys(TEAM_ROLE_LABEL) as TeamRole[];
const STATUS_LABEL: Record<string, string> = { PENDING: 'Waiting for an answer', ACCEPTED: 'Joined', REJECTED: 'Declined', CANCELLED: 'Withdrawn' };

/** Teams of a project. PM/PO can invite, remove people and manage teams; everyone else sees who's who. */
export const TeamsView: React.FC<Props> = ({ projectId, currentUserId, users = [], onChanged }) => {
  const [profile, setProfile] = useState<User | null>(null);
  const [data, setData] = useState<ProjectTeams | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [inviteTo, setInviteTo] = useState<{ teamId?: string; person?: PersonResult } | null>(null);
  const [adding, setAdding] = useState(false);
  const [importing, setImporting] = useState(false);

  const load = useCallback(async () => {
    try {
      setData(await api.getTeams(projectId));
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }, [projectId]);
  useEffect(() => { load(); }, [load]);
  useEffect(() => {
    if (!importing && !inviteTo) return;
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') { setImporting(false); setInviteTo(null); } };
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, [importing, inviteTo]);

  const act = async (fn: () => Promise<unknown>) => {
    setError(null);
    try {
      await fn();
      await load();
      onChanged?.();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };

  if (!data) {
    return <div className="p-8 text-sm text-slate-500 flex items-center gap-2"><Loader2 className="w-4 h-4 animate-spin" /> Loading…</div>;
  }
  const manager = data.access === 'OWNER' || data.access === 'MANAGER';
  const missingRoles = ALL_ROLES.filter((r) => !data.teams.some((t) => t.role === r));
  const pending = data.invitations.filter((i) => i.status === 'PENDING');
  const answered = data.invitations.filter((i) => i.status !== 'PENDING').slice(0, 10);

  return (
    <div className="flex-1 overflow-y-auto">
      <div className="w-full max-w-[1600px] mx-auto px-4 sm:px-7 pt-6 pb-12 flex flex-col gap-6">
        <header className="flex flex-wrap items-end justify-between gap-3">
          <div>
            <h1 className="text-[44px] sm:text-[64px] font-black tracking-[-0.035em] leading-[0.9] text-ink">Team</h1>
            <p className="text-[14px] leading-[1.45] text-slate-600 mt-3 max-w-[520px]">
              {manager
                ? 'People join a team when they accept your invite. Someone can be in more than one team. The PM/PO team runs the project.'
                : 'Who is working on this project, by team.'}
            </p>
          </div>
          {manager && (
            <div className="flex gap-2">
              {missingRoles.length > 0 && (adding ? (
                <select autoFocus aria-label="Team to add" defaultValue=""
                  onChange={(e) => { const r = e.target.value as TeamRole; setAdding(false); if (r) act(() => api.createTeam(projectId, r)); }}
                  onBlur={() => setAdding(false)}
                  className="px-2 py-2 rounded-lg border border-slate-300 text-sm">
                  <option value="" disabled>Choose a team…</option>
                  {missingRoles.map((r) => <option key={r} value={r}>{TEAM_ROLE_LABEL[r]}</option>)}
                </select>
              ) : (
                <button type="button" onClick={() => setAdding(true)}
                  className="px-3 py-2 rounded-lg border border-slate-300 bg-white text-sm text-slate-700 hover:bg-slate-50 flex items-center gap-1.5">
                  <Plus className="w-4 h-4" /> Add team
                </button>
              ))}
              <button type="button" onClick={() => setImporting(true)}
                className="px-3 py-2 rounded-lg border border-slate-300 bg-white text-sm text-slate-700 hover:bg-slate-50 flex items-center gap-1.5">
                <GitBranch className="w-4 h-4" /> Import contributors
              </button>
              <button type="button" onClick={() => setInviteTo({})}
                className="px-3 py-2 rounded-lg bg-purple-600 hover:bg-purple-700 text-white text-sm font-medium flex items-center gap-1.5">
                <UserPlus className="w-4 h-4" /> Invite someone
              </button>
            </div>
          )}
        </header>

        {error && (
          <div role="alert" className="p-3 rounded-lg border border-rose-200 bg-rose-50 text-sm text-rose-800 flex justify-between gap-2">
            <span>{error}</span><button type="button" onClick={() => setError(null)} aria-label="Dismiss"><X className="w-4 h-4" /></button>
          </div>
        )}

        <div className="grid md:grid-cols-2 gap-4">
          {data.teams.map((t) => (
            <TeamCard key={t.id} team={t} manager={manager} currentUserId={currentUserId}
              onOpenProfile={(uid) => setProfile(users.find((u) => u.id === uid) || null)}
              onInvite={() => setInviteTo({ teamId: t.id })}
              onRemove={(uid) => act(() => api.removeTeamMember(t.id, uid))}
              onDelete={() => act(() => api.deleteTeam(t.id))}
              onRename={(name) => act(() => api.renameTeam(t.id, name))} />
          ))}
        </div>

        {manager && (pending.length > 0 || answered.length > 0) && (
          <section>
            <h2 className="text-sm font-semibold text-slate-900 mb-2">Invitations</h2>
            <ul className="rounded-xl border border-slate-200 bg-white divide-y divide-slate-100">
              {[...pending, ...answered].map((inv) => (
                <InviteRow key={inv.id} inv={inv}
                  onCancel={() => act(() => api.cancelInvite(projectId, inv.id))}
                  onInvitePreferred={() => inv.preferred_team_id && act(() => api.invite(projectId, inv.invitee_id ? { user_id: inv.invitee_id, team_id: inv.preferred_team_id! } : { email: inv.invitee_email, team_id: inv.preferred_team_id! }))} />
              ))}
            </ul>
          </section>
        )}
      </div>

      {manager && profile && (
        <MemberProfileDrawer user={profile} onClose={() => setProfile(null)} onProfileUpdated={() => onChanged?.()} />
      )}

      {importing && (
        <div className="fixed inset-0 z-50 bg-slate-900/50 flex items-center justify-center p-4" onMouseDown={() => setImporting(false)}>
          <div role="dialog" aria-modal="true" aria-labelledby="import-title" onMouseDown={(e) => e.stopPropagation()}
            className="w-full max-w-2xl rounded-xl bg-white shadow-elevated p-5 flex flex-col gap-3">
            <div className="flex items-start justify-between">
              <div>
                <h2 id="import-title" className="font-display text-lg font-semibold text-slate-900">Import contributors</h2>
                <p className="text-xs text-slate-500 mt-0.5">
                  People who committed to this project's repository. Only people with a WIPit account can be invited, and
                  they join once they accept.
                </p>
              </div>
              <button type="button" onClick={() => setImporting(false)} aria-label="Close" className="p-1 text-slate-400 hover:text-slate-700"><X className="w-4 h-4" /></button>
            </div>
            <ContributorsPanel
              load={() => api.getContributors(projectId)}
              teams={data.teams.map((t) => ({ id: t.id, label: t.name }))}
              submitLabel={(n) => (n ? `Invite ${n} ${n === 1 ? 'person' : 'people'}` : 'Choose people to invite')}
              onSubmit={async (picks) => {
                const res = await api.inviteMany(projectId, picks.map((p) => ({ user_id: p.user.id, team_id: p.team })));
                const failed = res.results.filter((r) => !r.ok);
                await load();
                if (failed.length) throw new Error(failed.map((f) => f.error).join(' '));
              }}
            />
          </div>
        </div>
      )}

      {inviteTo && (
        <InviteDialog projectId={projectId} teams={data.teams} initialTeamId={inviteTo.teamId}
          onClose={() => setInviteTo(null)}
          onSent={async () => { setInviteTo(null); await load(); }} />
      )}
    </div>
  );
};

const TeamCard: React.FC<{
  team: TeamInfo; manager: boolean; currentUserId?: string;
  onInvite: () => void; onRemove: (userId: string) => void; onDelete: () => void; onRename: (name: string) => void;
  onOpenProfile: (userId: string) => void;
}> = ({ team, manager, currentUserId, onInvite, onRemove, onDelete, onRename, onOpenProfile }) => {
  const [editing, setEditing] = useState(false);
  const [name, setName] = useState(team.name);
  return (
    <section className={`rounded-xl border bg-white ${team.role === 'PM' ? 'border-purple-200' : 'border-slate-200'}`}>
      <header className="px-4 py-3 border-b border-slate-100 flex items-center justify-between gap-2">
        <div className="min-w-0">
          {editing ? (
            <input autoFocus value={name} onChange={(e) => setName(e.target.value)} aria-label="Team name"
              onBlur={() => { setEditing(false); if (name.trim() && name !== team.name) onRename(name.trim()); }}
              onKeyDown={(e) => { if (e.key === 'Enter') (e.target as HTMLInputElement).blur(); if (e.key === 'Escape') { setName(team.name); setEditing(false); } }}
              className="px-2 py-1 rounded-md border border-slate-300 text-sm" />
          ) : (
            <h3 className="text-sm font-semibold text-slate-900">
              {manager ? <button type="button" onClick={() => setEditing(true)} className="hover:underline" title="Rename">{team.name}</button> : team.name}
            </h3>
          )}
          <p className="text-[11px] text-slate-500">
            {team.role === 'PM' ? 'Runs the project: plans, reviews and edits' : `${TEAM_ROLE_LABEL[team.role]} work`} · {team.members.length} {team.members.length === 1 ? 'person' : 'people'}
          </p>
        </div>
        {manager && (
          <div className="flex items-center gap-1 shrink-0">
            <button type="button" onClick={onInvite} className="p-1.5 rounded-md text-slate-500 hover:text-purple-700 hover:bg-purple-50" aria-label={`Invite to ${team.name}`} title="Invite">
              <UserPlus className="w-4 h-4" />
            </button>
            {team.role !== 'PM' && (
              <button type="button" onClick={onDelete} className="p-1.5 rounded-md text-slate-400 hover:text-rose-600 hover:bg-rose-50" aria-label={`Delete ${team.name}`} title="Delete team">
                <Trash2 className="w-4 h-4" />
              </button>
            )}
          </div>
        )}
      </header>
      <ul className="divide-y divide-slate-100">
        {team.members.length === 0 && <li className="px-4 py-3 text-xs text-slate-500">No one yet.</li>}
        {team.members.map((m) => (
          <li key={m.user_id} className="px-4 py-2.5 flex items-center gap-3">
            <span className="size-8 rounded-full bg-purple-600 text-white text-xs font-semibold flex items-center justify-center shrink-0" aria-hidden="true">
              {m.name.slice(0, 1).toUpperCase()}
            </span>
            <span className="flex-1 min-w-0">
              <span className="block text-sm text-slate-900 truncate">
                {manager ? <button type="button" onClick={() => onOpenProfile(m.user_id)} className="hover:underline">{m.name}</button> : m.name}
                {m.user_id === currentUserId ? ' (you)' : ''}
                {m.is_owner && <span className="ml-2 text-[11px] font-medium text-purple-700">Creator</span>}
              </span>
              <span className="block text-xs text-slate-500 truncate">{m.email}</span>
            </span>
            {manager && !(team.role === 'PM' && m.is_owner) && (
              <button type="button" onClick={() => onRemove(m.user_id)} className="text-xs text-slate-500 hover:text-rose-600"
                aria-label={`Remove ${m.name} from ${team.name}`}>
                Remove
              </button>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
};

const InviteRow: React.FC<{ inv: InvitationInfo; onCancel: () => void; onInvitePreferred: () => void }> = ({ inv, onCancel, onInvitePreferred }) => (
  <li className="px-4 py-3 flex flex-wrap items-center gap-x-3 gap-y-1">
    <span className="flex-1 min-w-[12rem]">
      <span className="block text-sm text-slate-900">{inv.invitee_name} <span className="text-slate-500">to {inv.team_name}</span></span>
      <span className="block text-xs text-slate-500">
        {STATUS_LABEL[inv.status]}
        {inv.status === 'PENDING' && inv.awaiting_signup ? ". Invited by email, hasn't signed up yet" : ''}
        {inv.status === 'REJECTED' && inv.preferred_team_name ? `. Would rather join ${inv.preferred_team_name}.` : ''}
        {inv.response_note ? ` “${inv.response_note}”` : ''}
      </span>
    </span>
    {inv.status === 'PENDING' && (
      <button type="button" onClick={onCancel} className="text-xs text-slate-600 hover:text-rose-600">Withdraw</button>
    )}
    {inv.status === 'REJECTED' && inv.preferred_team_id && (
      <button type="button" onClick={onInvitePreferred} className="text-xs font-medium text-purple-700 hover:underline">
        Invite to {inv.preferred_team_name}
      </button>
    )}
  </li>
);

const InviteDialog: React.FC<{
  projectId: string; teams: TeamInfo[]; initialTeamId?: string; onClose: () => void; onSent: () => void;
}> = ({ projectId, teams, initialTeamId, onClose, onSent }) => {
  const [q, setQ] = useState('');
  const [results, setResults] = useState<PersonResult[]>([]);
  const [person, setPerson] = useState<PersonResult | null>(null);
  const [sentNote, setSentNote] = useState<string | null>(null);
  const [teamId, setTeamId] = useState(initialTeamId || teams.find((t) => t.role !== 'PM')?.id || teams[0]?.id || '');
  const [message, setMessage] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (q.trim().length < 2) { setResults([]); return; }
    const t = setTimeout(() => { api.searchPeople(q.trim()).then(setResults).catch(() => setResults([])); }, 250);
    return () => clearTimeout(t);
  }, [q]);

  const typedEmail = q.trim().toLowerCase();
  const isEmail = /^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(typedEmail);
  const send = async () => {
    if (!person || !teamId) return;
    setBusy(true);
    setError(null);
    try {
      const res = await api.invite(projectId, person.id
        ? { user_id: person.id, team_id: teamId, message: message.trim() || undefined }
        : { email: person.email, team_id: teamId, message: message.trim() || undefined });
      if (!person.id && res.email_error) {
        // Saved, but the email didn't go out: say so rather than pretend it was sent.
        setSentNote(`${person.email} is invited, but the email wasn't sent: ${res.email_error} They can sign up at ${window.location.origin} with that address to join.`);
        return;
      }
      onSent();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 bg-slate-900/50 flex items-center justify-center p-4" onMouseDown={onClose}>
      <div role="dialog" aria-modal="true" aria-labelledby="invite-title" onMouseDown={(e) => e.stopPropagation()}
        className="w-full max-w-md rounded-xl bg-white shadow-elevated p-5 flex flex-col gap-4">
        <div className="flex items-start justify-between">
          <div>
            <h2 id="invite-title" className="font-display text-lg font-semibold text-slate-900">Invite someone</h2>
            <p className="text-xs text-slate-500 mt-0.5">They join once they accept. Not on WIPit yet? Type their email to send an invitation.</p>
          </div>
          <button type="button" onClick={onClose} aria-label="Close" className="p-1 text-slate-400 hover:text-slate-700"><X className="w-4 h-4" /></button>
        </div>

        {person ? (
          <div className="p-3 rounded-lg border border-slate-200 flex items-center justify-between gap-2">
            <span><span className="block text-sm text-slate-900">{person.name}</span><span className="block text-xs text-slate-500">{person.email}</span></span>
            <button type="button" onClick={() => setPerson(null)} className="text-xs text-slate-600 hover:underline">Change</button>
          </div>
        ) : (
          <div>
            <label htmlFor="invite-search" className="text-sm font-medium text-slate-700">Person</label>
            <div className="relative mt-1.5">
              <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
              <input id="invite-search" autoFocus value={q} onChange={(e) => setQ(e.target.value)} placeholder="Name or email"
                className="w-full pl-9 pr-3 py-2 rounded-lg border border-slate-300 text-sm" />
            </div>
            {q.trim().length >= 2 && (
              <ul className="mt-1.5 rounded-lg border border-slate-200 divide-y divide-slate-100 max-h-48 overflow-y-auto">
                {isEmail && !results.some((r) => r.email.toLowerCase() === typedEmail) && (
                  <li>
                    <button type="button" onClick={() => setPerson({ id: '', name: typedEmail, email: typedEmail })}
                      className="w-full text-left px-3 py-2 hover:bg-purple-50 text-sm text-slate-800">
                      Invite <strong>{typedEmail}</strong> by email
                    </button>
                  </li>
                )}
                {results.length === 0 && !isEmail && <li className="px-3 py-2 text-xs text-slate-500">No one on WIPit matches. Type their full email address to invite them.</li>}
                {results.map((r) => (
                  <li key={r.id}>
                    <button type="button" onClick={() => setPerson(r)} className="w-full text-left px-3 py-2 hover:bg-slate-50">
                      <span className="block text-sm text-slate-900">{r.name}</span>
                      <span className="block text-xs text-slate-500">{r.email}</span>
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}

        <div>
          <label htmlFor="invite-team" className="text-sm font-medium text-slate-700">Team</label>
          <select id="invite-team" value={teamId} onChange={(e) => setTeamId(e.target.value)}
            className="mt-1.5 w-full px-3 py-2 rounded-lg border border-slate-300 text-sm">
            {teams.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
          </select>
        </div>
        <div>
          <label htmlFor="invite-message" className="text-sm font-medium text-slate-700">Message <span className="font-normal text-slate-500">(optional)</span></label>
          <input id="invite-message" value={message} onChange={(e) => setMessage(e.target.value)} maxLength={500}
            className="mt-1.5 w-full px-3 py-2 rounded-lg border border-slate-300 text-sm" />
        </div>
        {error && <p role="alert" className="text-sm text-rose-700">{error}</p>}
        {sentNote && <p role="status" className="text-sm text-amber-800 bg-amber-50 border border-amber-200 rounded-lg p-2.5">{sentNote}</p>}
        <div className="flex justify-end gap-2">
          {sentNote ? (
            <button type="button" onClick={onSent} className="px-4 py-2 rounded-lg bg-slate-900 text-white text-sm font-medium">Done</button>
          ) : (<>
          <button type="button" onClick={onClose} className="px-3 py-2 rounded-lg text-sm text-slate-700 hover:bg-slate-50">Cancel</button>
          <button type="button" onClick={send} disabled={!person || !teamId || busy}
            className="px-4 py-2 rounded-lg bg-purple-600 hover:bg-purple-700 text-white text-sm font-medium disabled:opacity-40">
            Send invite
          </button>
          </>)}
        </div>
      </div>
    </div>
  );
};
