"""
Fail if a file tracked by git looks like it contains an API key (improve02 §4.2.4).

Usage: python backend/scripts/check_secrets.py
"""
import re
import subprocess
import sys

PATTERNS = {
    "Google API key": re.compile(r"AIza[0-9A-Za-z_\-]{35}"),
    "xAI API key": re.compile(r"xai-[0-9A-Za-z]{40,}"),
    "OpenAI-style secret key": re.compile(r"sk-(?:proj-)?[0-9A-Za-z_\-]{32,}"),
    "Anthropic API key": re.compile(r"sk-ant-[0-9A-Za-z_\-]{32,}"),
    "Generic bearer token assignment": re.compile(r"(?i)(api[_-]?key|secret)\s*=\s*['\"][0-9A-Za-z_\-]{32,}['\"]"),
}
SKIP_SUFFIXES = (".png", ".jpg", ".jpeg", ".gif", ".pdf", ".ico", ".lock", ".woff", ".woff2")


def main() -> int:
    files = subprocess.run(["git", "ls-files"], capture_output=True, text=True, check=True).stdout.splitlines()
    files += ["data/secrets.toml"] if subprocess.run(
        ["git", "ls-files", "--error-unmatch", "data/secrets.toml"], capture_output=True).returncode == 0 else []
    findings = []
    for path in files:
        if path.endswith(SKIP_SUFFIXES) or path.endswith("check_secrets.py"):
            continue
        try:
            text = open(path, encoding="utf-8", errors="ignore").read()
        except OSError:
            continue
        for label, pattern in PATTERNS.items():
            if pattern.search(text):
                findings.append(f"{path}: looks like a {label}")
    if findings:
        print("Possible secrets committed:\n  " + "\n  ".join(findings))
        return 1
    print("No secrets found in tracked files.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
