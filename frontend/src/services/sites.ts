/**
 * Which site this build is serving.
 *
 *   wipit.dev        marketing site: the landing page only. Sign-in, sign-up and the workspace live on the app site.
 *   app.wipit.dev    the app: always sign-in first, never the landing page.
 *   anything else    (localhost, *.pages.dev previews) one site that does both, as on a laptop install.
 *
 * Sessions are kept per site (sessionStorage), so a person signs in on the app site only. Override the pair with
 * VITE_MARKETING_ORIGIN / VITE_APP_ORIGIN for another domain.
 */
const env = (import.meta as any).env || {};
const MARKETING = String(env.VITE_MARKETING_ORIGIN || 'https://wipit.dev').replace(/\/$/, '');
const APP = String(env.VITE_APP_ORIGIN || 'https://app.wipit.dev').replace(/\/$/, '');

function host(origin: string): string {
  try {
    return new URL(origin).host;
  } catch {
    return '';
  }
}

const here = typeof window !== 'undefined' ? window.location.host : '';

/** On the marketing site: where the app lives (sign-in links go there). Null when this site is the app too. */
export const appOrigin: string | null = here === host(MARKETING) || here === `www.${host(MARKETING)}` ? APP : null;

/** On the app site: where the landing page lives ("Back to home" goes there). Null when this site has it too. */
export const marketingOrigin: string | null = here === host(APP) ? MARKETING : null;

/**
 * On wipit.dev and app.wipit.dev: the parent domain both share ("wipit.dev"), where the sign-in cookie lives so one
 * sign-in covers both sites and every tab. Null on a single-site install (localhost, previews), which keeps the
 * session in the tab's sessionStorage.
 */
export const sharedCookieDomain: string | null = (() => {
  if (!appOrigin && !marketingOrigin) return null;
  const parent = host(MARKETING).split(':')[0];
  const app = host(APP).split(':')[0];
  return parent && app.endsWith(`.${parent}`) ? parent : null;
})();
