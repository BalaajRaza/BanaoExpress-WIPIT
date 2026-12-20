import os
import stat
from pathlib import Path
from typing import Optional
from app.config import get_settings
from app.core.security import get_token_file_path


def generate_hook_script(backend_url: str, token_path: Optional[str] = None) -> str:
    """Generate shell script content for .git/hooks/post-commit."""
    if not token_path:
        token_path = str(get_token_file_path()).replace("\\", "/")
    else:
        token_path = str(Path(token_path).resolve()).replace("\\", "/")

    return f"""#!/bin/sh
# WIPIT Autonomous Git Observer Hook Version: 2
# Generated automatically by WIPIT

COMMIT_SHA=$(git rev-parse HEAD)
REPO_PATH=$(git rev-parse --show-toplevel)
AUTHOR_EMAIL=$(git log -1 --format='%ae' HEAD)
BRANCH=$(git rev-parse --abbrev-ref HEAD)

TOKEN_FILE="{token_path}"
TOKEN=""
if [ -f "$TOKEN_FILE" ]; then
    TOKEN=$(cat "$TOKEN_FILE" 2>/dev/null)
fi

# Non-blocking async background call to WIPIT daemon
curl -s -X POST "{backend_url}/api/v1/hooks/commit" \\
     -H "Content-Type: application/json" \\
     -H "X-WIPIT-Token: $TOKEN" \\
     -d "{{\\"commit_sha\\": \\"$COMMIT_SHA\\", \\"repo_path\\": \\"$REPO_PATH\\", \\"author_email\\": \\"$AUTHOR_EMAIL\\", \\"branch\\": \\"$BRANCH\\"}}" \\
     >/dev/null 2>&1 &
"""


def install_git_hook(repo_path: str) -> str:
    """Install post-commit hook in target repository."""
    repo = Path(repo_path).resolve()
    git_dir = repo / ".git"

    if not git_dir.is_dir():
        raise ValueError(f"Directory is not a git repository (missing .git folder): {repo}")

    hooks_dir = git_dir / "hooks"
    hooks_dir.mkdir(parents=True, exist_ok=True)

    hook_file = hooks_dir / "post-commit"

    settings = get_settings()
    backend_url = f"http://{settings.general.host}:{settings.general.port}"
    script_content = generate_hook_script(backend_url)

    hook_file.write_text(script_content, encoding="utf-8")

    # Ensure executable permissions on Unix/macOS/WSL
    try:
        st = os.stat(hook_file)
        os.chmod(hook_file, st.st_mode | stat.S_IEXEC | stat.S_IXGRP | stat.S_IXOTH)
    except Exception:
        pass

    return str(hook_file)
