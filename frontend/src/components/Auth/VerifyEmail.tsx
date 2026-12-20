import React, { useEffect, useRef, useState } from 'react';
import { AlertCircle, ArrowLeft, Loader2, MailCheck } from 'lucide-react';
import { api } from '../../services/api';
import { AuthResponse } from '../../types';

const RESEND_SECONDS = 60;

interface Props {
  email: string;
  /** What the server said when it sent the code (or why it couldn't). */
  notice?: string;
  /** The password typed on the form; it's saved only once the code is confirmed. */
  password: string;
  onVerified: (res: AuthResponse) => void;
  onBack: () => void;
}

/** Enter the 6-digit code emailed at sign-up. */
export const VerifyEmail: React.FC<Props> = ({ email, password, notice, onVerified, onBack }) => {
  const [code, setCode] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [info, setInfo] = useState<string | null>(notice || null);
  const [wait, setWait] = useState(RESEND_SECONDS);
  const input = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (wait <= 0) return;
    const t = setTimeout(() => setWait((w) => w - 1), 1000);
    return () => clearTimeout(t);
  }, [wait]);

  const submit = async (value: string) => {
    if (value.length !== 6 || busy) return;
    setBusy(true);
    setError(null);
    try {
      onVerified(await api.verifyEmail(email, value, password));
    } catch (err: any) {
      setError(err.message || "That code didn't work.");
      setCode('');
      input.current?.focus();
    } finally {
      setBusy(false);
    }
  };

  const resend = async () => {
    setError(null);
    try {
      const res = await api.resendCode(email);
      setInfo(res.message);
      setWait(RESEND_SECONDS);
    } catch (err: any) {
      const retry = err?.detail?.retry_after;
      if (typeof retry === 'number') setWait(retry);
      setError(err.message || "Couldn't send a new code.");
    }
  };

  return (
    <div className="mt-8">
      <div className="flex items-center gap-3">
        <span className="inline-flex size-10 items-center justify-center rounded-full bg-purple-50 text-purple-700">
          <MailCheck className="w-5 h-5" />
        </span>
        <div>
          <h2 className="font-display text-xl font-semibold text-slate-900">Check your email</h2>
          <p className="text-sm text-slate-600">We sent a 6-digit code to <strong className="text-slate-900">{email}</strong>.</p>
        </div>
      </div>

      {info && !error && <p className="mt-4 text-sm text-slate-600">{info}</p>}
      {error && (
        <div role="alert" className="mt-4 p-3 bg-rose-50 border border-rose-200 rounded-lg flex items-start gap-2.5 text-rose-800 text-sm">
          <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" />
          <div className="flex-1">{error}</div>
        </div>
      )}

      <form className="mt-6 flex flex-col gap-4" onSubmit={(e) => { e.preventDefault(); submit(code); }}>
        <div>
          <label htmlFor="verify-code" className="block text-sm font-medium text-slate-700 mb-1.5">Verification code</label>
          <input
            id="verify-code"
            ref={input}
            autoFocus
            inputMode="numeric"
            autoComplete="one-time-code"
            pattern="[0-9]{6}"
            maxLength={6}
            value={code}
            onChange={(e) => {
              const digits = e.target.value.replace(/\D/g, '').slice(0, 6);
              setCode(digits);
              if (digits.length === 6) submit(digits);
            }}
            placeholder="000000"
            className="w-full px-3.5 py-3 bg-white border border-slate-300 rounded-lg text-center text-2xl font-semibold tracking-[0.5em] text-slate-900 placeholder-slate-300 focus:outline-none focus:border-purple-600 focus:ring-2 focus:ring-purple-600/20"
          />
        </div>
        <button type="submit" disabled={busy || code.length !== 6}
          className="w-full py-2.5 px-4 bg-purple-600 hover:bg-purple-700 disabled:opacity-60 text-white text-sm font-medium rounded-lg flex items-center justify-center gap-2">
          {busy && <Loader2 className="w-4 h-4 animate-spin" />} Confirm email
        </button>
      </form>

      <div className="mt-5 flex items-center justify-between text-sm">
        <button type="button" onClick={onBack} className="inline-flex items-center gap-1.5 text-slate-500 hover:text-slate-900">
          <ArrowLeft className="w-4 h-4" />Use a different email
        </button>
        <button type="button" onClick={resend} disabled={wait > 0}
          className="font-medium text-purple-700 hover:text-purple-800 disabled:text-slate-400">
          {wait > 0 ? `Send a new code in ${wait}s` : 'Send a new code'}
        </button>
      </div>
      <p className="mt-6 text-xs text-slate-500">The code expires in 15 minutes. Check your spam folder if it doesn't arrive.</p>
    </div>
  );
};
