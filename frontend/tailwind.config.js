import animate from 'tailwindcss-animate';

/**
 * Colours that the app and the marketing site share by name (slate, purple/violet) read CSS variables, so the
 * app can wear its own palette (index.css :root) while the landing and legal pages keep theirs (html.site-classic).
 */
const scale = (name) =>
  Object.fromEntries(
    [50, 100, 200, 300, 400, 500, 600, 700, 800, 900, 950].map((step) => [
      step,
      `rgb(var(--${name}-${step}) / <alpha-value>)`,
    ]),
  );

/** @type {import('tailwindcss').Config} */
export default {
  content: [
    "./index.html",
    "./src/**/*.{js,ts,jsx,tsx}",
  ],
  darkMode: 'class',
  theme: {
    extend: {
      fontFamily: {
        sans: ['var(--font-sans)', 'system-ui', '-apple-system', '"Segoe UI"', 'Roboto', 'sans-serif'],
        display: ['var(--font-display)', 'system-ui', 'sans-serif'],
        mono: ['var(--font-mono)', 'ui-monospace', 'SFMono-Regular', 'Menlo', 'Consolas', 'monospace'],
        // Landing page only (self-hosted via @fontsource-variable, imported in components/Landing).
        brico: ['"Bricolage Grotesque Variable"', '"Bricolage Grotesque"', 'system-ui', 'sans-serif'],
        dm: ['"DM Sans Variable"', '"DM Sans"', 'system-ui', 'sans-serif'],
        jet: ['"JetBrains Mono Variable"', '"JetBrains Mono"', 'ui-monospace', 'monospace'],
      },
      borderRadius: {
        DEFAULT: '4px',
        md: '6px',
        lg: '8px',
        xl: '10px',
        '2xl': '12px',
        '3xl': '16px',
      },
      colors: {
        slate: scale('slate'),
        purple: scale('violet'),
        violet: scale('violet'),
        // The app's own world (Swiss grid). Stage hues mark where an artifact sits in the PRD -> plan chain.
        ink: '#111114',
        paper: '#FAFAF8',
        rule: '#E4E4E0',
        stage: {
          doc: '#111114',
          req: '#6D4AFF',
          phase: '#FF5A1F',
          'phase-text': '#C2410C',
          feat: '#1F5EFF',
          task: '#00A36C',
          'task-text': '#007A51',
        },
        alert: '#E0341C',
      },
      boxShadow: {
        '2xs': '0 1px 0 0 rgb(17 17 20 / 0.04)',
        'xs': '0 1px 2px 0 rgb(17 17 20 / 0.06)',
        'card': '0 1px 2px 0 rgb(17 17 20 / 0.06)',
        'card-hover': '0 8px 20px -10px rgb(17 17 20 / 0.18)',
        'elevated': '0 18px 40px -16px rgb(17 17 20 / 0.28)',
        'pop': '0 22px 48px -18px rgb(17 17 20 / 0.32), 0 2px 6px -2px rgb(17 17 20 / 0.08)',
        'purple-sm': '0 2px 8px -2px rgb(109 74 255 / 0.35)',
        'purple-md': '0 8px 22px -8px rgb(109 74 255 / 0.45)',
      },
      transitionTimingFunction: {
        out: 'cubic-bezier(0.16, 1, 0.3, 1)',
      },
      keyframes: {
        'flip-in': {
          '0%': { transform: 'perspective(400px) rotateX(-90deg)', opacity: '0' },
          '60%': { transform: 'perspective(400px) rotateX(12deg)', opacity: '1' },
          '100%': { transform: 'perspective(400px) rotateX(0)', opacity: '1' },
        },
        'draw': {
          from: { strokeDashoffset: 'var(--len, 400)' },
          to: { strokeDashoffset: '0' },
        },
        'rise': {
          from: { opacity: '0', transform: 'translateY(6px)' },
          to: { opacity: '1', transform: 'translateY(0)' },
        },
        'grow-y': {
          from: { transform: 'scaleY(0)' },
          to: { transform: 'scaleY(1)' },
        },
        'shimmer': {
          from: { backgroundPosition: '200% 0' },
          to: { backgroundPosition: '-200% 0' },
        },
      },
      animation: {
        'flip-in': 'flip-in 420ms cubic-bezier(0.16, 1, 0.3, 1) both',
        'draw': 'draw 520ms cubic-bezier(0.16, 1, 0.3, 1) both',
        'rise': 'rise 240ms cubic-bezier(0.16, 1, 0.3, 1) both',
        'shimmer': 'shimmer 1.6s linear infinite',
        'grow-y': 'grow-y 420ms cubic-bezier(0.16, 1, 0.3, 1) both',
      },
    },
  },
  plugins: [animate],
}
