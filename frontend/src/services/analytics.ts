/**
 * Analytics, only with the visitor's consent.
 *
 * WIPit uses Cloudflare Web Analytics: no cookies, no cross-site tracking, no personal data. Even so it loads only
 * after someone chooses "Allow analytics" in the cookie banner. The beacon token is public (it ships in the page)
 * and comes from VITE_CF_BEACON_TOKEN at build time; without it nothing loads.
 */
const env = (import.meta as any).env || {};
const BEACON_TOKEN: string = String(env.VITE_CF_BEACON_TOKEN || '').trim();
const CONSENT_KEY = 'wipit_consent';
export const CONSENT_EVENT = 'wipit:consent';

export type Consent = 'all' | 'essential';

export const analyticsConfigured = () => Boolean(BEACON_TOKEN);

export function readConsent(): Consent | null {
  try {
    const v = localStorage.getItem(CONSENT_KEY);
    return v === 'all' || v === 'essential' ? v : null;
  } catch {
    return null;
  }
}

export function saveConsent(choice: Consent): void {
  try { localStorage.setItem(CONSENT_KEY, choice); } catch { /* blocked storage: ask again next visit */ }
  window.dispatchEvent(new Event(CONSENT_EVENT));
  if (choice === 'all') loadAnalytics();
}

/** Reopen the banner (the footer's "Cookie settings" link). */
export function resetConsent(): void {
  try { localStorage.removeItem(CONSENT_KEY); } catch { /* ignore */ }
  window.dispatchEvent(new Event(CONSENT_EVENT));
}

let loaded = false;
export function loadAnalytics(): void {
  if (loaded || !BEACON_TOKEN || readConsent() !== 'all') return;
  loaded = true;
  const s = document.createElement('script');
  s.defer = true;
  s.src = 'https://static.cloudflareinsights.com/beacon.min.js';
  // The beacon reads its settings from this attribute; `spa: true` counts hash and path changes as page views.
  s.setAttribute('data-cf-beacon', JSON.stringify({ token: BEACON_TOKEN, spa: true }));
  document.head.appendChild(s);
}
