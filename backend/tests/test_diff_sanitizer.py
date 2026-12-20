import pytest
from app.core.diff_sanitizer import (
    sanitize_diff,
    redact_secrets,
    split_diff_by_files,
    is_ignored_file
)
from app.config import SanitizerSettings


SAMPLE_DIFF = """diff --git a/src/auth.py b/src/auth.py
index e69de29..b70e0b3 100644
--- a/src/auth.py
+++ b/src/auth.py
@@ -1,3 +1,10 @@
+def login(username, password):
+    api_key = "AKIAIOSFODNN7EXAMPLE"
+    bearer = "Bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9"
+    return True
diff --git a/package-lock.json b/package-lock.json
index 1111111..2222222 100644
--- a/package-lock.json
+++ b/package-lock.json
@@ -1,5 +1,5 @@
 {
-  "version": "1.0.0"
+  "version": "1.0.1"
 }
diff --git a/node_modules/foo/index.js b/node_modules/foo/index.js
index 3333333..4444444 100644
--- a/node_modules/foo/index.js
+++ b/node_modules/foo/index.js
@@ -1 +1 @@
-console.log("old");
+console.log("new");
"""


def test_split_diff_by_files():
    chunks = split_diff_by_files(SAMPLE_DIFF)
    assert len(chunks) == 3
    paths = [c["path"] for c in chunks]
    assert "src/auth.py" in paths
    assert "package-lock.json" in paths
    assert "node_modules/foo/index.js" in paths


def test_is_ignored_file():
    settings = SanitizerSettings()
    assert is_ignored_file("package-lock.json", settings) is True
    assert is_ignored_file("poetry.lock", settings) is True
    assert is_ignored_file("node_modules/react/index.js", settings) is True
    assert is_ignored_file(".venv/lib/site.py", settings) is True
    assert is_ignored_file("dist/bundle.js", settings) is True
    assert is_ignored_file("src/auth.py", settings) is False
    assert is_ignored_file("backend/app/main.py", settings) is False


def test_redact_secrets():
    text = (
        'key = "AKIAIOSFODNN7EXAMPLE"\n'
        'gh = "ghp_123456789012345678901234567890123456"\n'
        'auth = "Bearer token_abc12345678901234567890"\n'
        'secret_token = "my_super_secret_token_12345"\n'
    )
    redacted, count = redact_secrets(text)
    assert count >= 3
    assert "AKIA" not in redacted
    assert "[REDACTED_AWS_KEY]" in redacted
    assert "[REDACTED_GITHUB_TOKEN]" in redacted
    assert "[REDACTED_BEARER_TOKEN]" in redacted


def test_sanitize_diff_pipeline():
    result = sanitize_diff(SAMPLE_DIFF)
    assert "src/auth.py" in result.included_files
    assert "package-lock.json" in result.omitted_files
    assert "node_modules/foo/index.js" in result.omitted_files
    assert result.total_files == 3
    assert result.redacted_secrets_count >= 1
    assert "AKIAIOSFODNN7EXAMPLE" not in result.sanitized_diff
    assert "[REDACTED_AWS_KEY]" in result.sanitized_diff
    assert "def login(username, password):" in result.sanitized_diff


def test_sanitize_empty_diff():
    result = sanitize_diff("")
    assert result.sanitized_diff == ""
    assert result.total_files == 0
    assert result.included_files == []


def test_diff_size_truncation():
    # Set a very low token cap to test truncation
    low_cap_settings = SanitizerSettings(max_diff_tokens=50)
    result = sanitize_diff(SAMPLE_DIFF, settings=low_cap_settings)
    assert result.was_truncated is True
    assert len(result.sanitized_diff) <= 50 * 4 + 200

