import { forwardRef, useEffect, useImperativeHandle, useRef } from 'react';

/** Cloudflare Turnstile: the "are you human" check on sign-up. The server verifies the token it produces. */

declare global {
  interface Window {
    turnstile?: {
      render: (el: HTMLElement, opts: Record<string, unknown>) => string;
      reset: (id?: string) => void;
      remove: (id?: string) => void;
    };
  }
}

const SCRIPT_SRC = 'https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit';
let scriptPromise: Promise<void> | null = null;

function loadScript(): Promise<void> {
  if (window.turnstile) return Promise.resolve();
  if (!scriptPromise) {
    scriptPromise = new Promise((resolve, reject) => {
      const el = document.createElement('script');
      el.src = SCRIPT_SRC;
      el.async = true;
      el.defer = true;
      el.onload = () => resolve();
      el.onerror = () => {
        scriptPromise = null;
        reject(new Error('The human check could not load. Check your connection or turn off content blockers for this page.'));
      };
      document.head.appendChild(el);
    });
  }
  return scriptPromise;
}

export interface TurnstileHandle {
  /** Tokens work once: get a fresh one after every submit. */
  reset: () => void;
}

interface Props {
  siteKey: string;
  onToken: (token: string | null) => void;
  onError?: (message: string) => void;
}

export const Turnstile = forwardRef<TurnstileHandle, Props>(({ siteKey, onToken, onError }, ref) => {
  const box = useRef<HTMLDivElement>(null);
  const widget = useRef<string | null>(null);
  const handlers = useRef({ onToken, onError });
  handlers.current = { onToken, onError };

  useImperativeHandle(ref, () => ({
    reset: () => {
      handlers.current.onToken(null);
      if (widget.current && window.turnstile) window.turnstile.reset(widget.current);
    },
  }));

  useEffect(() => {
    let cancelled = false;
    loadScript()
      .then(() => {
        if (cancelled || !box.current || !window.turnstile) return;
        widget.current = window.turnstile.render(box.current, {
          sitekey: siteKey,
          // Always show the "Verify you are human" box, stretched to the form's width. Whether a click is needed
          // is set per widget in Cloudflare (Managed mode asks for one when it isn't sure).
          appearance: 'always',
          size: 'flexible',
          theme: 'light',
          callback: (token: string) => handlers.current.onToken(token),
          'expired-callback': () => handlers.current.onToken(null),
          'error-callback': () => {
            handlers.current.onToken(null);
            handlers.current.onError?.('The human check failed. Reload the page and try again.');
          },
        });
      })
      .catch((e: Error) => handlers.current.onError?.(e.message));
    return () => {
      cancelled = true;
      if (widget.current && window.turnstile) window.turnstile.remove(widget.current);
      widget.current = null;
    };
  }, [siteKey]);

  // Reserve the widget's height (65 px) so the form doesn't jump when it loads.
  return <div ref={box} className="min-h-[65px] w-full" />;
});
Turnstile.displayName = 'Turnstile';
