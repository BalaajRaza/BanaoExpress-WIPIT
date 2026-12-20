import { Pop } from '../Common/Pop';
import React, { useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { Check, ChevronDown, GitBranch, KeyRound, Loader2, LogOut, Search, UserCog, X } from 'lucide-react';
import { GithubLookup, GitIdentityInfo, User, UserRole } from '../../types';
import { startGithub } from '../../services/githubAuth';
import { startSupabase } from '../../services/supabaseAuth';
import { api, ApiError } from '../../services/api';
import { commitTrackingReady, OPEN_GITHUB_SETUP } from '../../utils/commitTracking';

interface AccountMenuProps {
  user: User;
  onSignOut: () => void;
  onUserUpdated: (user: User) => void;
}

const ROLES: Array<{ id: UserRole; label: string }> = [
  { id: 'PM', label: 'Product / Project manager' },
  { id: 'FRONTEND', label: 'Frontend engineer' },
  { id: 'BACKEND', label: 'Backend engineer' },
  { id: 'FULLSTACK', label: 'Full-stack engineer' },
  { id: 'DEVOPS', label: 'DevOps / Infrastructure' },
  { id: 'QA', label: 'QA engineer' },
  { id: 'DESIGN', label: 'Product designer' },
];

export function initials(name?: string | null): string {
  const parts = (name || '').trim().split(/\s+/).filter(Boolean);
  if (parts.length === 0) return '?';
  return (parts[0][0] + (parts.length > 1 ? parts[parts.length - 1][0] : '')).toUpperCase();
}

/** Avatar in the top bar with the signed-in user's account actions (profile, password, log out). */
export const AccountMenu: React.FC<AccountMenuProps> = ({ user, onSignOut, onUserUpdated }) => {
  const [open, setOpen] = useState(false);
  const [dialog, setDialog] = useState<null | 'profile' | 'password' | 'github'>(null);
  const ref = useRef<HTMLDivElement>(null);

  // Close on outside click or Escape.
  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => { if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false); };
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') setOpen(false); };
    document.addEventListener('mousedown', onDown);
    document.addEventListener('keydown', onKey);
    return () => { document.removeEventListener('mousedown', onDown); document.removeEventListener('keydown', onKey); };
  }, [open]);

  // The "Set up" button in the commit-tracking reminder opens the GitHub dialog from outside the header.
  useEffect(() => {
    const open = () => { setOpen(false); setDialog('github'); };
    window.addEventListener(OPEN_GITHUB_SETUP, open);
    return () => window.removeEventListener(OPEN_GITHUB_SETUP, open);
  }, []);
  const trackingReady = commitTrackingReady(user);

  const roleLabel = ROLES.find((r) => r.id === user.role)?.label || user.role;
  const openDialog = (d: 'profile' | 'password' | 'github') => { setOpen(false); setDialog(d); };

  return (
    <div ref={ref} className="relative pl-2 border-l border-slate-200">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label={`Account menu for ${user.name}`}
        className="flex items-center gap-1.5 p-0.5 pr-1.5 rounded-full hover:bg-slate-100 transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-purple-500/40"
      >
        <span className="relative w-8 h-8 rounded-full bg-purple-600 text-white font-semibold text-xs flex items-center justify-center shadow-xs">
          {initials(user.name)}
          {!trackingReady && (
            <span className="absolute -top-0.5 -right-0.5 w-2.5 h-2.5 rounded-full bg-amber-400 ring-2 ring-white"
              title="Connect GitHub so your commits count" />
          )}
        </span>
        <ChevronDown className={`w-3.5 h-3.5 text-slate-400 transition-transform ${open ? 'rotate-180' : ''}`} />
      </button>

      <Pop open={open} role="menu" className="absolute right-0 top-full mt-2 w-64 glass rounded-xl shadow-pop border border-white/60 z-50 overflow-hidden">
          <div className="p-3.5 flex items-center gap-3 border-b border-slate-100 bg-slate-50/60">
            <span className="w-10 h-10 shrink-0 rounded-full bg-purple-600 text-white font-semibold text-sm flex items-center justify-center">
              {initials(user.name)}
            </span>
            <div className="min-w-0">
              <div className="text-sm font-semibold text-slate-900 truncate">{user.name}</div>
              <div className="text-[11px] text-slate-500 truncate">{user.email}</div>
              <div className="text-[11px] text-slate-400 truncate">
                {roleLabel}{user.company_name ? ` · ${user.company_name}` : ''}
              </div>
            </div>
          </div>
          <div className="py-1 text-xs">
            <MenuItem icon={UserCog} label="Edit profile" onClick={() => openDialog('profile')} />
            <MenuItem icon={GitBranch} label={user.github_login ? `GitHub: @${user.github_login}` : 'Connect GitHub'}
              hint={trackingReady ? undefined : 'Recommended'} onClick={() => openDialog('github')} />
            <MenuItem icon={KeyRound} label="Change password" onClick={() => openDialog('password')} />
          </div>
          <div className="py-1 border-t border-slate-100 text-xs">
            <MenuItem icon={LogOut} label="Log out" danger onClick={() => { setOpen(false); onSignOut(); }} />
          </div>
        </Pop>

      {dialog === 'profile' && (
        <ProfileDialog user={user} onClose={() => setDialog(null)} onSaved={onUserUpdated} onSessionEnded={onSignOut} />
      )}
      {dialog === 'github' && (
        <GithubDialog user={user} onClose={() => setDialog(null)} onUserUpdated={onUserUpdated} onSessionEnded={onSignOut} />
      )}
      {dialog === 'password' && (
        <PasswordDialog onClose={() => setDialog(null)} onSessionEnded={onSignOut} />
      )}
    </div>
  );
};

const MenuItem: React.FC<{ icon: React.ElementType; label: string; onClick: () => void; danger?: boolean; hint?: string }> = ({
  icon: Icon, label, onClick, danger, hint,
}) => (
  <button
    type="button"
    role="menuitem"
    onClick={onClick}
    className={`w-full flex items-center gap-2.5 px-3.5 py-2 text-left font-medium transition-colors ${
      danger ? 'text-rose-600 hover:bg-rose-50' : 'text-slate-700 hover:bg-slate-50'
    }`}
  >
    <Icon className="w-3.5 h-3.5" />
    <span className="flex-1">{label}</span>
    {hint && <span className="px-1.5 py-0.5 rounded-md bg-amber-50 text-amber-700 text-[10px] font-semibold">{hint}</span>}
  </button>
);

const Dialog: React.FC<{ title: string; onClose: () => void; children: React.ReactNode }> = ({ title, onClose, children }) => {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose(); };
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, [onClose]);
  // Portalled to <body>: the glass top bar uses backdrop-filter, which makes it the containing block for any
  // position:fixed child, so a dialog rendered inside it was pinned to the 56px bar instead of the viewport.
  return createPortal(
    <div className="fixed inset-0 z-[60] bg-slate-900/40 flex items-center justify-center p-4" onMouseDown={onClose}>
      <div
        role="dialog"
        aria-modal="true"
        aria-label={title}
        className="w-full max-w-md max-h-[calc(100vh-2rem)] overflow-y-auto bg-white rounded-2xl shadow-2xl border border-slate-200"
        onMouseDown={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between px-5 py-3.5 border-b border-slate-100">
          <h2 className="text-sm font-semibold text-slate-900">{title}</h2>
          <button type="button" onClick={onClose} aria-label="Close" className="p-1.5 rounded-lg text-slate-400 hover:text-slate-600 hover:bg-slate-100">
            <X className="w-4 h-4" />
          </button>
        </div>
        {children}
      </div>
    </div>,
    document.body,
  );
};

const inputCls = 'w-full px-3 py-2 rounded-xl border border-slate-200 text-xs text-slate-800 focus:outline-none focus:ring-2 focus:ring-purple-500/20 focus:border-purple-500';

function errorText(err: unknown, fallback: string): string {
  return err instanceof Error && err.message ? err.message : fallback;
}

const ProfileDialog: React.FC<{
  user: User; onClose: () => void; onSaved: (u: User) => void; onSessionEnded: () => void;
}> = ({ user, onClose, onSaved, onSessionEnded }) => {
  const [name, setName] = useState(user.name || '');
  const [company, setCompany] = useState(user.company_name || '');
  const [role, setRole] = useState<UserRole>(user.role);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const changed = name.trim() !== (user.name || '') || company.trim() !== (user.company_name || '') || role !== user.role;

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!name.trim()) { setError('Name cannot be empty.'); return; }
    setSaving(true);
    setError(null);
    try {
      const updated = await api.updateMe({ name: name.trim(), company_name: company.trim(), role });
      onSaved(updated);
      onClose();
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) { onSessionEnded(); return; }
      setError(errorText(err, 'Could not save your profile.'));
    } finally {
      setSaving(false);
    }
  };

  return (
    <Dialog title="Edit profile" onClose={onClose}>
      <form onSubmit={save} className="p-5 space-y-3.5 text-xs">
        <div className="flex items-center gap-3">
          <span className="w-12 h-12 rounded-full bg-purple-600 text-white font-semibold text-base flex items-center justify-center">
            {initials(name || user.name)}
          </span>
          <div className="text-slate-500">
            <div className="font-semibold text-slate-800">{user.email}</div>
            <div>Your email is your sign-in and can't be changed here.</div>
          </div>
        </div>
        <label className="block space-y-1">
          <span className="font-semibold text-slate-700">Display name</span>
          <input autoFocus className={inputCls} value={name} onChange={(e) => setName(e.target.value)} maxLength={255} required />
        </label>
        <label className="block space-y-1">
          <span className="font-semibold text-slate-700">Company <span className="font-normal text-slate-400">(optional)</span></span>
          <input className={inputCls} value={company} onChange={(e) => setCompany(e.target.value)} maxLength={255} />
        </label>
        <label className="block space-y-1">
          <span className="font-semibold text-slate-700">Role</span>
          <select className={`${inputCls} bg-white`} value={role} onChange={(e) => setRole(e.target.value as UserRole)}>
            {ROLES.map((r) => <option key={r.id} value={r.id}>{r.label}</option>)}
          </select>
        </label>
        {error && <p role="alert" className="p-2 rounded-lg bg-rose-50 border border-rose-200 text-rose-700">{error}</p>}
        <div className="flex justify-end gap-2 pt-1">
          <button type="button" onClick={onClose} className="px-4 py-2 rounded-xl border border-slate-200 font-semibold text-slate-600 hover:bg-slate-50">Cancel</button>
          <button type="submit" disabled={saving || !changed} className="px-4 py-2 rounded-xl bg-purple-600 hover:bg-purple-700 text-white font-semibold flex items-center gap-1.5 disabled:opacity-50">
            {saving ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Check className="w-3.5 h-3.5" />}
            Save changes
          </button>
        </div>
      </form>
    </Dialog>
  );
};

const PasswordDialog: React.FC<{ onClose: () => void; onSessionEnded: () => void }> = ({ onClose, onSessionEnded }) => {
  const [current, setCurrent] = useState('');
  const [next, setNext] = useState('');
  const [confirm, setConfirm] = useState('');
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState(false);

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    if (next.trim().length < 4) { setError('New password must be at least 4 characters.'); return; }
    if (next !== confirm) { setError("The new passwords don't match."); return; }
    setSaving(true);
    setError(null);
    try {
      await api.changePassword({ current_password: current || undefined, new_password: next });
      setDone(true);
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) { onSessionEnded(); return; }
      setError(errorText(err, 'Could not change your password.'));
    } finally {
      setSaving(false);
    }
  };

  return (
    <Dialog title="Change password" onClose={onClose}>
      {done ? (
        <div className="p-5 space-y-4 text-xs">
          <p className="p-3 rounded-xl bg-emerald-50 border border-emerald-200 text-emerald-800 flex items-center gap-2">
            <Check className="w-4 h-4" /> Password changed. Use it the next time you sign in.
          </p>
          <div className="flex justify-end">
            <button type="button" onClick={onClose} className="px-4 py-2 rounded-xl bg-purple-600 text-white font-semibold">Done</button>
          </div>
        </div>
      ) : (
        <form onSubmit={save} className="p-5 space-y-3.5 text-xs">
          <label className="block space-y-1">
            <span className="font-semibold text-slate-700">Current password</span>
            <input autoFocus type="password" autoComplete="current-password" className={inputCls} value={current} onChange={(e) => setCurrent(e.target.value)} />
            <span className="block text-[11px] text-slate-400">Leave empty if you signed up with Google, GitHub or Apple and never set one.</span>
          </label>
          <label className="block space-y-1">
            <span className="font-semibold text-slate-700">New password</span>
            <input type="password" autoComplete="new-password" className={inputCls} value={next} onChange={(e) => setNext(e.target.value)} required />
          </label>
          <label className="block space-y-1">
            <span className="font-semibold text-slate-700">Confirm new password</span>
            <input type="password" autoComplete="new-password" className={inputCls} value={confirm} onChange={(e) => setConfirm(e.target.value)} required />
          </label>
          {error && <p role="alert" className="p-2 rounded-lg bg-rose-50 border border-rose-200 text-rose-700">{error}</p>}
          <div className="flex justify-end gap-2 pt-1">
            <button type="button" onClick={onClose} className="px-4 py-2 rounded-xl border border-slate-200 font-semibold text-slate-600 hover:bg-slate-50">Cancel</button>
            <button type="submit" disabled={saving || !next || !confirm} className="px-4 py-2 rounded-xl bg-purple-600 hover:bg-purple-700 text-white font-semibold flex items-center gap-1.5 disabled:opacity-50">
              {saving ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <KeyRound className="w-3.5 h-3.5" />}
              Change password
            </button>
          </div>
        </form>
      )}
    </Dialog>
  );
};

const SOURCE_LABEL: Record<string, string> = {
  GITHUB_VERIFIED: 'Confirmed by GitHub', USER_CLAIMED: 'Added by you', PM_MAPPED: 'Matched by a project manager', AUTO: 'From your profile',
};

/** Connect GitHub (so commits are credited to you whatever name you commit under) and manage your commit emails. */
const GithubDialog: React.FC<{
  user: User; onClose: () => void; onUserUpdated: (u: User) => void; onSessionEnded: () => void;
}> = ({ user, onClose, onUserUpdated, onSessionEnded }) => {
  const [identities, setIdentities] = useState<GitIdentityInfo[] | null>(null);
  const [lookup, setLookup] = useState<GithubLookup | null>(null);
  const [notMe, setNotMe] = useState(false);
  const [email, setEmail] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const emailInput = useRef<HTMLInputElement>(null);

  const load = async () => {
    try {
      setIdentities((await api.getMyIdentities(user.id)).filter((i) => i.identity_type === 'EMAIL'));
      // Keep the signed-in user (and so the reminder and the menu dot) in step with what was just saved.
      onUserUpdated(await api.getMe());
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) { onSessionEnded(); return; }
      setError(errorText(err, 'Could not load your commit emails.'));
    }
  };
  useEffect(() => { load(); }, []); // eslint-disable-line react-hooks/exhaustive-deps

  // Not connected yet: look for a GitHub account that uses the email this person signed in with.
  useEffect(() => {
    if (user.github_login) return;
    let live = true;
    api.githubLookup()
      .then((r) => { if (live) setLookup(r); })
      .catch(() => { if (live) setLookup({ status: 'unavailable', email: user.email, account: null }); });
    return () => { live = false; };
  }, [user.github_login, user.email]);

  const showManual = lookup?.status === 'not_found' || notMe;
  useEffect(() => { if (showManual) emailInput.current?.focus(); }, [showManual]);

  const connect = async () => {
    setBusy(true);
    setError(null);
    try {
      // Through Supabase when the project has GitHub on, else WIPit's own GitHub app. Both leave the page.
      const providers = await api.getAuthProviders().catch(() => null);
      if (providers?.supabase?.github) await startSupabase('github', true);
      else await startGithub(true);
    } catch (err) {
      setError(errorText(err, 'Could not start GitHub sign-in.'));
      setBusy(false);
    }
  };
  const disconnect = async () => {
    setBusy(true);
    try {
      await api.githubDisconnect();
      onUserUpdated({ ...user, github_login: null, github_avatar: null });
      await load();
    } catch (err) {
      setError(errorText(err, 'Could not disconnect.'));
    } finally {
      setBusy(false);
    }
  };
  const addEmail = async (value: string) => {
    if (!value.includes('@')) { setError('Enter a full email address.'); return; }
    setBusy(true);
    setError(null);
    try {
      await api.claimEmail(user.id, value.trim());
      setEmail('');
      await load();
    } catch (err) {
      setError(errorText(err, 'Could not add that email.'));
    } finally {
      setBusy(false);
    }
  };
  const remove = async (id: string) => {
    try { await api.removeIdentity(user.id, id); await load(); } catch (err) { setError(errorText(err, 'Could not remove it.')); }
  };

  const confirmed = (identities || []).filter((i) => i.source === 'USER_CLAIMED' || i.source === 'GITHUB_VERIFIED');
  const signInConfirmed = confirmed.some((i) => i.identity_value.toLowerCase() === user.email.toLowerCase());
  const account = lookup?.status === 'found' && !notMe ? lookup.account : null;

  return (
    <Dialog title="GitHub and commit emails" onClose={onClose}>
      <div className="p-5 space-y-4 text-xs">
        <p className="text-slate-600 leading-relaxed">
          WIPit credits a commit to you by the email it was made with, not by name. Connecting GitHub tells WIPit
          every email on your GitHub account, so your work is found even if you commit under a different name.
        </p>

        {user.github_login ? (
          <div className="p-3 rounded-xl border border-slate-200 flex items-center justify-between gap-3">
            <span className="flex items-center gap-2.5 min-w-0">
              {user.github_avatar && <img src={user.github_avatar} alt="" className="w-8 h-8 rounded-full" />}
              <span className="min-w-0">
                <span className="block font-semibold text-slate-900 truncate">@{user.github_login}</span>
                <span className="block text-slate-500">Connected</span>
              </span>
            </span>
            <button type="button" onClick={disconnect} disabled={busy}
              className="px-3 py-1.5 rounded-lg border border-slate-300 text-slate-700 hover:bg-slate-50 disabled:opacity-50">Disconnect</button>
          </div>
        ) : lookup === null ? (
          <p className="p-3 rounded-xl border border-slate-200 text-slate-500 flex items-center gap-2" aria-live="polite">
            <Loader2 className="w-3.5 h-3.5 animate-spin" /> Looking for a GitHub account that uses {user.email}…
          </p>
        ) : account ? (
          <div className="p-3 rounded-xl border border-purple-200 bg-purple-50/50 space-y-3" aria-live="polite">
            <div className="flex items-center gap-2.5">
              {account.avatar_url && <img src={account.avatar_url} alt="" className="w-9 h-9 rounded-full" />}
              <div className="min-w-0">
                <div className="font-semibold text-slate-900 truncate">
                  @{account.login}{account.name ? <span className="font-normal text-slate-500"> · {account.name}</span> : null}
                </div>
                <div className="text-slate-600">This GitHub account uses {lookup!.email}. Is it yours?</div>
              </div>
            </div>
            <div className="flex gap-2">
              <button type="button" onClick={connect} disabled={busy}
                className="flex-1 px-3 py-2 rounded-lg bg-slate-900 hover:bg-slate-800 text-white font-semibold flex items-center justify-center gap-1.5 disabled:opacity-50">
                {busy ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <GitBranch className="w-3.5 h-3.5" />} Yes, connect @{account.login}
              </button>
              <button type="button" onClick={() => setNotMe(true)} disabled={busy}
                className="px-3 py-2 rounded-lg border border-slate-300 text-slate-700 hover:bg-white disabled:opacity-50">Not me</button>
            </div>
            <p className="text-[11px] text-slate-500">GitHub will ask you to sign in and approve. WIPit only reads your profile and emails.</p>
          </div>
        ) : (
          <div className="space-y-2" aria-live="polite">
            {lookup.status === 'not_found' && (
              <p className="p-3 rounded-xl border border-amber-200 bg-amber-50 text-amber-900 flex gap-2">
                <Search className="w-3.5 h-3.5 mt-0.5 shrink-0" />
                <span>No GitHub account associated with {lookup.email} found. You can manually enter email accounts you want to track below.</span>
              </p>
            )}
            {lookup.status === 'unavailable' && (
              <p className="p-3 rounded-xl border border-slate-200 bg-slate-50 text-slate-600">
                Couldn't check GitHub right now{lookup.detail ? ` (${lookup.detail})` : ''}. You can still connect your account.
              </p>
            )}
            <button type="button" onClick={connect} disabled={busy}
              className="w-full px-4 py-2.5 rounded-xl bg-slate-900 hover:bg-slate-800 text-white font-semibold flex items-center justify-center gap-2 disabled:opacity-50">
              {busy ? <Loader2 className="w-4 h-4 animate-spin" /> : <GitBranch className="w-4 h-4" />}
              {notMe ? 'Connect a different GitHub account' : 'Connect GitHub anyway'}
            </button>
          </div>
        )}

        <div>
          <h3 className="font-semibold text-slate-800 mb-1.5">Emails your commits use</h3>
          {identities === null ? <p className="text-slate-500">Loading…</p> : (
            <ul className="rounded-xl border border-slate-200 divide-y divide-slate-100">
              {identities.length === 0 && <li className="px-3 py-2 text-slate-500">None yet.</li>}
              {identities.map((i) => (
                <li key={i.id} className="px-3 py-2 flex items-center justify-between gap-2">
                  <span className="min-w-0">
                    <span className="block text-slate-800 truncate">{i.identity_value}</span>
                    <span className="block text-[11px] text-slate-500">{SOURCE_LABEL[i.source || 'AUTO'] || i.source}</span>
                  </span>
                  {i.source !== 'GITHUB_VERIFIED' && (
                    <button type="button" onClick={() => remove(i.id)} className="text-slate-400 hover:text-rose-600"
                      aria-label={`Remove ${i.identity_value}`}><X className="w-3.5 h-3.5" /></button>
                  )}
                </li>
              ))}
            </ul>
          )}
          {identities !== null && !user.github_login && !signInConfirmed && (
            <button type="button" onClick={() => addEmail(user.email)} disabled={busy}
              className="mt-2 w-full px-3 py-2 rounded-xl border border-dashed border-purple-300 text-purple-700 hover:bg-purple-50 font-medium text-left disabled:opacity-50">
              <Check className="w-3.5 h-3.5 inline mr-1.5 -mt-0.5" />I commit with {user.email}
            </button>
          )}
          <form onSubmit={(e) => { e.preventDefault(); addEmail(email); }} className="mt-2 flex gap-2">
            <input ref={emailInput} value={email} onChange={(e) => setEmail(e.target.value)} placeholder="Add another email you commit with"
              aria-label="Another commit email" className={inputCls} />
            <button type="submit" disabled={busy || !email} className="px-3 py-2 rounded-xl bg-purple-600 text-white font-semibold disabled:opacity-50 shrink-0">Add</button>
          </form>
          <p className="mt-1 text-[11px] text-slate-400">
            Tip: run <code className="px-1 rounded bg-slate-100 text-slate-600">git config user.email</code> to see the email your commits use.
            Emails you add yourself count only inside projects you are on. GitHub-confirmed ones count everywhere.
          </p>
        </div>
        {error && <p role="alert" className="p-2 rounded-lg bg-rose-50 border border-rose-200 text-rose-700">{error}</p>}
      </div>
    </Dialog>
  );
};
