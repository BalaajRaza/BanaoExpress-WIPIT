import re
from typing import List, Dict, Tuple, Optional
from pydantic import BaseModel, Field
from app.config import get_settings, SanitizerSettings


class SanitizedDiffResult(BaseModel):
    sanitized_diff: str
    included_files: List[str]
    omitted_files: List[str]
    total_files: int
    redacted_secrets_count: int
    was_truncated: bool = False


# High-entropy / known token regex patterns for secret redaction
SECRET_PATTERNS = [
    # AWS Access Key ID
    (re.compile(r"\b(AKIA[0-9A-Z]{16})\b"), "[REDACTED_AWS_KEY]"),
    # GitHub Personal Access Token (classic & fine-grained)
    (re.compile(r"\b(gh[pousr]_[A-Za-z0-9_]{36,255})\b"), "[REDACTED_GITHUB_TOKEN]"),
    # Generic Bearer Token
    (re.compile(r"(?i)\b(bearer\s+)([a-zA-Z0-9_\-\.]{20,})\b"), r"\1[REDACTED_BEARER_TOKEN]"),
    # Generic Private Key Headers
    (re.compile(r"-----BEGIN [A-Z ]+ PRIVATE KEY-----[^-]+-----END [A-Z ]+ PRIVATE KEY-----", re.DOTALL), "[REDACTED_PRIVATE_KEY]"),
    # Generic API Keys / Secrets in key-value pairs (e.g. api_key = "...", secret: '...')
    (
        re.compile(r"""(?i)(['"]?(?:api[_-]?key|secret|token|password|auth[_-]?token)['"]?\s*[:=]\s*['"])([a-zA-Z0-9_\-\.]{16,})(['"])"""),
        r"\1[REDACTED_SECRET]\3"
    ),
    # OpenAI API Key format
    (re.compile(r"\b(sk-[a-zA-Z0-9]{32,})\b"), "[REDACTED_OPENAI_KEY]"),
    # Slack Webhook URL / Tokens
    (re.compile(r"https://hooks\.slack\.com/services/T[a-zA-Z0-9_]+/B[a-zA-Z0-9_]+/[a-zA-Z0-9_]+"), "[REDACTED_SLACK_WEBHOOK]")
]


def split_diff_by_files(raw_diff: str) -> List[Dict[str, str]]:
    """
    Split a monolithic git diff into per-file chunks.
    Each chunk contains the filepath and full diff content for that file.
    """
    if not raw_diff or not raw_diff.strip():
        return []

    # Git diffs start with "diff --git a/... b/..."
    diff_file_pattern = re.compile(r"^diff --git a/(.*?) b/(.*?)$", re.MULTILINE)
    matches = list(diff_file_pattern.finditer(raw_diff))

    if not matches:
        # Fallback if standard diff header not found
        return [{"path": "unknown", "content": raw_diff}]

    file_chunks: List[Dict[str, str]] = []
    for i, match in enumerate(matches):
        file_path = match.group(2)  # Target path (b/...)
        start_idx = match.start()
        end_idx = matches[i + 1].start() if i + 1 < len(matches) else len(raw_diff)
        content = raw_diff[start_idx:end_idx]
        file_chunks.append({"path": file_path, "content": content})

    return file_chunks


def is_ignored_file(path: str, settings: SanitizerSettings) -> bool:
    """Check if file should be ignored based on filename, extension or path prefix."""
    normalized = path.replace("\\", "/").lower()
    filename = normalized.split("/")[-1]

    # Check explicit ignored filenames (e.g. package-lock.json)
    if hasattr(settings, "ignored_filenames"):
        for ign_name in settings.ignored_filenames:
            if filename == ign_name.lower():
                return True

    # Check ignored directory prefixes
    for ignored_path in settings.ignored_paths:
        norm_ignored = ignored_path.replace("\\", "/").lower()
        if norm_ignored in normalized or normalized.startswith(norm_ignored):
            return True

    # Check ignored extensions
    for ext in settings.ignored_extensions:
        if normalized.endswith(ext.lower()):
            return True

    return False


def redact_secrets(text: str) -> Tuple[str, int]:
    """Redact sensitive credentials and tokens using regex patterns."""
    redacted_count = 0
    current_text = text

    for pattern, replacement in SECRET_PATTERNS:
        matches = len(pattern.findall(current_text))
        if matches > 0:
            redacted_count += matches
            current_text = pattern.sub(replacement, current_text)

    return current_text, redacted_count


def sanitize_diff(
    raw_diff: str,
    settings: Optional[SanitizerSettings] = None
) -> SanitizedDiffResult:
    """
    Full sanitization pipeline:
    1. Splits diff into per-file sections.
    2. Filters out lockfiles, build artifacts, binaries, and noise.
    3. Redacts secrets and credentials.
    4. Applies token/character budget prioritizing modified source files.
    """
    if settings is None:
        settings = get_settings().sanitizer

    if not raw_diff or not raw_diff.strip():
        return SanitizedDiffResult(
            sanitized_diff="",
            included_files=[],
            omitted_files=[],
            total_files=0,
            redacted_secrets_count=0,
            was_truncated=False
        )

    file_chunks = split_diff_by_files(raw_diff)
    total_files = len(file_chunks)

    included_chunks: List[Dict[str, str]] = []
    omitted_files: List[str] = []

    for chunk in file_chunks:
        if is_ignored_file(chunk["path"], settings):
            omitted_files.append(chunk["path"])
        else:
            included_chunks.append(chunk)

    # Secret redaction on remaining chunks
    total_redacted = 0
    for chunk in included_chunks:
        redacted_content, count = redact_secrets(chunk["content"])
        chunk["content"] = redacted_content
        total_redacted += count

    # Size capping (estimate: 1 token ~= 4 characters)
    max_chars = settings.max_diff_tokens * 4
    
    # Sort included chunks: prioritize source code files (.py, .ts, .js, .go, .rs, etc.)
    # and sort by content size
    source_exts = {".py", ".ts", ".js", ".tsx", ".jsx", ".go", ".rs", ".java", ".c", ".cpp", ".sql", ".rb"}
    
    def score_chunk(chunk: Dict[str, str]) -> Tuple[int, int]:
        ext = "." + chunk["path"].split(".")[-1].lower() if "." in chunk["path"] else ""
        is_source = 1 if ext in source_exts else 0
        return (is_source, len(chunk["content"]))

    included_chunks.sort(key=score_chunk, reverse=True)

    final_diff_parts: List[str] = []
    included_files: List[str] = []
    current_length = 0
    was_truncated = False

    for chunk in included_chunks:
        chunk_len = len(chunk["content"])
        if current_length + chunk_len <= max_chars:
            final_diff_parts.append(chunk["content"])
            included_files.append(chunk["path"])
            current_length += chunk_len
        else:
            # Try to include partial file hunk if budget allows at least 500 chars
            remaining_budget = max_chars - current_length
            if remaining_budget >= 500:
                truncated_chunk = chunk["content"][:remaining_budget] + "\n... [diff truncated due to size limit] ...\n"
                final_diff_parts.append(truncated_chunk)
                included_files.append(chunk["path"])
                current_length += len(truncated_chunk)
            else:
                omitted_files.append(chunk["path"])
            was_truncated = True

    final_diff = "".join(final_diff_parts)

    return SanitizedDiffResult(
        sanitized_diff=final_diff,
        included_files=included_files,
        omitted_files=omitted_files,
        total_files=total_files,
        redacted_secrets_count=total_redacted,
        was_truncated=was_truncated
    )


DOCS_AND_CONFIG_EXTS = {
    ".md", ".markdown", ".txt", ".rst", ".adoc",
    ".gitignore", ".gitattributes", ".editorconfig",
    ".lock", ".lockb",
    ".png", ".jpg", ".jpeg", ".gif", ".svg", ".ico", ".bmp"
}


def is_non_code_commit(file_paths: List[str], sanitized_diff: str) -> bool:
    """
    Determine if a commit only modifies documentation, lockfiles, or non-code assets,
    or has an empty diff after sanitization.
    """
    clean_diff = sanitized_diff.strip()
    if not clean_diff:
        return True

    if not file_paths:
        return True

    source_exts = {
        ".py", ".ts", ".js", ".tsx", ".jsx", ".go", ".rs", ".java",
        ".c", ".cpp", ".h", ".hpp", ".cs", ".php", ".rb", ".swift",
        ".kt", ".scala", ".sql", ".sh", ".bash", ".ps1", ".html"
    }

    has_source_code = False
    for p in file_paths:
        norm = p.replace("\\", "/").lower()
        filename = norm.split("/")[-1]
        ext = "." + filename.split(".")[-1] if "." in filename else ""
        if ext in source_exts:
            has_source_code = True
            break

    # If no source code files were touched, it's non-code
    return not has_source_code

