import { api, ApiError } from './api';
import { session } from './session';
import { LINK_KEY } from './githubAuth';
import { User } from '../types';

/**
 * Sign in with GitHub or Google through Supabase Auth (PKCE). WIPit keeps its own accounts and sessions:
 * Supabase only runs the OAuth round trip, and the WIPit server exchanges the returned code for the person.
 *
 * The code verifier never leaves this tab until the exchange, so a code sent by someone else (or replayed from a
 * log) can't sign anyone in.
 */
export type SocialProvider = 'github' | 'google';

const FLOW_KEY = 'wipit_sb_flow';
const CALLBACK_PATH = '/auth/supabase/callback';

export const supabaseRedirectUri = () => `${window.location.origin}${CALLBACK_PATH}`;
export const isSupabaseCallback = () => window.location.pathname === CALLBACK_PATH;

const PROVIDER_LABEL: Record<SocialProvider, string> = { github: 'GitHub', google: 'Google' };
export const providerLabel = (p: string | undefined) => PROVIDER_LABEL[(p as SocialProvider)] || 'GitHub';

function b64url(bytes: Uint8Array): string {
  let s = '';
  bytes.forEach((b) => { s += String.fromCharCode(b); });
  return btoa(s).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
}

/** Send the browser to GitHub / Google. `connect` adds the account to the signed-in user; otherwise it signs in. */
export async function startSupabase(provider: SocialProvider, connect = false): Promise<void> {
  const verifier = b64url(crypto.getRandomValues(new Uint8Array(48)));
  const challenge = b64url(new Uint8Array(await crypto.subtle.digest('SHA-256', new TextEncoder().encode(verifier))));
  const { url } = await api.supabaseStart({ provider, redirect_uri: supabaseRedirectUri(), code_challenge: challenge, connect });
  sessionStorage.setItem(FLOW_KEY, JSON.stringify({ provider, verifier, connect }));
  window.location.assign(url);
}

export interface SocialResult {
  user: User;
  token: string;
  created: boolean;
  provider: SocialProvider;
  connect: boolean;
  summary: { login?: string; email?: string; commits_credited?: number };
}

let inFlight: Promise<SocialResult> | null = null;

/** Finish the round trip when Supabase sends the person back. Runs once even if React mounts twice. */
export function finishSupabase(): Promise<SocialResult> {
  if (inFlight) return inFlight;
  const query = new URLSearchParams(window.location.search);
  // Supabase reports errors in the query or, on some paths, the fragment.
  const fragment = new URLSearchParams(window.location.hash.replace(/^#/, ''));
  const code = query.get('code');
  const failure = query.get('error_description') || fragment.get('error_description') || query.get('error') || fragment.get('error');
  let flow: { provider: SocialProvider; verifier: string; connect: boolean } | null = null;
  try {
    const raw = sessionStorage.getItem(FLOW_KEY);
    sessionStorage.removeItem(FLOW_KEY);
    flow = raw ? JSON.parse(raw) : null;
  } catch {
    flow = null;
  }
  window.history.replaceState({}, '', '/');
  inFlight = (async () => {
    const label = providerLabel(flow?.provider);
    if (failure) throw new Error(`${label} sign-in didn't finish: ${failure.replace(/\+/g, ' ')}`);
    if (!code || !flow) throw new Error('This sign-in link is no longer valid. Start again.');
    let res;
    try {
      res = await api.supabaseCallback({ provider: flow.provider, code, code_verifier: flow.verifier,
                                         redirect_uri: supabaseRedirectUri(), connect: flow.connect });
    } catch (err) {
      // An account with this email already has a password: keep what was proven so the sign-in page can ask for it.
      if (err instanceof ApiError && err.detail && err.detail.code === 'PASSWORD_REQUIRED') {
        try {
          sessionStorage.setItem(LINK_KEY, JSON.stringify({
            link_token: err.detail.link_token, email: err.detail.email, provider: err.detail.provider || flow.provider }));
        } catch {
          /* without storage the person just retries */
        }
      }
      throw err;
    }
    session.save(res.access_token, res.user);
    return { user: res.user, token: res.access_token, created: res.created, provider: flow.provider,
             connect: flow.connect, summary: res.summary };
  })();
  return inFlight;
}

/** Started when this file first loads (before React renders); see the same pattern in githubAuth.ts. */
export const pendingSupabase: Promise<SocialResult> | null = isSupabaseCallback() ? finishSupabase() : null;
if (pendingSupabase) pendingSupabase.catch(() => undefined);
