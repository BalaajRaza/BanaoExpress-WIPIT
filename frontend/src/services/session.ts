import { User } from '../types';
import { marketingOrigin, sharedCookieDomain } from './sites';

/**
 * Where the signed-in session lives.
 *
 *   app.wipit.dev   the token is in a host-only `__Host-` cookie: every app tab shares it, but no other host (not
 *                   even wipit.dev) can read it or plant one. No expiry date: it ends when the browser closes, and
 *                   the token itself expires after 7 days.
 *   wipit.dev       never holds the token. A second cookie on the parent domain carries only the name, email and
 *                   avatar, so the landing page can show who is signed in. It is also the shared "signed in" flag:
 *                   signing out on wipit.dev removes it, and the app treats a token without it as signed out.
 *   anything else   (localhost, previews) the tab's sessionStorage: it survives a refresh, ends when the tab closes.
 *
 * The API reads the token only from the Authorization header, never from a cookie, so neither cookie can be used for
 * cross-site request forgery.
 */
const TOKEN_KEY = 'wipit_token';
const USER_KEY = 'wipit_user';
const WHO_KEY = 'wipit_who';
const APP_TOKEN_COOKIE = '__Host-wipit_token';

/** On wipit.dev or app.wipit.dev (the two-site setup), as opposed to a single-site install. */
const twoSites = Boolean(sharedCookieDomain);
/** On app.wipit.dev, the only host that keeps the token. */
const onAppSite = twoSites && Boolean(marketingOrigin);

/** What the landing page and site pages show for the signed-in person. */
export interface SignedInPerson {
  name: string;
  email?: string;
  github_avatar?: string | null;
}

function store(): Storage | null {
  try {
    return typeof window !== 'undefined' ? window.sessionStorage : null;
  } catch {
    return null;
  }
}

function readCookie(name: string): string | null {
  if (typeof document === 'undefined') return null;
  const hit = document.cookie.split('; ').find((c) => c.startsWith(`${name}=`));
  if (!hit) return null;
  try {
    return decodeURIComponent(hit.slice(name.length + 1));
  } catch {
    return null;
  }
}

/** `shared`: on the parent domain (both sites); otherwise host-only with the `__Host-` rules. */
function writeCookie(name: string, value: string | null, shared: boolean): void {
  if (typeof document === 'undefined' || !twoSites) return;
  const scope = shared ? `; Domain=${sharedCookieDomain}` : '';
  const base = `${scope}; Path=/; Secure; SameSite=Lax`;
  document.cookie = value === null ? `${name}=${base}; Max-Age=0` : `${name}=${encodeURIComponent(value)}${base}`;
}

const whoOf = (user: User): SignedInPerson => ({ name: user.name, email: user.email, github_avatar: user.github_avatar ?? null });

function readWho(): SignedInPerson | null {
  try {
    const raw = readCookie(WHO_KEY);
    const who = raw ? (JSON.parse(raw) as SignedInPerson) : null;
    return who?.name ? who : null;
  } catch {
    return null;
  }
}

// Earlier versions kept the session in localStorage, which skipped sign-in forever. Drop it once.
try {
  if (typeof window !== 'undefined') {
    window.localStorage.removeItem(TOKEN_KEY);
    window.localStorage.removeItem(USER_KEY);
  }
} catch {
  /* storage unavailable */
}

// Move older sessions to where the token lives now: a tab signed in before cookies (sessionStorage), or the
// short-lived release that kept the token on the parent domain. Off the app site, the token is simply dropped.
try {
  if (twoSites) {
    const legacy = readCookie(TOKEN_KEY) || store()?.getItem(TOKEN_KEY) || null;
    writeCookie(TOKEN_KEY, null, true);
    store()?.removeItem(TOKEN_KEY);
    if (legacy && onAppSite && !readCookie(APP_TOKEN_COOKIE)) {
      writeCookie(APP_TOKEN_COOKIE, legacy, false);
      if (!readWho()) {
        const raw = store()?.getItem(USER_KEY);
        if (raw) writeCookie(WHO_KEY, JSON.stringify(whoOf(JSON.parse(raw) as User)), true);
      }
    }
  }
} catch {
  /* storage unavailable */
}

export const session = {
  token(): string | null {
    if (twoSites) {
      if (!onAppSite) return null;
      const token = readCookie(APP_TOKEN_COOKIE);
      if (token && !readWho()) {
        // Signed out on wipit.dev (or the browser dropped the shared cookie): this token is no longer wanted.
        writeCookie(APP_TOKEN_COOKIE, null, false);
        return null;
      }
      return token;
    }
    try {
      return store()?.getItem(TOKEN_KEY) ?? null;
    } catch {
      return null;
    }
  },
  /** The full user, cached by this site after the server confirmed it. */
  user(): User | null {
    if (!session.token()) return null;
    try {
      const raw = store()?.getItem(USER_KEY);
      return raw ? (JSON.parse(raw) as User) : null;
    } catch {
      return null;
    }
  },
  /** Who is signed in, for the landing page and site pages: available on both sites at once. */
  who(): SignedInPerson | null {
    if (twoSites) return readWho();
    const user = session.user();
    return user ? whoOf(user) : null;
  },
  save(token: string, user: User): void {
    if (twoSites) {
      writeCookie(APP_TOKEN_COOKIE, token, false);
    } else {
      try {
        store()?.setItem(TOKEN_KEY, token);
      } catch {
        /* storage unavailable: the session lasts until reload */
      }
    }
    session.saveUser(user);
  },
  saveUser(user: User): void {
    writeCookie(WHO_KEY, JSON.stringify(whoOf(user)), true);
    try {
      store()?.setItem(USER_KEY, JSON.stringify(user));
    } catch {
      /* ignore */
    }
  },
  /** Signs out of both sites: the shared cookie goes everywhere, the token wherever this site can reach it. */
  clear(): void {
    writeCookie(WHO_KEY, null, true);
    writeCookie(APP_TOKEN_COOKIE, null, false);
    try {
      store()?.removeItem(TOKEN_KEY);
      store()?.removeItem(USER_KEY);
    } catch {
      /* ignore */
    }
  },
};
