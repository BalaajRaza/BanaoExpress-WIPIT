"""
API key lookup (improve02 §4.2.4).

Keys come ONLY from environment variables, the gitignored repo-root `.env`, or the gitignored `data/secrets.toml`
(`NAME = "value"` at top level or under a [secrets] table). They are never stored in the database,
never written to wipit.toml, never logged and never returned by any API.
"""
import os
import sys
from pathlib import Path
from typing import Optional

if sys.version_info >= (3, 11):
    import tomllib
else:  # pragma: no cover
    import tomli as tomllib  # type: ignore


def _secrets_file(path: str) -> Path:
    p = Path(path)
    if not p.is_absolute():
        p = (Path(__file__).resolve().parents[4] / p).resolve()
    return p


def _dotenv_value(name: str) -> Optional[str]:
    """Read NAME from the repository's gitignored .env file (KEY=VALUE lines; quotes and comments allowed)."""
    file = Path(__file__).resolve().parents[4] / ".env"
    if not file.is_file():
        return None
    try:
        for raw in file.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            if key.strip().removeprefix("export ").strip() != name:
                continue
            value = value.strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
                value = value[1:-1]
            elif " #" in value:
                value = value.split(" #", 1)[0].strip()
            return value or None
    except OSError:
        return None
    return None


def get_secret(name: Optional[str], secrets_path: str = "./data/secrets.toml") -> Optional[str]:
    if not name:
        return None
    value = os.environ.get(name)
    if value:
        return value.strip()
    value = _dotenv_value(name)
    if value:
        return value.strip()
    file = _secrets_file(secrets_path)
    if file.is_file():
        try:
            with open(file, "rb") as f:
                data = tomllib.load(f)
        except (OSError, ValueError):
            return None
        value = data.get(name) or (data.get("secrets") or {}).get(name)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def is_configured(name: Optional[str], secrets_path: str = "./data/secrets.toml") -> bool:
    return get_secret(name, secrets_path) is not None
