import React, { useEffect } from 'react';
import '@fontsource-variable/bricolage-grotesque';
import '@fontsource-variable/dm-sans';
import { ArrowRight } from 'lucide-react';
import { appOrigin, marketingOrigin } from '../../services/sites';
import { resetConsent } from '../../services/analytics';
import { session } from '../../services/session';
import { SiteAccountMenu, useSignedInPerson } from './SiteAccountMenu';

export const CONTACT_EMAIL = 'contact@wipit.dev';
export const SUPPORT_EMAIL = 'support@wipit.dev';

/** A page of the marketing site (privacy, terms, contact...). On the app site these live on wipit.dev. */
export const sitePath = (path: string) => `${marketingOrigin ?? ''}${path}`;
/** A view of the app (#/signup...). On the marketing site the app lives on app.wipit.dev. */
export const appPath = (hashPath: string) => `${appOrigin ?? ''}/#/${hashPath}`;

/** Footer shared by the landing page and the standalone site pages. */
export const SiteFooter: React.FC<{ extraLinks?: React.ReactNode }> = ({ extraLinks }) => (
  <footer data-theme="dark" className="bg-[#06080F] font-dm text-white">
    <div className="mx-auto flex max-w-6xl flex-col gap-8 border-t border-white/10 px-5 py-10 sm:flex-row sm:items-start sm:justify-between">
      <div>
        <a href={sitePath('/')} className="flex items-center gap-2">
          <img src="/WIPIT_logo.png" alt="" className="h-6 w-auto" />
          <span className="font-brico text-[18px] font-bold">WIPit<span className="text-violet-500">.</span></span>
        </a>
        <p className="mt-2 text-[13px] text-white/45">Your board should match your code.</p>
        <p className="mt-4 text-[13px] text-white/60">
          Questions? <a href={`mailto:${CONTACT_EMAIL}`} className="text-white underline underline-offset-2 hover:text-violet-300">{CONTACT_EMAIL}</a>
        </p>
      </div>
      <nav aria-label="Footer" className="flex flex-wrap gap-x-6 gap-y-2 text-[14px] sm:max-w-md sm:justify-end">
        {extraLinks}
        <a href={sitePath('/contact')} className="text-white/55 hover:text-white">Contact</a>
        <a href={sitePath('/privacy')} className="text-white/55 hover:text-white">Privacy Policy</a>
        <a href={sitePath('/terms')} className="text-white/55 hover:text-white">Terms of Service</a>
        <button type="button" onClick={resetConsent} className="text-white/55 hover:text-white">Cookie settings</button>
      </nav>
    </div>
    <p className="mx-auto max-w-6xl px-5 pb-8 text-[12px] text-white/30">&copy; {new Date().getFullYear()} WIPit</p>
  </footer>
);

/**
 * Layout for the standalone pages: a dark bar with the logo and the sign-up button (or the account menu), a light reading area, the footer.
 */
export const SitePage: React.FC<{ children: React.ReactNode; narrow?: boolean }> = ({ children, narrow = true }) => {
  const [person, refreshPerson] = useSignedInPerson();
  useEffect(() => {
    // The landing page darkens <body>; these pages are light.
    document.body.style.backgroundColor = '#F6F5FB';
    return () => { document.body.style.backgroundColor = ''; };
  }, []);
  return (
    <div className="flex min-h-screen flex-col bg-[#F6F5FB] font-dm text-[#110E1F] antialiased">
      <a href="#content" className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-4 focus:z-50 focus:rounded-lg focus:bg-violet-600 focus:px-3 focus:py-2 focus:text-white">Skip to content</a>
      <header className="bg-[#06080F] text-white">
        <nav aria-label="Main" className="mx-auto flex max-w-6xl items-center justify-between gap-4 px-5 py-4">
          <a href={sitePath('/')} className="flex items-center gap-2" aria-label="WIPit home">
            <img src="/WIPIT_logo.png" alt="" className="h-7 w-auto" />
            <span className="font-brico text-[20px] font-bold tracking-[-0.02em]">WIPit<span className="text-violet-500">.</span></span>
          </a>
          <div className="flex items-center gap-2">
            <a href={sitePath('/contact')} className="hidden rounded-full px-4 py-2 text-[14px] text-white/70 hover:text-white sm:inline-flex">Contact</a>
            {person ? (
              <SiteAccountMenu
                person={person}
                onOpenWorkspace={() => window.location.assign(appPath('workspace'))}
                onOpenMyTasks={() => window.location.assign(appPath('workspace/my-tasks'))}
                onSignOut={() => { session.clear(); refreshPerson(); }}
                triggerClassName="text-white hover:bg-white/10"
              />
            ) : (
              <a href={appPath('signup')} className="inline-flex h-10 items-center gap-2 rounded-full bg-violet-600 px-4 text-[14px] font-semibold text-white hover:bg-violet-500">
                Start Free<ArrowRight className="size-4" />
              </a>
            )}
          </div>
        </nav>
      </header>
      <main id="content" tabIndex={-1} className={`mx-auto w-full flex-1 px-5 py-14 outline-none sm:py-20 ${narrow ? 'max-w-3xl' : 'max-w-6xl'}`}>
        {children}
      </main>
      <SiteFooter />
    </div>
  );
};
