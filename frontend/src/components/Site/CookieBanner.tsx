import React, { useEffect, useState } from 'react';
import { CONSENT_EVENT, loadAnalytics, readConsent, saveConsent } from '../../services/analytics';
import { session } from '../../services/session';
import { sitePath } from './SitePage';
import { appOrigin } from '../../services/sites';

/** The landing page's hero keeps its text and buttons at the bottom, so there the banner sits under the header.
 *  Everywhere else (forms, legal pages, the workspace) the bottom corner is the quiet spot. */
function onLanding(): boolean {
  if (window.location.pathname !== '/' || window.location.host.startsWith('app.')) return false;
  const section = window.location.hash.replace(/^#\/?/, '').split(/[/?]/)[0];
  // wipit.dev always shows the landing page there; a single-site install shows the workspace to a signed-in person.
  return section === 'home' || (section === '' && (Boolean(appOrigin) || !session.token()));
}

/**
 * Asks once whether analytics may run. WIPit's only own cookies are essential (keeping you signed in),
 * so "Essential only" loses nothing. Re-opened from "Cookie settings" in the footer.
 */
export const CookieBanner: React.FC = () => {
  const [open, setOpen] = useState(() => readConsent() === null);
  const [top, setTop] = useState(onLanding);

  useEffect(() => {
    loadAnalytics();   // a returning visitor who already said yes
    const sync = () => setOpen(readConsent() === null);
    const place = () => setTop(onLanding());
    window.addEventListener(CONSENT_EVENT, sync);
    window.addEventListener('hashchange', place);
    return () => { window.removeEventListener(CONSENT_EVENT, sync); window.removeEventListener('hashchange', place); };
  }, []);

  if (!open) return null;
  return (
    <div role="region" aria-label="Cookie choices"
      className={`fixed inset-x-3 z-[70] rounded-2xl border border-slate-200 bg-white p-3.5 font-dm text-[13px] leading-snug text-slate-700 shadow-[0_20px_60px_-20px_rgba(17,14,31,0.45)] sm:inset-x-auto sm:max-w-sm sm:p-4 ${
        top ? 'top-[84px] sm:right-5 sm:top-24' : 'bottom-3 sm:bottom-5 sm:left-5'}`}>
      <p>
        We'd like to count page visits with privacy-friendly analytics: no tracking cookies, no personal data. Details in our <a href={sitePath('/privacy#cookies')} className="font-medium text-violet-700 underline underline-offset-2">Privacy Policy</a>.
      </p>
      <div className="mt-3 flex flex-wrap justify-end gap-2">
        <button type="button" onClick={() => saveConsent('essential')}
          className="h-9 rounded-lg border border-slate-300 px-3.5 font-semibold text-slate-700 hover:bg-slate-50">Essential only</button>
        <button type="button" onClick={() => saveConsent('all')}
          className="h-9 rounded-lg bg-violet-600 px-3.5 font-semibold text-white hover:bg-violet-500">Allow analytics</button>
      </div>
    </div>
  );
};
