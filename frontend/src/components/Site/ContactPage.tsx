import React, { useEffect, useRef, useState } from 'react';
import { AlertCircle, Loader2, Mail, Send } from 'lucide-react';
import { api, ApiError } from '../../services/api';
import { usePageMeta } from '../../services/pageMeta';
import { Turnstile, TurnstileHandle } from '../Auth/Turnstile';
import { CONTACT_EMAIL, SitePage, sitePath } from './SitePage';

/** The thank-you page reads the sender's address from here, so it never goes in the URL. */
export const CONTACT_SENT_KEY = 'wipit_contact_sent';

type Field = 'name' | 'email' | 'message';
const EMAIL_RE = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;

function validate(v: { name: string; email: string; message: string }): Partial<Record<Field, string>> {
  const e: Partial<Record<Field, string>> = {};
  if (!v.name.trim()) e.name = 'Enter your name.';
  if (!v.email.trim()) e.email = 'Enter your email so we can reply.';
  else if (!EMAIL_RE.test(v.email.trim())) e.email = 'Enter a valid email address, like you@company.com.';
  if (v.message.trim().length < 10) e.message = 'Tell us a little more (at least 10 characters).';
  return e;
}

const LABEL = 'block text-[14px] font-semibold text-[#110E1F]';
const inputCls = (bad: boolean) =>
  `mt-1.5 w-full rounded-xl border bg-white px-3.5 py-2.5 text-[15px] text-[#110E1F] placeholder-slate-400 focus:outline-none focus:ring-2 ${
    bad ? 'border-rose-400 focus:border-rose-500 focus:ring-rose-500/20' : 'border-slate-300 focus:border-violet-600 focus:ring-violet-600/20'
  }`;

const FieldError: React.FC<{ id: string; msg?: string }> = ({ id, msg }) =>
  msg ? <p id={id} className="mt-1.5 flex items-center gap-1.5 text-[13px] text-rose-700"><AlertCircle className="size-3.5 shrink-0" />{msg}</p> : null;

export const ContactPage: React.FC = () => {
  usePageMeta({
    title: 'Contact',
    description: 'Questions, demos or support: send the WIPit team a message or email contact@wipit.dev.',
    path: '/contact',
  });
  const [form, setForm] = useState({ name: '', email: '', company: '', message: '' });
  const [errors, setErrors] = useState<Partial<Record<Field, string>>>({});
  const [touched, setTouched] = useState(false);
  const [sending, setSending] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [siteKey, setSiteKey] = useState<string | null | undefined>(undefined);
  const [humanToken, setHumanToken] = useState<string | null>(null);
  const turnstile = useRef<TurnstileHandle>(null);
  const refs = { name: useRef<HTMLInputElement>(null), email: useRef<HTMLInputElement>(null), message: useRef<HTMLTextAreaElement>(null) };

  useEffect(() => {
    api.getAuthProviders().then((p) => setSiteKey(p.turnstile_site_key || null)).catch(() => setSiteKey(null));
  }, []);

  const set = (k: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => {
    const next = { ...form, [k]: e.target.value };
    setForm(next);
    if (touched) setErrors(validate(next));   // once they've tried to send, errors update as they type
  };

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setTouched(true);
    setProblem(null);
    const found = validate(form);
    setErrors(found);
    const first = (['name', 'email', 'message'] as Field[]).find((f) => found[f]);
    if (first) { refs[first].current?.focus(); return; }
    if (siteKey && !humanToken) { setProblem('Complete the human check before sending.'); return; }
    setSending(true);
    try {
      await api.sendContact({ name: form.name.trim(), email: form.email.trim(), company: form.company.trim() || undefined,
        message: form.message.trim(), turnstile_token: humanToken });
      try { sessionStorage.setItem(CONTACT_SENT_KEY, form.email.trim()); } catch { /* ignore */ }
      window.location.assign(sitePath('/thanks'));
    } catch (err) {
      const fields = err instanceof ApiError && err.detail && typeof err.detail === 'object' ? err.detail.fields : null;
      if (fields) setErrors(fields);
      setProblem(err instanceof Error ? err.message : `We couldn't send your message. Email ${CONTACT_EMAIL} instead.`);
      turnstile.current?.reset();
      setHumanToken(null);
      setSending(false);
    }
  };

  const describe = (f: Field) => (errors[f] ? `contact-${f}-error` : undefined);

  return (
    <SitePage narrow={false}>
      <div className="grid gap-12 lg:grid-cols-[minmax(0,0.9fr)_minmax(0,1.1fr)] lg:gap-20">
        <div>
          <h1 className="font-brico text-[clamp(36px,6vw,60px)] font-semibold leading-[1.02] tracking-[-0.03em]">Talk to the WIPit team</h1>
          <p className="mt-5 max-w-md text-[18px] leading-[1.6] text-slate-700">
            Questions about plans, a demo for your team, or help with your workspace. We read every message and reply by email.
          </p>
          <div className="mt-10 space-y-5 text-[15px]">
            <p className="flex items-start gap-3">
              <Mail className="mt-0.5 size-5 shrink-0 text-violet-600" />
              <span>
                <span className="block font-semibold">Email us directly</span>
                <a href={`mailto:${CONTACT_EMAIL}`} className="text-violet-700 underline underline-offset-2">{CONTACT_EMAIL}</a>
              </span>
            </p>
            <p className="text-slate-600">
              Already using WIPit and stuck? <a href="mailto:support@wipit.dev" className="text-violet-700 underline underline-offset-2">support@wipit.dev</a>
            </p>
          </div>
        </div>

        <form onSubmit={submit} noValidate className="rounded-3xl border border-slate-200 bg-white p-6 shadow-[0_20px_60px_-30px_rgba(17,14,31,0.35)] sm:p-8" aria-describedby={problem ? 'contact-problem' : undefined}>
          {problem && (
            <div id="contact-problem" role="alert" className="mb-5 flex items-start gap-2.5 rounded-xl border border-rose-200 bg-rose-50 p-3 text-[14px] text-rose-800">
              <AlertCircle className="mt-0.5 size-4 shrink-0" /><span>{problem}</span>
            </div>
          )}
          <div className="grid gap-5 sm:grid-cols-2">
            <div>
              <label htmlFor="contact-name" className={LABEL}>Name</label>
              <input id="contact-name" ref={refs.name} autoComplete="name" value={form.name} onChange={set('name')} maxLength={120}
                aria-invalid={Boolean(errors.name)} aria-describedby={describe('name')} className={inputCls(Boolean(errors.name))} />
              <FieldError id="contact-name-error" msg={errors.name} />
            </div>
            <div>
              <label htmlFor="contact-email" className={LABEL}>Work email</label>
              <input id="contact-email" ref={refs.email} type="email" autoComplete="email" value={form.email} onChange={set('email')} maxLength={255}
                placeholder="you@company.com" aria-invalid={Boolean(errors.email)} aria-describedby={describe('email')} className={inputCls(Boolean(errors.email))} />
              <FieldError id="contact-email-error" msg={errors.email} />
            </div>
          </div>
          <div className="mt-5">
            <label htmlFor="contact-company" className={LABEL}>Company <span className="font-normal text-slate-500">(optional)</span></label>
            <input id="contact-company" autoComplete="organization" value={form.company} onChange={set('company')} maxLength={160} className={inputCls(false)} />
          </div>
          <div className="mt-5">
            <label htmlFor="contact-message" className={LABEL}>How can we help?</label>
            <textarea id="contact-message" ref={refs.message} rows={6} value={form.message} onChange={set('message')} maxLength={5000}
              aria-invalid={Boolean(errors.message)} aria-describedby={describe('message')} className={`${inputCls(Boolean(errors.message))} resize-y`} />
            <FieldError id="contact-message-error" msg={errors.message} />
          </div>
          {siteKey && (
            <div className="mt-5">
              <Turnstile ref={turnstile} siteKey={siteKey} onToken={setHumanToken} onError={setProblem} />
            </div>
          )}
          <button type="submit" disabled={sending}
            className="mt-6 inline-flex h-12 w-full items-center justify-center gap-2 rounded-xl bg-violet-600 px-6 text-[15px] font-semibold text-white hover:bg-violet-500 disabled:opacity-60">
            {sending ? <Loader2 className="size-4 animate-spin" /> : <Send className="size-4" />}
            {sending ? 'Sending…' : 'Send message'}
          </button>
          <p className="mt-3 text-[12px] text-slate-500">
            We use your details only to reply. See our <a href={sitePath('/privacy')} className="underline underline-offset-2">Privacy Policy</a>.
          </p>
        </form>
      </div>
    </SitePage>
  );
};
