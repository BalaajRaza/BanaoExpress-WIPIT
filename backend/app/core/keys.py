"""Human-friendly keys: project "PAY", tasks "PAY-12" (improve02 §6.2.4; used by WP7's task-key signal)."""
import re


def project_key_from_name(name: str) -> str:
    words = re.findall(r"[A-Za-z0-9]+", name or "")
    if not words:
        return "WIP"
    key = "".join(w[0] for w in words[:4]).upper() if len(words) > 1 else words[0][:4].upper()
    return key if len(key) >= 2 else (words[0][:3].upper() or "WIP")


TASK_KEY_RE = re.compile(r"\b([A-Z][A-Z0-9]{1,9})-(\d{1,6})\b")
