/**
 * Display-time cleanup for text that came from documents or a model: LaTeX ($\sum \text{Debits} = 0$) and
 * Markdown bold become plain text with Unicode symbols. Mirrors backend/app/core/text_cleanup.py, which cleans
 * new text on save; this also covers text stored before that existed. Never use it on verbatim quotes.
 */
const SYMBOLS: Record<string, string> = {
  sum: 'Σ', prod: 'Π', times: '×', cdot: '·', div: '÷', leq: '≤', le: '≤', geq: '≥', ge: '≥',
  neq: '≠', ne: '≠', approx: '≈', pm: '±', rightarrow: '→', to: '→', leftarrow: '←',
  Rightarrow: '⇒', infty: '∞', Delta: 'Δ', delta: 'δ', mu: 'μ', sigma: 'σ', alpha: 'α',
  beta: 'β', lambda: 'λ', pi: 'π', theta: 'θ', in: '∈', forall: '∀', exists: '∃',
  ldots: '…', dots: '…', percent: '%',
};
const DAMAGE_FIX: Record<string, string> = { '\t': 't', '\f': 'f', '\r': 'r', '\b': 'b' };
const ESCAPE_DAMAGE = /([\t\f\r\b])(ext|frac|rightarrow|imes|eta)(?=[{ ])/g;
const WRAPPERS = /\\(?:text|mathrm|mathbf|mathit|operatorname|textbf|textit|emph)\s*\{([^{}]*)\}/g;
const FRAC = /\\frac\s*\{([^{}]*)\}\s*\{([^{}]*)\}/g;
const COMMAND = /\\([A-Za-z]+)/g;
const ESCAPED = /\\([%_$&#{}])/g;
const SPACING = /\\[,;:! ]/g;
// "$" opens before a non-space and closes after a non-space not followed by a digit ("costs $5 and $10" is not math).
const MATH = /\$\$([\s\S]+?)\$\$|\$(?=\S)([\s\S]+?)(?<=\S)\$(?!\d)|\\\(([\s\S]+?)\\\)|\\\[([\s\S]+?)\\\]/g;
const BOLD = /(\*\*|__)(?=\S)(.+?)(?<=\S)\1/g;

function cleanMath(expr: string): string {
  for (let i = 0; i < 3; i++) expr = expr.replace(WRAPPERS, '$1');
  expr = expr.replace(FRAC, '$1/$2').replace(SPACING, ' ');
  expr = expr.replace(COMMAND, (_m, name: string) => SYMBOLS[name] ?? name).replace(ESCAPED, '$1');
  expr = expr.replace(/[{}]/g, '');
  return expr.replace(/\^2/g, '²').replace(/\^3/g, '³').replace(/_/g, '');
}

export function plainText(text: string | null | undefined): string {
  if (!text) return text ?? '';
  let t = text.replace(ESCAPE_DAMAGE, (_m, ch: string, rest: string) => '\\' + DAMAGE_FIX[ch] + rest);
  t = t.replace(MATH, (_m, a?: string, b?: string, c?: string, d?: string) => cleanMath(a ?? b ?? c ?? d ?? ''));
  if (t.includes('\\')) {
    t = t.replace(WRAPPERS, '$1');
    t = t.replace(COMMAND, (m, name: string) => SYMBOLS[name] ?? m);
    t = t.replace(ESCAPED, '$1');
  }
  t = t.replace(BOLD, '$2');
  return t.replace(/[ \t]+/g, ' ').trim();
}

/**
 * Markup-free view of a verbatim document quote: list markers, heading hashes, **bold** and `code` marks are
 * removed and line breaks become spaces. The words are untouched (quotes must stay exact).
 */
export function stripMarkdown(text: string | null | undefined): string {
  if (!text) return text ?? '';
  return text
    .replace(/^[ \t]*(?:[-*+•]|\d+[.)]|#{1,6})[ \t]+/gm, '')
    .replace(/(\*\*|__|`)/g, '')
    .replace(/\s*\n\s*/g, ' ')
    .trim();
}
