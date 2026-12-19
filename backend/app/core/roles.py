"""
The one list of team roles, used by users, project members, onboarding rosters and planned tasks.

It used to differ between places (users allowed 5 roles, project members and tasks 7), so a person given the
QA role during onboarding made every user listing fail validation and the Team page came up empty.
"""
from typing import Optional

ROLES = ("PM", "FRONTEND", "BACKEND", "FULLSTACK", "DEVOPS", "QA", "DESIGN")
ROLE_PATTERN = "^(" + "|".join(ROLES) + ")$"
DEFAULT_ROLE = "FULLSTACK"


def normalize_role(raw: Optional[str], default: str = DEFAULT_ROLE) -> str:
    """Map free-form role text ("Backend Engineer", "sre", "Quality assurance") to one of ROLES."""
    if not raw or not str(raw).strip():
        return default
    cleaned = str(raw).strip().upper()
    if cleaned in ROLES:
        return cleaned
    if "FULL" in cleaned:
        return "FULLSTACK"
    if "FRONT" in cleaned or cleaned in ("UI", "WEB"):
        return "FRONTEND"
    if "BACK" in cleaned or "API" in cleaned:
        return "BACKEND"
    if any(k in cleaned for k in ("DEVOPS", "SRE", "INFRA", "PLATFORM", "OPS")):
        return "DEVOPS"
    if any(k in cleaned for k in ("QA", "QUALITY", "TEST")):
        return "QA"
    if any(k in cleaned for k in ("DESIGN", "UX")):
        return "DESIGN"
    if any(k in cleaned for k in ("PRODUCT", "PROJECT", "MANAGER", "PM", "OWNER", "LEAD")):
        return "PM"
    return default
