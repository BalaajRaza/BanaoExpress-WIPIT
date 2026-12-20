import json
import re
import logging
from typing import List, Optional
from pydantic import BaseModel, Field

from app.core.git_ops import CommitMetadata, ChangedFile
from app.core.diff_sanitizer import SanitizedDiffResult
from app.core.llm_client import OllamaClient, OllamaClientError

logger = logging.getLogger("wipit.intent_extractor")


class CommitIntent(BaseModel):
    primary_intent: str = Field(description="1-2 sentence description of functional intent")
    technical_tags: List[str] = Field(default_factory=list, description="Extracted keywords/domains")
    scope: str = Field(default="BACKEND", description="BACKEND | FRONTEND | DEVOPS | DATABASE | FULLSTACK")
    changed_entities: List[str] = Field(default_factory=list, description="Key classes, modules, or functions modified")
    progress_indicator: str = Field(default="PARTIAL_PROGRESS", description="NEW_FEATURE | REFACTOR | BUG_FIX | PARTIAL_PROGRESS | TESTING")
    is_fallback: bool = Field(default=False, description="True if generated via rule-based heuristic")


INTENT_SYSTEM_PROMPT = """You are WIPIT's Code Intent Extraction Engine.
Analyze the raw code diff and commit metadata. Extract a concise, factual summary of what architectural or functional intent this commit fulfills.

Strict Rules:
1. Focus on WHAT functionality changed. Mention specific functions, endpoints, classes, or components added or modified (e.g., "Implemented validate_jwt_token function for token verification and expiry checking").
2. NEVER output code snippets or markdown blocks.
3. Be specific about domain: authentication, database, UI components, REST API, styling, testing, etc.
4. Output ONLY valid JSON adhering to the specified schema."""


def clean_json_text(text: str) -> str:
    """Strip code fences or trailing commentary to extract clean JSON string."""
    text = text.strip()
    # Remove markdown code block fences if present
    match = re.search(r"```(?:json)?\s*([\s\S]*?)\s*```", text)
    if match:
        return match.group(1).strip()
    return text


def heuristic_fallback_intent(
    metadata: CommitMetadata,
    sanitized: SanitizedDiffResult,
    changed_files: Optional[List[ChangedFile]] = None
) -> CommitIntent:
    """
    Deterministic rule-based fallback when LLM is unavailable or yields unparseable output.
    Uses commit message, file extensions, and directory paths.
    """
    msg = metadata.message.strip()
    first_line = msg.splitlines()[0] if msg else "Code modification"

    # Infer scope from file paths
    all_paths = [f.path.lower() for f in (changed_files or [])]
    if not all_paths and sanitized.included_files:
        all_paths = [p.lower() for p in sanitized.included_files]

    has_frontend = any("front" in p or "ui" in p or p.endswith((".tsx", ".jsx", ".css", ".html")) for p in all_paths)
    has_backend = any("back" in p or "api" in p or p.endswith((".py", ".go", ".java", ".rs", ".rb")) for p in all_paths)
    has_db = any("db" in p or "migration" in p or "sql" in p or "model" in p for p in all_paths)
    has_devops = any("docker" in p or "k8s" in p or ".github" in p or "ci" in p for p in all_paths)

    if has_frontend and has_backend:
        scope = "FULLSTACK"
    elif has_frontend:
        scope = "FRONTEND"
    elif has_db:
        scope = "DATABASE"
    elif has_devops:
        scope = "DEVOPS"
    else:
        scope = "BACKEND"

    # Infer tags and domain concepts from message, file paths, and actual diff lines
    tags = set()
    msg_lower = msg.lower()
    diff_lower = sanitized.sanitized_diff.lower()[:3000]

    domain_keywords = [
        "auth", "jwt", "login", "oauth", "token", "password", "bearer", "signature",
        "api", "endpoint", "rest", "crud",
        "database", "postgres", "postgresql", "migration", "alembic", "sql", "pool", "table", "schema",
        "billing", "stripe", "webhook", "subscription", "invoice", "payment",
        "kanban", "board", "column", "drag", "dnd", "card", "ui", "view",
        "redis", "cache", "blacklist", "session", "ttl",
        "docker", "k8s", "ci", "test", "refactor"
    ]
    for kw in domain_keywords:
        if kw in msg_lower or any(kw in p for p in all_paths) or kw in diff_lower:
            tags.add(kw)

    # Infer progress indicator
    if any(k in msg_lower for k in ["fix", "bug", "patch", "hotfix"]):
        indicator = "BUG_FIX"
    elif any(k in msg_lower for k in ["feat", "add", "implement", "new", "complete"]):
        indicator = "NEW_FEATURE"
    elif any(k in msg_lower for k in ["refactor", "clean", "rewrite"]):
        indicator = "REFACTOR"
    elif any(k in msg_lower for k in ["test", "spec"]):
        indicator = "TESTING"
    else:
        indicator = "PARTIAL_PROGRESS"

    # Extract function, class, and component definitions from sanitized diff
    extracted_entities = re.findall(r"(?:def|class|function)\s+([a-zA-Z0-9_]+)", sanitized.sanitized_diff)
    if not extracted_entities:
        extracted_entities = [p.split("/")[-1] for p in all_paths[:5]]

    primary_intent = f"{first_line} (Touches {len(all_paths)} files including {', '.join(all_paths[:3])})" if all_paths else first_line

    return CommitIntent(
        primary_intent=primary_intent,
        technical_tags=list(tags) if tags else ["general"],
        scope=scope,
        changed_entities=extracted_entities[:5],
        progress_indicator=indicator,
        is_fallback=True
    )


class IntentExtractor:
    def __init__(self, llm_client: Optional[OllamaClient] = None):
        self.llm_client = llm_client or OllamaClient()

    def extract_intent(
        self,
        metadata: CommitMetadata,
        sanitized_diff: SanitizedDiffResult,
        changed_files: Optional[List[ChangedFile]] = None
    ) -> CommitIntent:
        """
        Analyze code diff and commit metadata via local LLM to extract structured intent.
        Falls back to rule-based heuristic on connection error or malformed response.
        """
        # If diff is empty or no files modified
        if not sanitized_diff.sanitized_diff.strip():
            return heuristic_fallback_intent(metadata, sanitized_diff, changed_files)

        files_summary = ", ".join(sanitized_diff.included_files[:8])
        if len(sanitized_diff.included_files) > 8:
            files_summary += f" and {len(sanitized_diff.included_files) - 8} more files"

        user_prompt = f"""Commit SHA: {metadata.sha[:10]}
Author: {metadata.author_name} <{metadata.author_email}>
Branch: {metadata.branch}
Commit Message: {metadata.message}
Modified Files: {files_summary}

Sanitized Code Diff:
{sanitized_diff.sanitized_diff}

Respond with strict JSON adhering to:
{{
  "primary_intent": "1-2 sentence description of functional change",
  "technical_tags": ["tag1", "tag2"],
  "scope": "BACKEND|FRONTEND|DEVOPS|DATABASE|FULLSTACK",
  "changed_entities": ["entity1", "entity2"],
  "progress_indicator": "NEW_FEATURE|REFACTOR|BUG_FIX|PARTIAL_PROGRESS|TESTING"
}}"""

        try:
            raw_response = self.llm_client.generate(
                prompt=user_prompt,
                system=INTENT_SYSTEM_PROMPT,
                format_json=True,
                temperature=0.1
            )
            cleaned = clean_json_text(raw_response)
            data = json.loads(cleaned)

            # Validate fields through Pydantic
            return CommitIntent(
                primary_intent=data.get("primary_intent", metadata.message[:150]),
                technical_tags=data.get("technical_tags", []),
                scope=data.get("scope", "BACKEND").upper(),
                changed_entities=data.get("changed_entities", []),
                progress_indicator=data.get("progress_indicator", "PARTIAL_PROGRESS").upper(),
                is_fallback=False
            )
        except (OllamaClientError, json.JSONDecodeError, Exception) as e:
            logger.warning(f"LLM intent extraction failed ({e}), using heuristic fallback.")
            return heuristic_fallback_intent(metadata, sanitized_diff, changed_files)

