import React, { useEffect, useRef, useState } from 'react';
import { ChevronDown, Cookie, LayoutGrid, ListChecks, LifeBuoy, LogOut } from 'lucide-react';
import { resetConsent } from '../../services/analytics';
import { session, SignedInPerson } from '../../services/session';
import { Avatar, initialsOf } from '../Landing/primitives';

/** Who is signed in, read from the shared session and re-read whenever the tab comes back into view (the person
 *  may have signed in or out on the other site meanwhile). */
export function useSignedInPerson(): [SignedInPerson | null, () => void] {
  const [who, setWho] = useState<SignedInPerson | null>(() => session.who());
  useEffect(() => {
    const sync = () => setWho(session.who());
    window.addEventListener('focus', sync);
    document.addEventListener('visibilitychange', sync);
    return () => { window.removeEventListener('focus', sync); document.removeEventListener('visibilitychange', sync); };
  }, []);
  return [who, () => setWho(session.who())];
}

interface Props {
  person: SignedInPerson;
  onOpenWorkspace: () => void;
  onOpenMyTasks: () => void;
  onSignOut: () => void;
  /** Classes for the trigger button, so it matches the bar it sits in. */
  triggerClassName?: string;
}

/**
 * The signed-in person's menu on the landing page and the site pages: their name, then the workspace, their tasks,
 * help, cookie settings and sign-out.
 */
export const SiteAccountMenu: React.FC<Props> = ({ person, onOpenWorkspace, onOpenMyTasks, onSignOut, triggerClassName = '' }) => {
  const [open, setOpen] = useState(false);
  const rootRef = useRef<HTMLDivElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const menuRef = useRef<HTMLDivElement>(null);
  const firstName = person.name.trim().split(/\s+/)[0] || person.name;

  useEffect(() => {
    if (!open) return;
    menuRef.current?.querySelector<HTMLElement>('[role="menuitem"]')?.focus();
    const onDown = (e: MouseEvent) => { if (!rootRef.current?.contains(e.target as Node)) setOpen(false); };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') { setOpen(false); triggerRef.current?.focus(); return; }
      if (e.key !== 'ArrowDown' && e.key !== 'ArrowUp') return;
      e.preventDefault();
      const items = Array.from(menuRef.current?.querySelectorAll<HTMLElement>('[role="menuitem"]') ?? []);
      const at = items.indexOf(document.activeElement as HTMLElement);
      items[(at + (e.key === 'ArrowDown' ? 1 : -1) + items.length) % items.length]?.focus();
    };
    document.addEventListener('mousedown', onDown);
    document.addEventListener('keydown', onKey);
    return () => { document.removeEventListener('mousedown', onDown); document.removeEventListener('keydown', onKey); };
  }, [open]);

  const pick = (action: () => void) => () => { setOpen(false); action(); };
  const item = 'flex w-full items-center gap-3 rounded-lg px-3 py-2.5 text-left text-[14px] text-slate-700 outline-none hover:bg-violet-50 hover:text-violet-800 focus-visible:bg-violet-50 focus-visible:text-violet-800';

  return (
    <div ref={rootRef} className="relative">
      <button
        ref={triggerRef}
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label={`Account menu for ${person.name}`}
        className={`inline-flex h-11 items-center gap-2 rounded-full pl-1.5 pr-3 text-[14px] font-medium ${triggerClassName}`}
      >
        <Avatar initials={initialsOf(person.name)} src={person.github_avatar} className="size-8 text-[11px] !rounded-full" />
        <span className="hidden max-w-[12ch] truncate sm:inline">{firstName}</span>
        <ChevronDown className={`size-4 opacity-70 transition-transform ${open ? 'rotate-180' : ''}`} />
      </button>
      {open && (
        <div ref={menuRef} role="menu" aria-label="Account" className="absolute right-0 top-full z-[60] mt-2 w-64 rounded-2xl border border-slate-200 bg-white p-1.5 text-slate-900 shadow-[0_24px_60px_-20px_rgba(17,14,31,0.45)]">
          <div className="border-b border-slate-100 px-3 pb-3 pt-2">
            <p className="truncate text-[14px] font-semibold">{person.name}</p>
            {person.email && <p className="truncate text-[13px] text-slate-500">{person.email}</p>}
          </div>
          <div className="py-1">
            <button type="button" role="menuitem" onClick={pick(onOpenWorkspace)} className={item}><LayoutGrid className="size-4 text-slate-400" />Go to workspace</button>
            <button type="button" role="menuitem" onClick={pick(onOpenMyTasks)} className={item}><ListChecks className="size-4 text-slate-400" />My tasks</button>
          </div>
          <div className="border-t border-slate-100 py-1">
            <a role="menuitem" href="mailto:support@wipit.dev" onClick={() => setOpen(false)} className={item}><LifeBuoy className="size-4 text-slate-400" />Get help</a>
            <button type="button" role="menuitem" onClick={pick(resetConsent)} className={item}><Cookie className="size-4 text-slate-400" />Cookie settings</button>
          </div>
          <div className="border-t border-slate-100 pt-1">
            <button type="button" role="menuitem" onClick={pick(onSignOut)} className={item}><LogOut className="size-4 text-slate-400" />Sign out</button>
          </div>
        </div>
      )}
    </div>
  );
};
