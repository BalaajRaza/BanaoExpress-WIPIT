import pytest
from datetime import datetime
from app.core.git_ops import CommitMetadata, ChangedFile
from app.core.diff_sanitizer import SanitizedDiffResult
from app.core.intent_extractor import (
    clean_json_text,
    heuristic_fallback_intent,
    IntentExtractor,
    CommitIntent
)


def test_clean_json_text():
    raw_markdown = '```json\n{"primary_intent": "Updated auth"}\n```'
    assert clean_json_text(raw_markdown) == '{"primary_intent": "Updated auth"}'

    plain = '{"primary_intent": "Updated auth"}'
    assert clean_json_text(plain) == plain


def test_heuristic_fallback_intent():
    meta = CommitMetadata(
        sha="abcdef1234567890abcdef1234567890abcdef12",
        author_name="David",
        author_email="david@team.com",
        committed_at=datetime.now(),
        message="Add JWT token verification to auth service",
        branch="main"
    )
    sanitized = SanitizedDiffResult(
        sanitized_diff="diff --git a/backend/auth.py ...",
        included_files=["backend/auth.py"],
        omitted_files=[],
        total_files=1,
        redacted_secrets_count=0
    )
    changed = [ChangedFile(path="backend/auth.py", status="M", lines_added=15, lines_deleted=2)]

    intent = heuristic_fallback_intent(meta, sanitized, changed)
    assert intent.is_fallback is True
    assert intent.scope == "BACKEND"
    assert "auth" in intent.technical_tags or "jwt" in intent.technical_tags
    assert intent.progress_indicator == "NEW_FEATURE"

