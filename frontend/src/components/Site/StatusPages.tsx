import React, { useMemo } from 'react';
import { ArrowLeft, ArrowRight, CheckCircle2 } from 'lucide-react';
import { usePageMeta } from '../../services/pageMeta';
import { CONTACT_SENT_KEY } from './ContactPage';
import { appPath, CONTACT_EMAIL, SitePage, sitePath } from './SitePage';

const PRIMARY = 'inline-flex h-11 items-center gap-2 rounded-xl bg-violet-600 px-5 text-[15px] font-semibold text-white hover:bg-violet-500';
const SECONDARY = 'inline-flex h-11 items-center gap-2 rounded-xl border border-slate-300 bg-white px-5 text-[15px] font-semibold text-[#110E1F] hover:bg-slate-50';

/** After the contact form. */
export const ThanksPage: React.FC = () => {
  usePageMeta({ title: 'Message sent', description: 'Thanks for contacting WIPit.', noindex: true });
  const email = useMemo(() => {
    try { return sessionStorage.getItem(CONTACT_SENT_KEY); } catch { return null; }
  }, []);
  return (
    <SitePage>
      <div className="py-6 sm:py-12">
        <CheckCircle2 className="size-12 text-emerald-600" aria-hidden="true" />
        <h1 className="mt-6 font-brico text-[clamp(36px,6vw,56px)] font-semibold leading-[1.02] tracking-[-0.03em]">Thanks, your message is on its way.</h1>
        <p className="mt-5 max-w-xl text-[18px] leading-[1.6] text-slate-700">
          {email ? <>We'll reply to <strong>{email}</strong>.</> : <>We'll reply by email.</>} If it's urgent, write to{' '}
          <a href={`mailto:${CONTACT_EMAIL}`} className="font-medium text-violet-700 underline underline-offset-2">{CONTACT_EMAIL}</a>.
        </p>
        <div className="mt-10 flex flex-wrap gap-3">
          <a href={appPath('signup')} className={PRIMARY}>Try WIPit free<ArrowRight className="size-4" /></a>
          <a href={sitePath('/')} className={SECONDARY}><ArrowLeft className="size-4" />Back to home</a>
        </div>
      </div>
    </SitePage>
  );
};

/** Any address that isn't a page. Cloudflare serves the static public/404.html (with a 404 status) for unknown
 *  paths; this covers unknown in-app addresses (#/something) and local development. */
export const NotFoundPage: React.FC = () => {
  usePageMeta({ title: 'Page not found', description: "This page doesn't exist.", noindex: true });
  return (
    <SitePage>
      <div className="py-6 sm:py-12">
        <p className="font-brico text-[96px] font-semibold leading-none tracking-[-0.05em] text-violet-600/25" aria-hidden="true">404</p>
        <h1 className="mt-4 font-brico text-[clamp(32px,5vw,48px)] font-semibold leading-[1.05] tracking-[-0.03em]">This page doesn't exist.</h1>
        <p className="mt-4 max-w-xl text-[18px] leading-[1.6] text-slate-700">
          The link may be old or mistyped. Head back to the home page, or tell us what you were looking for.
        </p>
        <div className="mt-10 flex flex-wrap gap-3">
          <a href={sitePath('/')} className={PRIMARY}><ArrowLeft className="size-4" />Back to home</a>
          <a href={appPath('workspace')} className={SECONDARY}>Open your workspace</a>
          <a href={sitePath('/contact')} className={SECONDARY}>Contact us</a>
        </div>
      </div>
    </SitePage>
  );
};
