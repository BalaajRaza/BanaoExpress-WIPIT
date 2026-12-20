import React, { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { AuthResponse, User } from '../../types';
import { api } from '../../services/api';
import { Loader2, AlertCircle, Eye, EyeOff, ArrowLeft } from 'lucide-react';
import { ContourField } from '../Common/ContourField';
import { session } from '../../services/session';
import { startGithub, LINK_KEY } from '../../services/githubAuth';
import { startSupabase, providerLabel, SocialProvider as SupabaseProvider } from '../../services/supabaseAuth';
import { PlanId, PLAN_LABEL } from '../../services/plan';
import { Turnstile, TurnstileHandle } from './Turnstile';
import { VerifyEmail } from './VerifyEmail';
import { sitePath } from '../Site/SitePage';

const LABEL = 'block text-sm font-medium text-slate-700 mb-1.5';
const INPUT = 'w-full px-3.5 py-2.5 bg-white border border-slate-300 rounded-lg text-sm text-slate-900 placeholder-slate-400 focus:outline-none focus:border-purple-600 focus:ring-2 focus:ring-purple-600/20';
const SOCIAL = 'w-full py-2.5 px-3 bg-white hover:bg-slate-50 border border-slate-300 rounded-lg text-sm font-medium text-slate-800 flex items-center justify-center gap-2.5 disabled:opacity-60';

export interface AuthPageProps {
  onAuthSuccess: (user: User, token: string, onboarded?: boolean) => void;
  /** Which form to open on: the landing page's "Start" buttons open sign-up. */
  initialMode?: 'signin' | 'signup';
  /** The plan picked on the landing page, shown so the visitor knows it carried over. */
  plan?: PlanId | null;
  /** Back to the landing page. */
  onBack?: () => void;
  /** Pre-filled email (an emailed invitation links here with the invitee's address). */
  initialEmail?: string | null;
}

type AuthMode = 'signin' | 'signup';
type FieldErrors = { email?: string; password?: string };

const FieldError: React.FC<{ id: string; msg?: string }> = ({ id, msg }) =>
  msg ? <p id={id} className="mt-1.5 flex items-center gap-1.5 text-xs text-rose-700"><AlertCircle className="w-3.5 h-3.5 shrink-0" />{msg}</p> : null;
const invalid = (bad?: string) => (bad ? ' border-rose-400 focus:border-rose-500 focus:ring-rose-500/20' : '');
type SocialProvider = 'google' | 'apple' | 'github';

export const AuthPage: React.FC<AuthPageProps> = ({ onAuthSuccess, initialMode = 'signin', plan = null, onBack, initialEmail = null }) => {
  const [mode, setMode] = useState<AuthMode>(initialMode);
  useEffect(() => setMode(initialMode), [initialMode]);
  // Sign-in keeps the original palette and fonts (index.css html.site-classic), like the landing page.
  useLayoutEffect(() => {
    document.documentElement.classList.add('site-classic');
    return () => document.documentElement.classList.remove('site-classic');
  }, []);
  const [name, setName] = useState('');
  const [email, setEmail] = useState(initialEmail || '');
  // Waiting for the emailed code (after sign-up, or when an unconfirmed account tries to sign in).
  const [verifying, setVerifying] = useState<{ email: string; notice?: string } | null>(null);
  const [humanToken, setHumanToken] = useState<string | null>(null);
  const turnstileRef = useRef<TurnstileHandle>(null);
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [loading, setLoading] = useState(false);
  const [socialLoading, setSocialLoading] = useState<SocialProvider | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  // Problems with a single field, shown under it; errorMessage is for everything else (wrong password, network).
  const [fieldErrors, setFieldErrors] = useState<FieldErrors>({});
  const [providers, setProviders] = useState<{ github: boolean; mock: boolean; turnstile_site_key?: string | null;
    supabase?: { github: boolean; google: boolean } } | null>(null);
  // GitHub and Google through Supabase when the project has them on; GitHub falls back to WIPit's own OAuth app.
  const viaSupabase = (p: SupabaseProvider) => Boolean(providers?.supabase?.[p]);
  const googleAvailable = viaSupabase('google');

  useEffect(() => {
    api.getAuthProviders().then(setProviders).catch(() => setProviders({ github: false, mock: false }));
  }, []);
  const siteKey = providers?.turnstile_site_key || null;
  // Sign-up and sign-in both ask for the human check: it stops bots creating accounts and guessing passwords.
  const needsHumanCheck = Boolean(siteKey);

  const finish = (res: AuthResponse) => {
    session.save(res.access_token, res.user);
    onAuthSuccess(res.user, res.access_token, Boolean(res.user.onboarding_completed));
  };

  // Returned from GitHub, but an account with this email already has a password: ask for it to prove it's theirs.
  const [linkInfo, setLinkInfo] = useState<{ link_token: string; email: string; provider?: string } | null>(() => {
    try {
      const raw = sessionStorage.getItem(LINK_KEY);
      return raw ? JSON.parse(raw) : null;
    } catch {
      return null;
    }
  });
  const [linkPassword, setLinkPassword] = useState('');
  const [linking, setLinking] = useState(false);

  const handleLink = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!linkInfo) return;
    setLinking(true);
    setErrorMessage(null);
    try {
      const res = await api.githubLinkWithPassword(linkInfo.link_token, linkPassword);
      try { sessionStorage.removeItem(LINK_KEY); } catch { /* ignore */ }
      session.save(res.access_token, res.user);
      onAuthSuccess(res.user, res.access_token, Boolean(res.user.onboarding_completed));
    } catch (err: any) {
      setErrorMessage(err.message || `Could not connect ${providerLabel(linkInfo.provider)}.`);
    } finally {
      setLinking(false);
    }
  };

  const cancelLink = () => {
    try { sessionStorage.removeItem(LINK_KEY); } catch { /* ignore */ }
    setLinkInfo(null);
    setLinkPassword('');
    setErrorMessage(null);
  };

  const handleGithub = async () => {
    setErrorMessage(null);
    setSocialLoading('github');
    try {
      if (viaSupabase('github')) await startSupabase('github');   // leaves the page
      else await startGithub(false);
    } catch (err: any) {
      setErrorMessage(err.message || 'Could not start GitHub sign-in.');
      setSocialLoading(null);
    }
  };

  const handleGoogle = async () => {
    setErrorMessage(null);
    setSocialLoading('google');
    try {
      await startSupabase('google');   // leaves the page
    } catch (err: any) {
      setErrorMessage(err.message || 'Could not start Google sign-in.');
      setSocialLoading(null);
    }
  };

  const handleManualAuth = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMessage(null);

    const trimmedEmail = email.trim();
    const found: FieldErrors = {};
    if (!trimmedEmail) found.email = 'Enter your email.';
    else if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(trimmedEmail)) found.email = 'Enter a valid email address, like you@company.com.';
    if (!password) found.password = 'Enter your password.';
    else if (mode === 'signup' && password.length < 8) found.password = 'Use at least 8 characters for your password.';
    setFieldErrors(found);
    if (found.email || found.password) {
      document.getElementById(found.email ? 'auth-email' : 'auth-password')?.focus();
      return;
    }

    if (needsHumanCheck && !humanToken) {
      setErrorMessage(mode === 'signup' ? 'Complete the human check below, then create your account.' : 'Complete the human check below, then sign in.');
      return;
    }

    setLoading(true);
    try {
      if (mode === 'signup') {
        const res = await api.signup({
          email: trimmedEmail,
          password,
          name: name.trim() || undefined,
          turnstile_token: humanToken || undefined,
        });
        if ('verification_required' in res) {
          // The code page already says where the code went; pass the message only when sending failed.
          setVerifying({ email: res.email, notice: res.code_sent ? undefined : res.message });
          return;
        }
        finish(res);
      } else {
        finish(await api.login({ email: trimmedEmail, password, turnstile_token: humanToken || undefined }));
      }
    } catch (err: any) {
      if (err?.detail?.code === 'EMAIL_NOT_VERIFIED') {
        setVerifying({ email: err.detail.email || trimmedEmail, notice: err.detail.message });
        return;
      }
      console.error('Authentication error:', err);
      setErrorMessage(err.message || "That email and password don't match. Check them and try again.");
    } finally {
      setLoading(false);
      // A Turnstile token works once; get a fresh one for the next attempt.
      if (needsHumanCheck) turnstileRef.current?.reset();
    }
  };

  const handleSocialAuth = async (provider: SocialProvider) => {
    setErrorMessage(null);
    setSocialLoading(provider);

    try {
      const response = await api.socialLogin(provider);
      const { user, access_token } = response;
      const onboarded = Boolean(user.onboarding_completed);

      session.save(access_token, user);

      onAuthSuccess(user, access_token, onboarded);
    } catch (err: any) {
      console.error(`Social auth (${provider}) error:`, err);
      setErrorMessage(err.message || `Failed to sign in with ${provider}. Please try again.`);
    } finally {
      setSocialLoading(null);
    }
  };

  return (
    <div className="min-h-screen grid lg:grid-cols-[minmax(0,1.1fr)_minmax(0,1fr)] bg-slate-50">
      {/* Left: the shader */}
      <aside className="relative hidden lg:flex flex-col justify-between overflow-hidden p-12">
        <ContourField className="absolute inset-0 size-full" />
        <div className="relative flex items-center gap-3 text-white">
          <img src="/WIPIT_logo.png" alt="" className="h-8 w-auto object-contain brightness-0 invert" onError={(e) => ((e.target as HTMLElement).style.display = 'none')} />
          <span className="font-display text-xl font-semibold">WIPit</span>
        </div>
        <div className="relative max-w-md text-white">
          <h2 className="font-display text-4xl font-semibold leading-[1.1]">
            Your board should match your code.
          </h2>
          <p className="mt-4 text-base text-white/70 leading-relaxed">
            WIPit reads your commits and moves tasks to the right column, so nobody has to update a ticket by hand.
          </p>
        </div>
      </aside>

      {/* Right: the form */}
      <main className="flex flex-col justify-center px-6 py-12 sm:px-12">
        <div className="w-full max-w-sm mx-auto">
          {onBack && (
            <button type="button" onClick={onBack} className="mb-8 inline-flex items-center gap-1.5 text-sm font-medium text-slate-500 hover:text-slate-900">
              <ArrowLeft className="w-4 h-4" />Back to home
            </button>
          )}
          <div className="lg:hidden flex items-center gap-2.5 mb-8">
            <img src="/WIPIT_logo.png" alt="" className="h-7 w-auto object-contain" onError={(e) => ((e.target as HTMLElement).style.display = 'none')} />
            <span className="font-display text-lg font-semibold text-slate-900">WIPit</span>
          </div>

          {verifying ? (
            <VerifyEmail
              email={verifying.email}
              password={password}
              notice={verifying.notice}
              onVerified={finish}
              onBack={() => { setVerifying(null); setErrorMessage(null); setMode('signup'); }}
            />
          ) : (<>
          <h1 className="font-display text-3xl font-semibold text-slate-900">
            {mode === 'signin' ? 'Welcome back' : 'Create your account'}
          </h1>
          <p className="mt-2 text-sm text-slate-600">
            {mode === 'signin' ? (
              <>New here?{' '}<button type="button" onClick={() => { setMode('signup'); setErrorMessage(null); setFieldErrors({}); }} className="font-medium text-purple-700 underline underline-offset-2 hover:text-purple-800">Create an account</button></>
            ) : (
              <>Already have one?{' '}<button type="button" onClick={() => { setMode('signin'); setErrorMessage(null); setFieldErrors({}); }} className="font-medium text-purple-700 underline underline-offset-2 hover:text-purple-800">Sign in</button></>
            )}
          </p>

          {plan && (
            <div className="mt-6 p-3 bg-purple-50 border border-purple-200 rounded-lg text-sm text-slate-700">
              Plan selected: <span className="font-semibold text-purple-800">{PLAN_LABEL[plan]}</span>. It stays with you through sign-in, and you can change it later.
            </div>
          )}

          {errorMessage && (
            <div role="alert" className="mt-6 p-3 bg-rose-50 border border-rose-200 rounded-lg flex items-start gap-2.5 text-rose-800 text-sm">
              <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" />
              <div className="flex-1">{errorMessage}</div>
            </div>
          )}

          {linkInfo && (
            <form onSubmit={handleLink} className="mt-6 p-4 rounded-xl border border-purple-200 bg-purple-50 flex flex-col gap-3">
              <p className="text-sm text-slate-800">
                You already have a WIPit account for <strong>{linkInfo.email}</strong>. Enter its password to connect your
                {' '}{providerLabel(linkInfo.provider)} account to it. You'll only need to do this once.
              </p>
              <label htmlFor="auth-link-password" className="sr-only">Password for {linkInfo.email}</label>
              <input id="auth-link-password" type="password" autoFocus autoComplete="current-password" value={linkPassword}
                onChange={(e) => setLinkPassword(e.target.value)} placeholder="Your WIPit password" className={INPUT} />
              <div className="flex gap-2">
                <button type="submit" disabled={linking || !linkPassword}
                  className="px-4 py-2 bg-purple-600 hover:bg-purple-700 disabled:opacity-60 text-white text-sm font-medium rounded-lg flex items-center gap-2">
                  {linking && <Loader2 className="w-4 h-4 animate-spin" />} Connect {providerLabel(linkInfo.provider)} and sign in
                </button>
                <button type="button" onClick={cancelLink} className="px-3 py-2 text-sm text-slate-600 hover:text-slate-900">Not now</button>
              </div>
            </form>
          )}

          <form onSubmit={handleManualAuth} noValidate className="mt-8 flex flex-col gap-4">
            {mode === 'signup' && (
              <div>
                <label htmlFor="auth-name" className={LABEL}>Name</label>
                <input id="auth-name" type="text" autoComplete="name" value={name} onChange={(e) => setName(e.target.value)} placeholder="Jane Smith" className={INPUT} />
              </div>
            )}

            <div>
              <label htmlFor="auth-email" className={LABEL}>Email</label>
              <input id="auth-email" type="email" autoComplete="email" value={email} onChange={(e) => { setEmail(e.target.value); if (fieldErrors.email) setFieldErrors({ ...fieldErrors, email: undefined }); }} placeholder="you@company.com" required aria-invalid={Boolean(fieldErrors.email)} aria-describedby={fieldErrors.email ? 'auth-email-error' : undefined} className={INPUT + invalid(fieldErrors.email)} />
              <FieldError id="auth-email-error" msg={fieldErrors.email} />
            </div>

            <div>
              <label htmlFor="auth-password" className={LABEL}>Password</label>
              <div className="relative">
                <input id="auth-password" type={showPassword ? 'text' : 'password'} autoComplete={mode === 'signin' ? 'current-password' : 'new-password'} value={password} onChange={(e) => { setPassword(e.target.value); if (fieldErrors.password) setFieldErrors({ ...fieldErrors, password: undefined }); }} required minLength={mode === 'signup' ? 8 : undefined} aria-invalid={Boolean(fieldErrors.password)} aria-describedby={[fieldErrors.password ? 'auth-password-error' : '', mode === 'signup' ? 'auth-password-hint' : ''].filter(Boolean).join(' ') || undefined} className={`${INPUT} pr-11${invalid(fieldErrors.password)}`} />
                <button type="button" onClick={() => setShowPassword(!showPassword)} aria-label={showPassword ? 'Hide password' : 'Show password'} className="absolute inset-y-0 right-0 px-3.5 flex items-center text-slate-500 hover:text-slate-800">
                  {showPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                </button>
              </div>
              <FieldError id="auth-password-error" msg={fieldErrors.password} />
            </div>

            {mode === 'signup' && <p id="auth-password-hint" className="-mt-2 text-xs text-slate-500">At least 8 characters.</p>}

            {needsHumanCheck && siteKey && (
              <Turnstile ref={turnstileRef} siteKey={siteKey} onToken={setHumanToken} onError={setErrorMessage} />
            )}

            <button type="submit" disabled={loading || (needsHumanCheck && !humanToken)} className="mt-2 w-full py-2.5 px-4 bg-purple-600 hover:bg-purple-700 disabled:opacity-60 text-white text-sm font-medium rounded-lg flex items-center justify-center gap-2">
              {loading && <Loader2 className="w-4 h-4 animate-spin" />}
              <span>{mode === 'signin' ? 'Sign in' : 'Create account'}</span>
            </button>
          </form>

          <div className="my-6 flex items-center gap-3 text-xs text-slate-500">
            <div className="h-px flex-1 bg-slate-200" /><span>or</span><div className="h-px flex-1 bg-slate-200" />
          </div>

          <div className="flex flex-col gap-2.5">
            {(googleAvailable || providers?.mock) && <button type="button" disabled={socialLoading !== null}
              onClick={() => (googleAvailable ? handleGoogle() : handleSocialAuth('google'))} className={SOCIAL}>
              {socialLoading === 'google' ? <Loader2 className="w-4 h-4 animate-spin text-slate-500" /> : (
                <svg className="w-4 h-4" viewBox="0 0 24 24" aria-hidden="true">
                  <path fill="#4285F4" d="M22.56 12.25c0-.78-.07-1.53-.2-2.25H12v4.26h5.92c-.26 1.37-1.04 2.53-2.21 3.31v2.77h3.57c2.08-1.92 3.28-4.74 3.28-8.09z" />
                  <path fill="#34A853" d="M12 23c2.97 0 5.46-.98 7.28-2.66l-3.57-2.77c-.98.66-2.23 1.06-3.71 1.06-2.86 0-5.29-1.93-6.16-4.53H2.18v2.84C3.99 20.53 7.7 23 12 23z" />
                  <path fill="#FBBC05" d="M5.84 14.09c-.22-.66-.35-1.36-.35-2.09s.13-1.43.35-2.09V7.06H2.18C1.43 8.55 1 10.22 1 12s.43 3.45 1.18 4.94l2.85-2.22.81-.63z" />
                  <path fill="#EA4335" d="M12 5.38c1.62 0 3.06.56 4.21 1.64l3.15-3.15C17.45 2.09 14.97 1 12 1 7.7 1 3.99 3.47 2.18 7.06l3.66 2.84c.87-2.6 3.3-4.52 6.16-4.52z" />
                </svg>
              )}
              <span>{googleAvailable ? 'Continue with Google' : 'Continue with Google (test)'}</span>
            </button>}
            <button type="button" disabled={socialLoading !== null} onClick={handleGithub} className={SOCIAL} title={providers && !providers.github && !viaSupabase('github') ? "GitHub sign-in isn't set up on this server yet" : undefined}>
              {socialLoading === 'github' ? <Loader2 className="w-4 h-4 animate-spin text-slate-500" /> : (
                <svg className="w-4 h-4 fill-slate-900" viewBox="0 0 24 24" aria-hidden="true">
                  <path fillRule="evenodd" clipRule="evenodd" d="M12 2C6.477 2 2 6.484 2 12.017c0 4.425 2.865 8.18 6.839 9.504.5.092.682-.217.682-.483 0-.237-.008-.868-.013-1.703-2.782.605-3.369-1.343-3.369-1.343-.454-1.158-1.11-1.466-1.11-1.466-.908-.62.069-.608.069-.608 1.003.07 1.53 1.032 1.53 1.032.892 1.53 2.341 1.088 2.91.832.092-.647.35-1.088.636-1.338-2.22-.253-4.555-1.113-4.555-4.951 0-1.093.39-1.988 1.029-2.688-.103-.253-.446-1.272.098-2.65 0 0 .84-.27 2.75 1.026A9.564 9.564 0 0112 6.844c.85.004 1.705.115 2.504.337 1.909-1.296 2.747-1.027 2.747-1.027.546 1.379.202 2.398.1 2.651.64.7 1.028 1.595 1.028 2.688 0 3.848-2.339 4.695-4.566 4.943.359.309.678.92.678 1.855 0 1.338-.012 2.419-.012 2.747 0 .268.18.58.688.482A10.019 10.019 0 0022 12.017C22 6.484 17.522 2 12 2z" />
                </svg>
              )}
              <span>Continue with GitHub</span>
            </button>
          </div>

          <p className="mt-8 text-xs text-slate-500 leading-relaxed">
            By continuing you agree to the{' '}
            <a href={sitePath('/terms')} target="_blank" rel="noopener" className="underline underline-offset-2 hover:text-slate-800">Terms of Service</a>{' '}and{' '}
            <a href={sitePath('/privacy')} target="_blank" rel="noopener" className="underline underline-offset-2 hover:text-slate-800">Privacy Policy</a>.
          </p>
          </>)}

          <p className="mt-3 text-xs text-slate-500">
            Need help?{' '}
            <a href="mailto:support@wipit.dev" className="underline underline-offset-2 hover:text-slate-800">support@wipit.dev</a>
          </p>
        </div>
      </main>

    </div>
  );
};

export default AuthPage;
