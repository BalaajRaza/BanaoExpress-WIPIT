import { useEffect } from 'react';

/**
 * Per-page <title>, description, canonical link and social tags. index.html carries the defaults for crawlers that
 * don't run JavaScript (link previews); this keeps them right as people move around the single-page app.
 */
export const SITE_URL = 'https://wipit.dev';
export const DEFAULT_DESCRIPTION =
  'WIPit turns your PRD into a plan, matches every commit to its task, and keeps the board, timeline and docs up to date. No status meetings.';

export interface PageMeta {
  title: string;
  description?: string;
  /** Path on the marketing site for the canonical link, e.g. "/privacy". Omit for pages that shouldn't be indexed. */
  path?: string;
  /** Keep this page out of search results (sign-in, the workspace, thank-you and error pages). */
  noindex?: boolean;
}

function setMeta(attr: 'name' | 'property', key: string, content: string) {
  let el = document.head.querySelector<HTMLMetaElement>(`meta[${attr}="${key}"]`);
  if (!el) {
    el = document.createElement('meta');
    el.setAttribute(attr, key);
    document.head.appendChild(el);
  }
  el.setAttribute('content', content);
}

function setCanonical(href: string | null) {
  let el = document.head.querySelector<HTMLLinkElement>('link[rel="canonical"]');
  if (!href) { el?.remove(); return; }
  if (!el) {
    el = document.createElement('link');
    el.rel = 'canonical';
    document.head.appendChild(el);
  }
  el.href = href;
}

/** The app site (app.wipit.dev) is never indexed: everything there is behind sign-in. */
const onAppSite = () => typeof window !== 'undefined' && window.location.host.startsWith('app.');

export function applyPageMeta({ title, description = DEFAULT_DESCRIPTION, path, noindex }: PageMeta): void {
  const full = title.includes('WIPit') ? title : `${title} | WIPit`;
  document.title = full;
  setMeta('name', 'description', description);
  setMeta('property', 'og:title', full);
  setMeta('property', 'og:description', description);
  setMeta('name', 'twitter:title', full);
  setMeta('name', 'twitter:description', description);
  const url = path !== undefined && !noindex ? `${SITE_URL}${path}` : null;
  setCanonical(url);
  if (url) setMeta('property', 'og:url', url);
  setMeta('name', 'robots', noindex || onAppSite() ? 'noindex, nofollow' : 'index, follow');
}

export function usePageMeta(meta: PageMeta): void {
  const { title, description, path, noindex } = meta;
  useEffect(() => { applyPageMeta({ title, description, path, noindex }); }, [title, description, path, noindex]);
}
