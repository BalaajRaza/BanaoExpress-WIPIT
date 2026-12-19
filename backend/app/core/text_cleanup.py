"""
Readable text for things WIPIT writes (requirement statements, task titles, criteria).

Documents often contain LaTeX ($\\sum \\text{Debits} = 0$) and Markdown emphasis. Models copy it, and JSON
escaping damages it further ("\\text" arrives as a TAB followed by "ext"). This converts it to plain text with
Unicode symbols. It is NEVER applied to quotes: quote verification must compare against the original document.
Keep in sync with frontend/src/utils/plainText.ts.
"""
import re

# JSON escape damage: "\t" "\f" "\r" "\b" swallowed the backslash and first letter of a LaTeX command.
# Only repaired when followed by "{" or a space, so ordinary tabs in text are left alone.
_ESCAPE_DAMAGE = re.compile(r"([\t\f\r\b])(ext|frac|rightarrow|imes|eta)(?=[{ ])")
_DAMAGE_FIX = {"\t": "t", "\f": "f", "\r": "r", "\b": "b"}

_SYMBOLS = {
    "sum": "Σ", "prod": "Π", "times": "×", "cdot": "·", "div": "÷", "leq": "≤", "le": "≤", "geq": "≥", "ge": "≥",
    "neq": "≠", "ne": "≠", "approx": "≈", "pm": "±", "rightarrow": "→", "to": "→", "leftarrow": "←",
    "Rightarrow": "⇒", "infty": "∞", "Delta": "Δ", "delta": "δ", "mu": "μ", "sigma": "σ", "alpha": "α",
    "beta": "β", "lambda": "λ", "pi": "π", "theta": "θ", "in": "∈", "forall": "∀", "exists": "∃",
    "ldots": "…", "dots": "…", "percent": "%",
}
_WRAPPERS = re.compile(r"\\(?:text|mathrm|mathbf|mathit|operatorname|textbf|textit|emph)\s*\{([^{}]*)\}")
_FRAC = re.compile(r"\\frac\s*\{([^{}]*)\}\s*\{([^{}]*)\}")
_COMMAND = re.compile(r"\\([A-Za-z]+)")
_ESCAPED = re.compile(r"\\([%_$&#{}])")
_SPACING = re.compile(r"\\[,;:! ]")
# Pandoc's rule: "$" opens before a non-space and closes after a non-space that is not followed by a digit,
# so "costs $5 and $10" is not treated as math.
_MATH_DELIMS = re.compile(
    r"\$\$(.+?)\$\$|\$(?=\S)(.+?)(?<=\S)\$(?!\d)|\\\((.+?)\\\)|\\\[(.+?)\\\]", re.DOTALL)
_BOLD = re.compile(r"(\*\*|__)(?=\S)(.+?)(?<=\S)\1")


def _clean_math(expr: str) -> str:
    for _ in range(3):  # nested \text{\textbf{x}}
        expr = _WRAPPERS.sub(r"\1", expr)
    expr = _FRAC.sub(r"\1/\2", expr)
    expr = _SPACING.sub(" ", expr)
    expr = _COMMAND.sub(lambda m: _SYMBOLS.get(m.group(1), m.group(1)), expr)
    expr = _ESCAPED.sub(r"\1", expr)
    expr = expr.replace("{", "").replace("}", "")
    return expr.replace("^2", "²").replace("^3", "³").replace("_", "")


def plain_text(text: str) -> str:
    if not text:
        return text
    text = _ESCAPE_DAMAGE.sub(lambda m: "\\" + _DAMAGE_FIX[m.group(1)] + m.group(2), text)
    text = _MATH_DELIMS.sub(lambda m: _clean_math(next(g for g in m.groups() if g is not None)), text)
    if "\\" in text:  # stray commands outside $...$; unknown ones (C:\Users) are kept as written
        text = _WRAPPERS.sub(r"\1", text)
        text = _COMMAND.sub(lambda m: _SYMBOLS.get(m.group(1), m.group(0)), text)
        text = _ESCAPED.sub(r"\1", text)
    text = _BOLD.sub(r"\2", text)
    return re.sub(r"[ \t]+", " ", text).strip()
