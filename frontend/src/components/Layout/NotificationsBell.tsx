import { Pop } from '../Common/Pop';
import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Bell, Check, X } from 'lucide-react';
import { api } from '../../services/api';
import { NotificationItem } from '../../types';

interface Props {
  /** Open the project (and optionally a tab or task) a notification points to. */
  onOpen: (projectId: string | null | undefined, tab?: string, taskId?: string) => void;
  /** Called after an invitation is accepted, so the project list can refresh. */
  onMembershipChanged: () => void;
}

const POLL_MS = 30_000;

function timeAgo(iso: string): string {
  const s = Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000);
  if (s < 60) return 'just now';
  if (s < 3600) return `${Math.floor(s / 60)}m ago`;
  if (s < 86400) return `${Math.floor(s / 3600)}h ago`;
  return `${Math.floor(s / 86400)}d ago`;
}

/** The bell next to the account menu: invites to answer, reviews waiting, tasks due. */
export const NotificationsBell: React.FC<Props> = ({ onOpen, onMembershipChanged }) => {
  const [open, setOpen] = useState(false);
  const [items, setItems] = useState<NotificationItem[]>([]);
  const [unread, setUnread] = useState(0);
  const [busy, setBusy] = useState<string | null>(null);
  const [declining, setDeclining] = useState<string | null>(null);
  const [preferred, setPreferred] = useState('');
  const [note, setNote] = useState('');
  const [error, setError] = useState<string | null>(null);
  const ref = useRef<HTMLDivElement>(null);

  const load = useCallback(async () => {
    try {
      const res = await api.getNotifications();
      setItems(res.items);
      setUnread(res.unread);
    } catch {
      /* keep what we have */
    }
  }, []);

  useEffect(() => {
    load();
    const t = setInterval(load, POLL_MS);
    const onPush = () => load();
    window.addEventListener('wipit:notification', onPush);
    return () => { clearInterval(t); window.removeEventListener('wipit:notification', onPush); };
  }, [load]);

  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => { if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false); };
    const esc = (e: KeyboardEvent) => { if (e.key === 'Escape') setOpen(false); };
    document.addEventListener('mousedown', close);
    document.addEventListener('keydown', esc);
    return () => { document.removeEventListener('mousedown', close); document.removeEventListener('keydown', esc); };
  }, [open]);

  const markRead = async (n: NotificationItem) => {
    if (!n.read) {
      setItems((prev) => prev.map((x) => (x.id === n.id ? { ...x, read: true } : x)));
      setUnread((u) => Math.max(0, u - 1));
      api.markNotificationRead(n.id).catch(() => null);
    }
  };

  const openItem = (n: NotificationItem) => {
    markRead(n);
    if (n.kind === 'INVITE') return;
    setOpen(false);
    onOpen(n.project_id, n.data.tab as string | undefined, n.data.task_id as string | undefined);
  };

  const answer = async (n: NotificationItem, accept: boolean) => {
    const id = n.data.invitation_id;
    if (!id) return;
    setBusy(n.id);
    setError(null);
    try {
      if (accept) {
        await api.acceptInvite(id);
        onMembershipChanged();
      } else {
        await api.rejectInvite(id, { preferred_team_id: preferred || null, note: note.trim() || undefined });
      }
      setDeclining(null);
      setPreferred('');
      setNote('');
      await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(null);
    }
  };

  const markAll = async () => {
    await api.markAllNotificationsRead().catch(() => null);
    load();
  };

  return (
    <div className="relative" ref={ref}>
      <button type="button" onClick={() => setOpen(!open)} aria-expanded={open} aria-haspopup="dialog"
        aria-label={unread ? `Notifications, ${unread} unread` : 'Notifications'}
        className="relative p-2 rounded-lg text-slate-600 hover:text-slate-900 hover:bg-slate-100">
        <Bell className="w-5 h-5" />
        {unread > 0 && (
          <span className="absolute -top-0.5 -right-0.5 min-w-[1.1rem] h-[1.1rem] px-1 rounded-full bg-rose-600 text-white text-[10px] font-semibold flex items-center justify-center">
            {unread > 9 ? '9+' : unread}
          </span>
        )}
      </button>

      <Pop open={open} role="dialog" aria-label="Notifications"
          className="absolute right-0 top-full mt-2 w-[22rem] max-w-[calc(100vw-2rem)] rounded-xl border border-white/60 glass shadow-pop z-50 overflow-hidden">
          <div className="px-4 py-3 border-b border-slate-100 flex items-center justify-between">
            <h2 className="text-sm font-semibold text-slate-900">Notifications</h2>
            {unread > 0 && (
              <button type="button" onClick={markAll} className="text-xs text-purple-700 hover:underline">Mark all as read</button>
            )}
          </div>
          {error && <div className="px-4 py-2 text-xs text-rose-700 bg-rose-50 border-b border-rose-100">{error}</div>}
          <ul className="max-h-[28rem] overflow-y-auto divide-y divide-slate-100">
            {items.length === 0 && (
              <li className="px-4 py-8 text-center text-sm text-slate-500">You're all caught up.</li>
            )}
            {items.map((n) => {
              const pendingInvite = n.kind === 'INVITE' && n.data.invitation_status === 'PENDING';
              return (
                <li key={n.id} className={`px-4 py-3 ${n.read ? 'bg-white' : 'bg-purple-50/50'}`}>
                  <button type="button" onClick={() => openItem(n)} className="w-full text-left flex items-start gap-2.5">
                    {!n.read && <span className="mt-1.5 size-2 rounded-full bg-purple-600 shrink-0" aria-label="Unread" />}
                    <span className="flex-1 min-w-0">
                      <span className="block text-sm text-slate-900 font-medium leading-snug">{n.title}</span>
                      {n.body && <span className="block text-xs text-slate-600 mt-0.5">{n.body}</span>}
                      <span className="block text-[11px] text-slate-400 mt-1">{timeAgo(n.created_at)}</span>
                    </span>
                  </button>

                  {n.kind === 'INVITE' && !pendingInvite && (
                    <p className="mt-1.5 ml-4 text-xs text-slate-500">
                      {n.data.invitation_status === 'ACCEPTED' ? 'You joined.' : n.data.invitation_status === 'REJECTED'
                        ? 'You declined.' : 'This invite was withdrawn.'}
                    </p>
                  )}
                  {pendingInvite && declining !== n.id && (
                    <div className="mt-2 ml-4 flex gap-2">
                      <button type="button" disabled={busy === n.id} onClick={() => answer(n, true)}
                        className="px-3 py-1.5 rounded-lg bg-purple-600 hover:bg-purple-700 text-white text-xs font-medium flex items-center gap-1 disabled:opacity-50">
                        <Check className="w-3.5 h-3.5" /> Accept
                      </button>
                      <button type="button" disabled={busy === n.id} onClick={() => { setDeclining(n.id); setPreferred(''); setNote(''); }}
                        className="px-3 py-1.5 rounded-lg border border-slate-300 text-xs font-medium text-slate-700 hover:bg-slate-50 flex items-center gap-1">
                        <X className="w-3.5 h-3.5" /> Decline
                      </button>
                    </div>
                  )}
                  {pendingInvite && declining === n.id && (
                    <div className="mt-2 ml-4 flex flex-col gap-2">
                      <label className="text-xs text-slate-700" htmlFor={`pref-${n.id}`}>Rather join another team? (optional)</label>
                      <select id={`pref-${n.id}`} value={preferred} onChange={(e) => setPreferred(e.target.value)}
                        className="px-2 py-1.5 rounded-lg border border-slate-300 text-xs">
                        <option value="">No preference</option>
                        {(n.data.teams || []).filter((t) => t.name !== n.data.team_name).map((t) => (
                          <option key={t.id} value={t.id}>{t.name}</option>
                        ))}
                      </select>
                      <input value={note} onChange={(e) => setNote(e.target.value)} placeholder="Add a note (optional)"
                        aria-label="Note to the person who invited you" className="px-2 py-1.5 rounded-lg border border-slate-300 text-xs" />
                      <div className="flex gap-2">
                        <button type="button" disabled={busy === n.id} onClick={() => answer(n, false)}
                          className="px-3 py-1.5 rounded-lg bg-slate-900 text-white text-xs font-medium disabled:opacity-50">
                          Decline invite
                        </button>
                        <button type="button" onClick={() => setDeclining(null)} className="px-2 text-xs text-slate-600">Cancel</button>
                      </div>
                    </div>
                  )}
                </li>
              );
            })}
          </ul>
        </Pop>
    </div>
  );
};
