import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { GitCommitHorizontal, Loader2, RefreshCw } from 'lucide-react';
import { ContributorRow, ContributorsResponse } from '../../types';

export interface TeamChoice { id: string; label: string }
export interface ContributorPick { user: { id: string; name: string; email: string }; team: string; row: ContributorRow }

interface Props {
  /** Reads the repository's history and matches each author to a WIPit account. */
  load: () => Promise<ContributorsResponse>;
  teams: TeamChoice[];
  submitLabel: (count: number) => string;
  onSubmit: (picks: ContributorPick[]) => Promise<void>;
  /** Shown when the project has no repository yet. */
  noRepositoryHint?: string;
}

const HOW_LABEL: Record<string, string> = {
  github: 'Confirmed by GitHub',
  email: 'Matched by email',
  name: 'Matched by name',
};

function ago(iso: string): string {
  const d = Math.floor((Date.now() - new Date(iso).getTime()) / 86400000);
  if (d < 1) return 'today';
  if (d < 30) return `${d}d ago`;
  if (d < 365) return `${Math.floor(d / 30)}mo ago`;
  return `${Math.floor(d / 365)}y ago`;
}

/**
 * Everyone who has committed to the repository, and who they are in WIPit. People with a WIPit account are
 * ticked; the rest are listed with what to do. Nothing is sent until you press the button.
 */
export const ContributorsPanel: React.FC<Props> = ({ load, teams, submitLabel, onSubmit, noRepositoryHint }) => {
  const [data, setData] = useState<ContributorsResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [picked, setPicked] = useState<Record<string, boolean>>({});
  const [team, setTeam] = useState<Record<string, string>>({});
  const [showBots, setShowBots] = useState(false);
  const [busy, setBusy] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const defaultTeam = teams.find((t) => !/pm|po/i.test(t.label))?.id || teams[0]?.id || '';

  const refresh = useCallback(async () => {
    setRefreshing(true);
    setError(null);
    try {
      const res = await load();
      setData(res);
      setPicked((prev) => {
        const next: Record<string, boolean> = {};
        for (const r of res.contributors) {
          const eligible = !!r.user && !r.already_member && !r.invite_pending && !r.is_bot;
          next[r.key] = prev[r.key] ?? eligible;
        }
        return next;
      });
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setRefreshing(false);
    }
  }, [load]);
  useEffect(() => { refresh(); }, [refresh]);

  const rows = useMemo(() => (data?.contributors || []).filter((r) => showBots || !r.is_bot), [data, showBots]);
  const bots = (data?.contributors || []).filter((r) => r.is_bot).length;
  const chosen = rows.filter((r) => picked[r.key] && r.user && !r.already_member && !r.invite_pending);

  const submit = async () => {
    setBusy(true);
    setError(null);
    try {
      await onSubmit(chosen.map((r) => ({ user: r.user!, team: team[r.key] || defaultTeam, row: r })));
      await refresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  if (!data && !error) return <p className="p-4 text-sm text-slate-500 flex items-center gap-2"><Loader2 className="w-4 h-4 animate-spin" /> Reading the commit history…</p>;
  if (data && !data.has_repository) {
    return <p className="p-4 text-sm text-slate-600">{noRepositoryHint || 'Connect a repository first, and its contributors will show up here.'}</p>;
  }

  return (
    <div className="flex flex-col gap-3">
      {error && <p role="alert" className="p-3 rounded-lg border border-rose-200 bg-rose-50 text-sm text-rose-800">{error}</p>}
      <div className="flex items-center justify-between gap-2">
        <p className="text-xs text-slate-600">
          {rows.length} {rows.length === 1 ? 'person has' : 'people have'} committed. People with a WIPit account are ticked.
        </p>
        <button type="button" onClick={refresh} disabled={refreshing}
          className="text-xs text-slate-600 hover:text-slate-900 flex items-center gap-1 disabled:opacity-50" title="Check again, for example after someone connects GitHub">
          <RefreshCw className={`w-3.5 h-3.5 ${refreshing ? 'animate-spin' : ''}`} /> Check again
        </button>
      </div>

      <ul className="rounded-xl border border-slate-200 bg-white divide-y divide-slate-100 max-h-[22rem] overflow-y-auto">
        {rows.map((r) => {
          const canPick = !!r.user && !r.already_member && !r.invite_pending;
          return (
            <li key={r.key} className="px-3 py-2.5 flex items-start gap-3">
              <input type="checkbox" className="mt-1 accent-purple-600" disabled={!canPick} checked={!!picked[r.key] && canPick}
                onChange={(e) => setPicked({ ...picked, [r.key]: e.target.checked })}
                aria-label={r.user ? `Invite ${r.user.name}` : `${r.name} is not on WIPit`} />
              <div className="flex-1 min-w-0">
                <div className="flex flex-wrap items-baseline gap-x-2">
                  <span className="text-sm font-medium text-slate-900">{r.user ? r.user.name : r.name}</span>
                  {r.github_login && <span className="text-xs text-slate-500">@{r.github_login}</span>}
                  {r.user && r.user.name !== r.name && <span className="text-xs text-slate-400">commits as {r.name}</span>}
                </div>
                <div className="text-xs text-slate-500 flex items-center gap-1.5 flex-wrap">
                  <GitCommitHorizontal className="w-3 h-3" /> {r.commits} commits · last {ago(r.last_commit_at)} · {r.emails.length > 1 ? `${r.emails.length} emails` : r.emails[0]}
                </div>
                <div className="mt-1 text-xs">
                  {r.already_member ? <span className="text-emerald-700">Already on the project</span>
                    : r.invite_pending ? <span className="text-amber-700">Invite sent, waiting for an answer</span>
                    : r.user ? <span className="text-slate-700">On WIPit · {HOW_LABEL[r.how] || ''}</span>
                    : <span className="text-slate-500">{r.note}{r.suggestions.length ? ` Maybe ${r.suggestions.map((s) => s.name).join(' or ')}?` : ''}</span>}
                </div>
              </div>
              {canPick && teams.length > 0 && (
                <select aria-label={`Team for ${r.user!.name}`} value={team[r.key] || defaultTeam}
                  onChange={(e) => setTeam({ ...team, [r.key]: e.target.value })}
                  className="px-2 py-1 rounded-md border border-slate-300 text-xs shrink-0">
                  {teams.map((t) => <option key={t.id} value={t.id}>{t.label}</option>)}
                </select>
              )}
            </li>
          );
        })}
        {rows.length === 0 && <li className="px-3 py-6 text-center text-sm text-slate-500">No commits found yet.</li>}
      </ul>

      <div className="flex items-center justify-between gap-3">
        {bots > 0 ? (
          <button type="button" onClick={() => setShowBots(!showBots)} className="text-xs text-slate-600 hover:text-slate-900">
            {showBots ? 'Hide' : 'Show'} {bots} bot{bots === 1 ? '' : 's'}
          </button>
        ) : <span />}
        <button type="button" onClick={submit} disabled={busy || chosen.length === 0}
          className="px-4 py-2 rounded-lg bg-purple-600 hover:bg-purple-700 text-white text-sm font-medium disabled:opacity-40 flex items-center gap-2">
          {busy && <Loader2 className="w-4 h-4 animate-spin" />}{submitLabel(chosen.length)}
        </button>
      </div>
    </div>
  );
};
