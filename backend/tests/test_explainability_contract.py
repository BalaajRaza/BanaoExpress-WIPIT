"""
Explainability contract (improve02 §4.1.3 rule 2, §11.5): explainability UI must never invent numbers.

F7 was `item.stage1_score || ... || 0.75`: a missing score silently rendered as a confident 75%.
This test fails if a numeric fallback (`|| 0.x`, `?? 0.x`, `|| 1`) appears in explainability components.
"""
import re
from pathlib import Path

FRONTEND = Path(__file__).resolve().parents[2] / "frontend" / "src" / "components"
CHECKED = [
    *sorted((FRONTEND / "Explain").glob("*.tsx")),
    *sorted((FRONTEND / "Requirements").glob("*.tsx")),
    FRONTEND / "TaskDetail" / "AuditTrail.tsx",
    FRONTEND / "HITL" / "ReviewQueue.tsx",
]
NUMERIC_FALLBACK = re.compile(r"(\|\||\?\?)\s*(0?\.\d+|1(\.0+)?)\b(?!\s*[*/+-])")
# Display-only fallbacks that are not scores (e.g. counters) can be allow-listed here with a reason.
ALLOWED = {
    "(cal.sample_size ?? 0)",       # a missing count is zero, not an invented score
    "(cal.agreement_rate ?? 0)",    # only used in a >= 0.9 comparison: missing never passes the bar
    "(decision.calibration.sample_size ?? 0)",
    "(decision.calibration!.agreement_rate ?? 0)",
    "(coverage.percent ?? 0)",
}


def test_explainability_components_exist():
    assert all(p.exists() for p in CHECKED), [str(p) for p in CHECKED if not p.exists()]


def test_no_numeric_fallbacks_in_explainability_ui():
    offenders = []
    for path in CHECKED:
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            for m in NUMERIC_FALLBACK.finditer(line):
                context = line[max(0, m.start() - 45):m.end() + 1]
                if any(allowed in context for allowed in ALLOWED):
                    continue
                offenders.append(f"{path.name}:{n}: {line.strip()}")
    assert not offenders, "Numeric fallbacks invent values in explainability UI:\n" + "\n".join(offenders)
