import React from 'react';
import ReactDOM from 'react-dom/client';
import { BrowserRouter } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import App from './App';
import { PrivacyPage, TermsPage } from './components/Site/LegalPages';
import { ContactPage } from './components/Site/ContactPage';
import { NotFoundPage, ThanksPage } from './components/Site/StatusPages';
import { CookieBanner } from './components/Site/CookieBanner';
import '@fontsource-variable/schibsted-grotesk';
import '@fontsource-variable/jetbrains-mono';
import './index.css';

export const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      refetchOnWindowFocus: false,
      staleTime: 5000,
    },
  },
});

// Real paths: the site's own pages, the sign-in callbacks (handled inside App), and everything else is a 404.
// The app's views live in the hash on "/" (see App.tsx). public/_redirects lists the same paths for Cloudflare.
const SITE_PAGES: Record<string, React.FC> = {
  '/privacy': PrivacyPage, '/terms': TermsPage, '/contact': ContactPage, '/thanks': ThanksPage,
};
const APP_PATHS = new Set(['/', '/index.html', '/auth/github/callback', '/auth/supabase/callback']);
const path = window.location.pathname.replace(/\/+$/, '') || '/';
const Page: React.FC = SITE_PAGES[path] || (APP_PATHS.has(path) ? App : NotFoundPage);
// The site's own pages keep the marketing palette; the app (and its landing page, see LandingPage) wear the app's.
if (Page !== App) document.documentElement.classList.add('site-classic');

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <Page />
        <CookieBanner />
      </BrowserRouter>
    </QueryClientProvider>
  </React.StrictMode>
);
