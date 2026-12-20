import React, { useEffect, useMemo, useRef, useState } from 'react';
import { Check, ChevronDown, Info, Mail, Search, Trash2, UserPlus, Users } from 'lucide-react';
import { api } from '../../services/api';
import { session } from '../../services/session';
import { KnownPerson, OnboardingRosterMember, PersonResult, RepoAuthor } from '../../types';
import { ContributorsPanel } from '../Team/ContributorsPanel';

interface Step3TeamRosterProps {
  roster: OnboardingRosterMember[];
  discoveredAuthors: RepoAuthor[];
  /** The repository folder, when one is linked: its commit history lists who could be invited. */
  repoPath?: string | null;
  onChange: (roster: OnboardingRosterMember[]) => void;
  error?: string | null;
}

const TEAMS: Array<{ id: string; label: string }> = [
  { id: 'BACKEND', label: 'Backend' },
  { id: 'FRONTEND', label: 'Frontend' },
  { id: 'FULLSTACK', label: 'Full-stack' },
  { id: 'DEVOPS', label: 'DevOps' },
  { id: 'QA', label: 'Testing' },
  { id: 'DESIGN', label: 'Design' },
  { id: 'PM', label: 'PM / PO' },
];

const EMAIL = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;

/**
 * Step 3: who to invite. People with a WIPit account get an invite in WIPit when the project launches; anyone
 * else is emailed and joins once they sign up with that address. The creator is in the PM/PO team automatically.
 */
export const Step3TeamRoster: React.FC<Step3TeamRosterProps> = ({ roster, discoveredAuthors: _discoveredAuthors, repoPath, onChange, error }) => {
  const me = session.user();
  const [q, setQ] = useState('');
  const [results, setResults] = useState<PersonResult[]>([]);
  const [team, setTeam] = useState('FULLSTACK');

  const taken = useMemo(() => new Set(roster.map((m) => m.email.toLowerCase())), [roster]);

  // People you already work with in other projects, to pick from without searching.
  const [known, setKnown] = useState<KnownPerson[] | null>(null);
  const [pickerOpen, setPickerOpen] = useState(false);
  const [pickerFilter, setPickerFilter] = useState('');
  const pickerRef = useRef<HTMLDivElement | null>(null);
  useEffect(() => { api.getKnownPeople().then(setKnown).catch(() => setKnown([])); }, []);
  useEffect(() => {
    if (!pickerOpen) return;
    const close = (e: MouseEvent) => { if (pickerRef.current && !pickerRef.current.contains(e.target as Node)) setPickerOpen(false); };
    const esc = (e: KeyboardEvent) => { if (e.key === 'Escape') setPickerOpen(false); };
    document.addEventListener('mousedown', close);
    document.addEventListener('keydown', esc);
    return () => { document.removeEventListener('mousedown', close); document.removeEventListener('keydown', esc); };
  }, [pickerOpen]);
  const teamLabel = (role: string) => TEAMS.find((t) => t.id === role)?.label || role;
  const shownKnown = useMemo(() => {
    const f = pickerFilter.trim().toLowerCase();
    return (known || []).filter((p) => !f || p.name.toLowerCase().includes(f) || p.email.toLowerCase().includes(f)
      || p.projects.some((r) => r.project_name.toLowerCase().includes(f)));
  }, [known, pickerFilter]);
  const addKnown = (p: KnownPerson) => {
    if (taken.has(p.email.toLowerCase()) || p.id === me?.id) return;
    const role = TEAMS.some((t) => t.id === p.usual_role) ? p.usual_role : team;
    onChange([...roster, { name: p.name, email: p.email, role, allocation_pct: 100, extra_emails: [] }]);
  };

  useEffect(() => {
    if (q.trim().length < 2) { setResults([]); return; }
    const t = setTimeout(() => { api.searchPeople(q.trim()).then(setResults).catch(() => setResults([])); }, 250);
    return () => clearTimeout(t);
  }, [q]);


  const add = (p: PersonResult, role = team) => {
    if (taken.has(p.email.toLowerCase()) || p.id === me?.id) return;
    onChange([...roster, { name: p.name, email: p.email, role, allocation_pct: 100, extra_emails: [] }]);
    setQ('');
    setResults([]);
  };
  const typedEmail = q.trim().toLowerCase();
  const canInviteByEmail = EMAIL.test(typedEmail) && !taken.has(typedEmail) && typedEmail !== me?.email?.toLowerCase()
    && !results.some((r) => r.email.toLowerCase() === typedEmail);
  const inviteByEmail = () => {
    const local = typedEmail.split('@')[0].replace(/[._-]+/g, ' ');
    const name = local.replace(/\b\w/g, (c) => c.toUpperCase());
    onChange([...roster, { name, email: typedEmail, role: team, allocation_pct: 100, extra_emails: [], by_email: true } as OnboardingRosterMember]);
    setQ('');
    setResults([]);
  };
  const setRole = (email: string, role: string) => onChange(roster.map((m) => (m.email === email ? { ...m, role } : m)));
  const remove = (email: string) => onChange(roster.filter((m) => m.email !== email));

  return (
    <div className="max-w-3xl mx-auto flex flex-col gap-5">
      <div>
        <h2 className="text-xl font-semibold text-slate-900 flex items-center gap-2">
          <Users className="w-5 h-5 text-purple-600" /> Who's on the team?
        </h2>
        <p className="text-sm text-slate-600 mt-1">
          Pick people and the team they'll join. They get an invite when you launch and join once they accept.
          Not on WIPit yet? Type their email and we'll send them an invitation. You're in the PM/PO team automatically.
        </p>
      </div>

      {error && <div role="alert" className="p-3 bg-rose-50 border border-rose-200 text-rose-800 text-sm rounded-lg">{error}</div>}

      {known && known.length > 0 && (
        <section ref={pickerRef} className="relative">
          <button type="button" onClick={() => setPickerOpen((v) => !v)} aria-expanded={pickerOpen} aria-haspopup="listbox"
            className="w-full px-4 py-3 rounded-xl border border-slate-200 bg-white hover:border-purple-300 flex items-center gap-3 text-left">
            <UserPlus className="w-5 h-5 text-purple-600 shrink-0" />
            <span className="flex-1 min-w-0">
              <span className="block text-sm font-semibold text-slate-900">Add people you already work with</span>
              <span className="block text-xs text-slate-500">
                {known.length} {known.length === 1 ? 'person' : 'people'} from your other projects, with their roles there
              </span>
            </span>
            <ChevronDown className={`w-4 h-4 text-slate-500 transition-transform ${pickerOpen ? 'rotate-180' : ''}`} />
          </button>
          {pickerOpen && (
            <div className="absolute z-20 mt-1.5 w-full rounded-xl border border-slate-200 bg-white shadow-lg">
              {known.length > 5 && (
                <div className="p-2 border-b border-slate-100">
                  <input autoFocus value={pickerFilter} onChange={(e) => setPickerFilter(e.target.value)}
                    placeholder="Filter by name, email or project" aria-label="Filter people you work with"
                    className="w-full px-3 py-1.5 rounded-lg border border-slate-300 text-sm" />
                </div>
              )}
              <ul role="listbox" aria-label="People you already work with" className="max-h-72 overflow-y-auto divide-y divide-slate-100">
                {shownKnown.length === 0 && <li className="px-4 py-3 text-xs text-slate-500">No one matches.</li>}
                {shownKnown.map((p) => {
                  const added = taken.has(p.email.toLowerCase());
                  return (
                    <li key={p.id} role="option" aria-selected={added}>
                      <button type="button" onClick={() => addKnown(p)} disabled={added}
                        className="w-full px-4 py-2.5 flex items-start gap-3 text-left hover:bg-purple-50/60 disabled:hover:bg-transparent disabled:opacity-60">
                        <span className="size-8 rounded-full bg-purple-600 text-white text-xs font-semibold flex items-center justify-center shrink-0 mt-0.5" aria-hidden="true">
                          {p.name.slice(0, 1).toUpperCase()}
                        </span>
                        <span className="flex-1 min-w-0">
                          <span className="flex items-center gap-2">
                            <span className="text-sm font-medium text-slate-900 truncate">{p.name}</span>
                            <span className="text-[11px] px-1.5 py-0.5 rounded bg-purple-100 text-purple-800 font-medium shrink-0">{teamLabel(p.usual_role)}</span>
                          </span>
                          <span className="block text-xs text-slate-500 truncate">{p.email}</span>
                          <span className="block text-[11px] text-slate-500 mt-0.5">
                            {p.projects.map((r, i) => (
                              <span key={r.project_id}>
                                {i > 0 && ' · '}
                                <span className="text-slate-700">{r.project_name}</span> ({r.roles.map(teamLabel).join(', ')})
                              </span>
                            ))}
                          </span>
                        </span>
                        <span className="shrink-0 text-xs font-medium mt-1">
                          {added ? <span className="flex items-center gap-1 text-emerald-700"><Check className="w-3.5 h-3.5" />Added</span>
                            : <span className="text-purple-700">Add</span>}
                        </span>
                      </button>
                    </li>
                  );
                })}
              </ul>
            </div>
          )}
        </section>
      )}

      <section className="p-4 rounded-xl border border-slate-200 bg-white flex flex-col gap-3">
        <div className="flex flex-col sm:flex-row gap-2">
          <div className="relative flex-1">
            <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
            <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search by name, or type an email to invite"
              onKeyDown={(e) => { if (e.key === 'Enter' && canInviteByEmail) { e.preventDefault(); inviteByEmail(); } }}
              aria-label="Search people, or type an email address to invite"
              className="w-full pl-9 pr-3 py-2 rounded-lg border border-slate-300 text-sm" />
          </div>
          <select value={team} onChange={(e) => setTeam(e.target.value)} aria-label="Team for the next person you add"
            className="px-3 py-2 rounded-lg border border-slate-300 text-sm">
            {TEAMS.map((t) => <option key={t.id} value={t.id}>{t.label}</option>)}
          </select>
        </div>
        {q.trim().length >= 2 && (
          <ul className="rounded-lg border border-slate-200 divide-y divide-slate-100 max-h-56 overflow-y-auto">
            {canInviteByEmail && (
              <li className="px-3 py-2 flex items-center justify-between gap-2 bg-purple-50/50">
                <span className="min-w-0 flex items-center gap-2 text-sm text-slate-800">
                  <Mail className="w-4 h-4 text-purple-600 shrink-0" />
                  <span className="truncate">Invite <strong>{typedEmail}</strong> by email</span>
                </span>
                <button type="button" onClick={inviteByEmail}
                  className="px-2.5 py-1 rounded-md bg-purple-600 hover:bg-purple-700 text-white text-xs font-medium">
                  Add to {TEAMS.find((t) => t.id === team)?.label}
                </button>
              </li>
            )}
            {results.length === 0 && !canInviteByEmail && (
              <li className="px-3 py-2.5 text-xs text-slate-500">
                No one on WIPit matches. Type their full email address to send them an invitation.
              </li>
            )}
            {results.map((r) => {
              const added = taken.has(r.email.toLowerCase());
              return (
                <li key={r.id} className="px-3 py-2 flex items-center justify-between gap-2">
                  <span className="min-w-0">
                    <span className="block text-sm text-slate-900 truncate">{r.name}</span>
                    <span className="block text-xs text-slate-500 truncate">{r.email}</span>
                  </span>
                  <button type="button" onClick={() => add(r)} disabled={added}
                    className="px-2.5 py-1 rounded-md bg-purple-600 hover:bg-purple-700 text-white text-xs font-medium disabled:bg-slate-200 disabled:text-slate-500">
                    {added ? 'Added' : `Add to ${TEAMS.find((t) => t.id === team)?.label}`}
                  </button>
                </li>
              );
            })}
          </ul>
        )}
      </section>

      {repoPath && (
        <section className="p-4 rounded-xl border border-slate-200 bg-white flex flex-col gap-3">
          <div>
            <h3 className="text-sm font-semibold text-slate-900">People who already committed to this repository</h3>
            <p className="text-xs text-slate-500 mt-0.5">Matched to WIPit accounts by their commit emails, not by name.</p>
          </div>
          <ContributorsPanel
            load={() => api.getContributorsOfFolder(repoPath)}
            teams={TEAMS}
            submitLabel={(n) => (n ? `Add ${n} to the invite list` : 'Choose people to add')}
            onSubmit={async (picks) => {
              const have = new Set(roster.map((m) => m.email.toLowerCase()));
              const added = picks.filter((p) => !have.has(p.user.email.toLowerCase()) && p.user.id !== me?.id)
                .map((p) => ({ name: p.user.name, email: p.user.email, role: p.team, allocation_pct: 100, extra_emails: [] as string[] }));
              onChange([...roster, ...added]);
            }}
          />
        </section>
      )}

      <section>
        <h3 className="text-sm font-semibold text-slate-900 mb-2">To invite ({roster.length})</h3>
        {roster.length === 0 ? (
          <p className="p-4 rounded-xl border border-dashed border-slate-300 bg-white text-sm text-slate-600">
            No one yet. You can also invite people later from the project's Team page.
          </p>
        ) : (
          <ul className="rounded-xl border border-slate-200 bg-white divide-y divide-slate-100">
            {roster.map((m) => (
              <li key={m.email} className="px-4 py-2.5 flex items-center gap-3">
                <span className="size-8 rounded-full bg-purple-600 text-white text-xs font-semibold flex items-center justify-center shrink-0" aria-hidden="true">
                  {m.name.slice(0, 1).toUpperCase()}
                </span>
                <span className="flex-1 min-w-0">
                  <span className="block text-sm text-slate-900 truncate">{m.name}</span>
                  <span className="block text-xs text-slate-500 truncate">
                    {m.email}{(m as any).by_email && <span className="ml-1.5 text-purple-700">(invited by email)</span>}
                  </span>
                </span>
                <select value={m.role} onChange={(e) => setRole(m.email, e.target.value)} aria-label={`Team for ${m.name}`}
                  className="px-2 py-1 rounded-md border border-slate-300 text-xs">
                  {TEAMS.map((t) => <option key={t.id} value={t.id}>{t.label}</option>)}
                </select>
                <button type="button" onClick={() => remove(m.email)} aria-label={`Remove ${m.name}`}
                  className="p-1.5 rounded text-slate-400 hover:text-rose-600 hover:bg-rose-50">
                  <Trash2 className="w-4 h-4" />
                </button>
              </li>
            ))}
          </ul>
        )}
      </section>

      <p className="flex items-start gap-2 text-xs text-slate-500">
        <Info className="w-4 h-4 shrink-0 text-purple-600" />
        Tasks can be planned for people before they accept. If someone declines, their tasks go back to unassigned.
      </p>
    </div>
  );
};
