import { api, ApiError } from './api';
import { session } from './session';
import { User } from '../types';

const STATE_KEY = 'wipit_gh_state';
export const LINK_KEY = 'wipit_gh_link';
const CALLBACK_PATH = '/auth/github/callback';

export const githubRedirectUri = () => `${window.location.origin}${CALLBACK_PATH}`;

export function isGithubCallback(): boolean {
  return window.location.pathname === CALLBACK_PATH;
}

/** Send the browser to GitHub. `connect` links the signed-in user's account; otherwise it signs in. */
export async function startGithub(connect: boolean): Promise<void> {
  const { url, state } = await api.githubStart(githubRedirectUri(), connect);
  try {
    sessionStorage.setItem(STATE_KEY, state);
  } catch {
    /* without storage the state check below fails closed */
  }
  window.location.assign(url);
}

export interface GithubResult {
  user: User;
  token: string;
  created: boolean;
  summary: { login?: string; emails_added?: string[]; emails_taken?: string[]; commits_credited?: number };
}

let inFlight: Promise<GithubResult> | null = null;

/**
 * Finish the round trip when GitHub sends the person back to /auth/github/callback. Verifies the state we sent
 * matches (so a link crafted by someone else can't complete our session), then cleans the URL.
 * Runs once even if React mounts twice.
 */
export function finishGithub(): Promise<GithubResult> {
  if (inFlight) return inFlight;
  const params = new URLSearchParams(window.location.search);
  const code = params.get('code');
  const state = params.get('state');
  const denied = params.get('error');
  let saved: string | null = null;
  try {
    saved = sessionStorage.getItem(STATE_KEY);
    sessionStorage.removeItem(STATE_KEY);
  } catch {
    saved = null;
  }
  window.history.replaceState({}, '', '/');
  inFlight = (async () => {
    if (denied) throw new Error('GitHub sign-in was cancelled.');
    if (!code || !state || !saved || saved !== state) throw new Error('This GitHub sign-in link is no longer valid. Start again.');
    let res;
    try {
      res = await api.githubCallback({ code, state, redirect_uri: githubRedirectUri() });
    } catch (err) {
      // An account with this email already has a password: keep what GitHub proved so the sign-in page can ask for it.
      if (err instanceof ApiError && err.detail && err.detail.code === 'PASSWORD_REQUIRED') {
        try {
          sessionStorage.setItem(LINK_KEY, JSON.stringify({ link_token: err.detail.link_token, email: err.detail.email }));
        } catch {
          /* without storage the person just retries */
        }
      }
      throw err;
    }
    session.save(res.access_token, res.user);
    return { user: res.user, token: res.access_token, created: res.created, summary: res.summary };
  })();
  return inFlight;
}

/**
 * Started once, when this file first loads, i.e. before React renders. React StrictMode runs effects twice in
 * development, and finishGithub() cleans the URL straight away, so a second run could no longer tell that this
 * page was a GitHub return. Everything awaits this one promise instead.
 */
export const pendingGithub: Promise<GithubResult> | null = isGithubCallback() ? finishGithub() : null;
if (pendingGithub) pendingGithub.catch(() => undefined);
