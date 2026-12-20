import re
import json
import logging
from typing import List, Optional, Set, Dict, Any
from pydantic import BaseModel, Field

from app.config import get_settings, ReconciliationSettings
from app.schemas.settings import EffectiveSettings
from app.core.archetypes import ARCHETYPE_DOMAIN_KEYWORDS
from app.core.git_ops import CommitMetadata
from app.core.intent_extractor import CommitIntent, clean_json_text
from app.core import task_status
from app.core.embeddings import EmbeddingEngine, CandidateTask, ScoredCandidate
from app.core.llm_client import OllamaClient, OllamaClientError

logger = logging.getLogger("wipit.reconciler")

# Generic, vendor-neutral software domain vocabulary (D10). Product/vendor names (stripe, redis,
# kanban, ...) are deliberately absent: they enter a project's lexicon only through its archetype
# keywords or its own task text.
COMMON_DOMAIN_KEYWORDS = {
    "auth", "authentication", "authorization", "token", "oauth", "login", "logout", "session",
    "password", "permission", "role", "payment", "billing", "subscription", "webhook",
    "database", "migration", "schema", "sql", "index", "cache", "queue", "worker",
    "api", "endpoint", "rest", "grpc", "graphql", "router", "middleware",
    "frontend", "backend", "ui", "component", "form", "notification", "email", "upload", "search",
}

# Words that appear in almost every task description and carry no domain signal.
_GENERIC_TASK_WORDS = {
    "and", "the", "for", "with", "from", "that", "this", "into", "when", "should", "must", "will",
    "can", "are", "all", "any", "each", "new", "add", "adds", "added", "implement", "implemented",
    "implementation", "create", "created", "update", "updated", "support", "build", "make", "use",
    "using", "ensure", "handle", "allow", "allows", "user", "users", "system", "feature", "task",
    "data", "correctly", "properly", "valid", "returns", "return", "via", "test", "tests",
}


def build_project_lexicon(
    archetype: str = "CUSTOM",
    tasks: Optional[List[CandidateTask]] = None
) -> Set[str]:
    """
    Build the project's domain lexicon (D10): generic domain vocabulary + archetype keywords
    + *distinctive* terms from the project's own tasks.

    A task term is distinctive when it appears in at most half of the active tasks. Terms
    shared by most tasks (e.g. the product name) would otherwise make every commit look
    "in-domain" for every task.
    """
    lexicon = set(COMMON_DOMAIN_KEYWORDS)
    arch_key = (archetype or "CUSTOM").upper()
    if arch_key in ARCHETYPE_DOMAIN_KEYWORDS:
        lexicon.update(tok.lower() for tok in ARCHETYPE_DOMAIN_KEYWORDS[arch_key])

    if tasks:
        doc_freq: Dict[str, int] = {}
        for t in tasks:
            text = f"{t.title} {t.description or ''} {' '.join(t.acceptance_criteria)}".lower()
            for tok in set(re.findall(r"[a-z][a-z0-9_\-]{3,}", text)) - _GENERIC_TASK_WORDS:
                doc_freq[tok] = doc_freq.get(tok, 0) + 1
        max_df = max(1, len(tasks) // 2)
        lexicon.update(tok for tok, df in doc_freq.items() if df <= max_df)

    return lexicon


class ReconciliationResult(BaseModel):
    matched_task: Optional[CandidateTask] = None
    action: str = Field(description="AUTO_APPLY | FLAG_FOR_REVIEW | IGNORE")
    previous_status: Optional[str] = None
    recommended_status: str = "NO_CHANGE"
    confidence_score: float = 0.0
    stage1_score: float = 0.0
    reasoning: str = ""
    is_auto_applied: bool = False
    flagged_for_review: bool = False
    # Explainability metadata (improve02 §4.1)
    engine: str = "HEURISTIC"                 # LLM | HEURISTIC: which judge produced the verdict
    judge_match: Optional[bool] = None
    judge_confidence: Optional[float] = None  # model's self-rating: shown, but labelled uncalibrated
    alternatives: List[Dict[str, Any]] = Field(default_factory=list)
    # improve02 §8: honest composite confidence (weighted_signals_v1) when the per-criterion judge ran
    confidence_method: str = "legacy_blend_v1"
    signals: List[Dict[str, Any]] = Field(default_factory=list)
    criteria_verdicts: Optional[List[str]] = None
    criteria_details: List[Dict[str, Any]] = Field(default_factory=list)
    related: Optional[bool] = None
    provider_meta: Dict[str, Any] = Field(default_factory=dict)


JUDGE_SYSTEM_PROMPT = """You are WIPIT's Semantic Reconciliation Judge.
Your objective is to evaluate whether a code change directly fulfills, partially contributes to, or is unrelated to a specific software development task.

Strict Evaluation Rules:
1. Base your evaluation on the Code Intent from the actual code diff.
2. DOMAIN MATCH RULE: If both the Task and the Code Change involve the same functional domain (such as authentication, JWT, login, API endpoints, database, etc.), they ARE related! You MUST set "match": true.
3. If the code change provides PARTIAL, FOUNDATIONAL, or ONGOING progress toward the task (e.g., implementing JWT validation logic for an API Authentication task), set "match": true and recommend "IN_REVIEW".
4. If the code change fulfills the core acceptance criteria of the task, set "match": true and recommend "DONE".
5. ONLY set "match": false if the code change belongs to a completely different, unrelated domain (e.g., CSS frontend styling for a database migration task).
6. DO NOT set match: false merely because the change is partial or one description is broader/narrower than the other.

Example 1 (Foundational / Partial Progress):
Task: "Implement User API Authentication"
Code Intent: "Adds authentication functionality and JWT validation to backend"
Output:
{"match": true, "recommended_status": "IN_REVIEW", "confidence": 0.90, "reasoning": "Implements core JWT validation logic, fulfilling foundational requirements for User API Authentication."}

Example 2 (Unrelated Change):
Task: "Database Schema Migrations"
Code Intent: "Adjusts CSS color theme on navigation bar"
Output:
{"match": false, "recommended_status": "NO_CHANGE", "confidence": 0.0, "reasoning": "CSS navigation styling is completely unrelated to database schema migrations."}

Output strictly valid JSON with keys "match", "recommended_status", "confidence", and "reasoning"."""


def heuristic_judge(
    commit_metadata: CommitMetadata,
    intent: CommitIntent,
    task: CandidateTask,
    domain_lexicon: Optional[Set[str]] = None
) -> dict:
    """Deterministic domain-aware fallback judge using dynamic project lexicon (D10)."""
    stopwords = {"and", "the", "a", "an", "in", "on", "at", "to", "for", "of", "with", "is", "as", "by", "from"}
    combined_intent = f"{intent.primary_intent} {' '.join(intent.technical_tags)} {' '.join(intent.changed_entities)} {commit_metadata.message}".lower()
    intent_tokens = set(re.findall(r"[a-z0-9_\-]+", combined_intent)) - stopwords

    task_str = f"{task.title} {task.description} {' '.join(task.acceptance_criteria)}".lower()
    task_tokens = set(re.findall(r"[a-z0-9_\-]+", task_str)) - stopwords

    overlap = intent_tokens.intersection(task_tokens)

    # Use dynamic domain lexicon or fallback to task-derived lexicon
    domain_tags = domain_lexicon if domain_lexicon is not None else build_project_lexicon("CUSTOM", [task])
    
    intent_domain = intent_tokens.intersection(domain_tags)
    task_domain = task_tokens.intersection(domain_tags)
    shared_domain = intent_domain.intersection(task_domain)

    if not shared_domain and len(overlap) < 2:
        return {
            "match": False,
            "recommended_status": "NO_CHANGE",
            "confidence": 0.05,
            "reasoning": "Code change belongs to a different functional domain."
        }

    # Completion indicators
    msg_lower = commit_metadata.message.lower()
    is_wip = any(w in msg_lower for w in ["wip", "refactor", "style", "chore", "fix", "patch", "draft"])
    completion_phrases = ["complete", "fully", "all criteria", "implement", "add", "merge pull request", "merge branch"]
    is_completing = any(p in msg_lower for p in completion_phrases) and not is_wip

    if is_completing:
        return {
            "match": True,
            "recommended_status": "DONE",
            "confidence": 0.95,
            "reasoning": f"Code change completes core requirements for '{task.title}'."
        }
    else:
        return {
            "match": True,
            "recommended_status": "IN_REVIEW",
            "confidence": 0.90,
            "reasoning": f"Ongoing contribution toward task '{task.title}'."
        }


class SemanticReconciler:
    def __init__(
        self,
        llm_client: Optional[OllamaClient] = None,
        embedding_engine: Optional[EmbeddingEngine] = None,
        settings: Optional[ReconciliationSettings] = None,
        router: Any = None,
    ):
        # `router` enables the per-criterion judge (commit_judge v2) through the provider layer, with consent.
        self.router = router
        self._ctx: Dict[str, Any] = {}
        self.llm_client = llm_client or OllamaClient()
        self.embedding_engine = embedding_engine or EmbeddingEngine(llm_client=self.llm_client)
        self.settings = settings or get_settings().reconciliation

    @staticmethod
    def determine_action(confidence: float, settings: EffectiveSettings, rec_status: str = "DONE") -> str:
        auto_threshold = settings.auto_transition_threshold
        review_threshold = settings.review_flag_threshold
        auto_enabled = settings.auto_transition_enabled

        if confidence >= auto_threshold and rec_status in ("IN_REVIEW", "DONE"):
            return "AUTO_APPLY" if auto_enabled else "FLAG_FOR_REVIEW"
        elif confidence >= review_threshold and rec_status in ("IN_REVIEW", "DONE"):
            return "FLAG_FOR_REVIEW"
        return "IGNORE"

    def reconcile(
        self,
        commit_metadata: CommitMetadata,
        intent: CommitIntent,
        active_tasks: List[CandidateTask],
        effective_settings: Optional[EffectiveSettings] = None,
        archetype: str = "CUSTOM",
        author_user_id: Optional[str] = None
    ) -> ReconciliationResult:
        """
        Execute Two-Stage Reconciliation (primary match).
        Delegates to multi-task matching engine.
        """
        results = self.reconcile_multi(
            commit_metadata=commit_metadata,
            intent=intent,
            active_tasks=active_tasks,
            effective_settings=effective_settings,
            archetype=archetype,
            author_user_id=author_user_id
        )
        return results[0]

    def reconcile_multi(
        self,
        commit_metadata: CommitMetadata,
        intent: CommitIntent,
        active_tasks: List[CandidateTask],
        effective_settings: Optional[EffectiveSettings] = None,
        archetype: str = "CUSTOM",
        author_user_id: Optional[str] = None,
        branch_name: Optional[str] = None,
        is_merge_commit: bool = False,
        diff_text: Optional[str] = None,
        changed_files: Optional[List[str]] = None,
        consent: Any = None,
    ) -> List[ReconciliationResult]:
        """
        Execute Multi-Task Two-Stage Reconciliation (Phase 5):
        Stage 1: Vector Pre-Filter on diff intent + task embeddings + author affinity.
        Stage 2: LLM Verification Judge on top-K candidates.
        Produces individual ReconciliationResult for EVERY candidate meeting review/auto thresholds.
        Branch-Aware Lifecycle: Handles feature branch promotion and merge completion.
        """
        if not active_tasks:
            return [ReconciliationResult(
                matched_task=None,
                action="IGNORE",
                recommended_status="NO_CHANGE",
                confidence_score=0.0,
                reasoning="No active tasks on the board to reconcile against."
            )]

        if not effective_settings:
            from app.services.settings_resolver import ProjectSettingsResolver
            effective_settings = ProjectSettingsResolver.resolve(None)

        auto_transition_enabled = effective_settings.auto_transition_enabled
        auto_threshold = effective_settings.auto_transition_threshold
        review_threshold = effective_settings.review_flag_threshold
        affinity_boost = effective_settings.author_affinity_boost
        top_k = effective_settings.top_k_candidates
        arch = effective_settings.archetype or archetype

        query_text = (
            f"{intent.primary_intent}. Scope: {intent.scope}. "
            f"Tags: {', '.join(intent.technical_tags)}. "
            f"Entities: {', '.join(intent.changed_entities)}"
        )

        candidates: List[ScoredCandidate] = self.embedding_engine.rank_candidates(
            query_text=query_text,
            tasks=active_tasks,
            author_email=commit_metadata.author_email,
            author_affinity_boost=affinity_boost,
            top_k=top_k,
            min_threshold=0.25,
            author_user_id=author_user_id
        )

        if not candidates:
            return [ReconciliationResult(
                matched_task=None,
                action="IGNORE",
                recommended_status="NO_CHANGE",
                confidence_score=0.0,
                stage1_score=0.0,
                reasoning="No active tasks met the minimum semantic similarity threshold."
            )]

        domain_lexicon = build_project_lexicon(archetype=arch, tasks=active_tasks)
        qualifying_results: List[ReconciliationResult] = []
        from app.core.diff_hunks import parse_hunks
        self._ctx = {"hunks": parse_hunks(diff_text) if diff_text else [], "consent": consent}
        reference_text = f"{branch_name or ''} {commit_metadata.message or ''}"

        # Judge top candidates
        for cand in candidates:
            task = cand.task
            stage1_score = cand.similarity_score

            try:
                judge_decision = self._run_judge(commit_metadata, intent, task, domain_lexicon=domain_lexicon)
            except TypeError:
                judge_decision = self._run_judge(commit_metadata, intent, task)

            if judge_decision.get("_v2"):
                v2 = self._composite_result(cand, judge_decision, commit_metadata, author_user_id,
                                            changed_files or [], reference_text, effective_settings, candidates)
                if v2 is not None:
                    qualifying_results.append(v2)
                continue

            is_match = judge_decision.get("match", False)
            llm_conf = float(judge_decision.get("confidence", 0.5))
            judge_engine = judge_decision.get("_engine", "HEURISTIC")
            alternatives = [
                {"task_id": c.task.id, "title": c.task.title, "similarity": round(c.similarity_score, 3)}
                for c in candidates if c.task.id != task.id
            ]
            explain = {
                "engine": judge_engine,
                "judge_match": bool(is_match),
                "judge_confidence": round(llm_conf, 3),
                "alternatives": alternatives,
            }

            if not is_match:
                if stage1_score >= 0.75:
                    final_confidence = round(stage1_score * 0.85, 3)
                    rec_status = "IN_REVIEW"
                    reasoning = (
                        f"Strong semantic domain match ({stage1_score * 100:.1f}%): "
                        f"{judge_decision.get('reasoning', 'Possible partial progress toward this task.')}"
                    )
                else:
                    final_confidence = 0.0
                    rec_status = "NO_CHANGE"
                    reasoning = judge_decision.get("reasoning", "Commit is unrelated to this candidate task.")
            else:
                if llm_conf >= 0.88 and stage1_score >= 0.50:
                    final_confidence = round(0.80 * llm_conf + 0.20 * stage1_score, 3)
                else:
                    final_confidence = round(0.70 * llm_conf + 0.30 * stage1_score, 3)
                rec_status = task_status.normalize(judge_decision.get("recommended_status") or "IN_REVIEW")
                reasoning = judge_decision.get(
                    "reasoning",
                    f"Commit matches task '{task.title}' with {final_confidence * 100:.1f}% confidence."
                )

            # Branch-Aware Lifecycle Adjustments (Phase 5)
            if is_merge_commit and rec_status == "IN_REVIEW":
                rec_status = "DONE"
                reasoning = f"[Merged into base branch] {reasoning}"

            action = self.determine_action(final_confidence, effective_settings, rec_status=rec_status)
            previous_status = task.status

            if action == "AUTO_APPLY":
                qualifying_results.append(ReconciliationResult(
                    matched_task=task,
                    action="AUTO_APPLY",
                    previous_status=previous_status,
                    recommended_status=rec_status,
                    confidence_score=final_confidence,
                    stage1_score=stage1_score,
                    reasoning=reasoning,
                    is_auto_applied=True,
                    flagged_for_review=False,
                    **explain
                ))
            elif action == "FLAG_FOR_REVIEW":
                auto_disabled_prefix = "[Auto-Transition Disabled: Flagged for Review] " if final_confidence >= auto_threshold and not auto_transition_enabled else "[Needs PM Review] "
                qualifying_results.append(ReconciliationResult(
                    matched_task=task,
                    action="FLAG_FOR_REVIEW",
                    previous_status=previous_status,
                    recommended_status=rec_status,
                    confidence_score=final_confidence,
                    stage1_score=stage1_score,
                    reasoning=f"{auto_disabled_prefix}{reasoning}",
                    is_auto_applied=False,
                    flagged_for_review=True,
                    **explain
                ))

        if qualifying_results:
            return qualifying_results

        # Fallback to single IGNORE result
        best_candidate = candidates[0]
        return [ReconciliationResult(
            matched_task=best_candidate.task if best_candidate.similarity_score > 0.4 else None,
            action="IGNORE",
            previous_status=best_candidate.task.status,
            recommended_status="NO_CHANGE",
            confidence_score=0.0,
            stage1_score=best_candidate.similarity_score,
            reasoning="Commit did not meet the review or auto-transition threshold for candidate tasks.",
            is_auto_applied=False,
            flagged_for_review=False
        )]

    def _composite_result(self, cand, judge, meta, author_user_id, changed_files, reference_text,
                          effective_settings, candidates) -> Optional[ReconciliationResult]:
        """improve02 §8.2: weighted, renormalised signals; the model's self-rating is not used."""
        from app.core.confidence import author_signal, composite
        task = cand.task
        raw_cos = cand.similarity_score - (effective_settings.author_affinity_boost if cand.author_boost_applied else 0.0)
        expected = task.expected_paths or task.ownership_paths
        source = "expected code area" if task.expected_paths else "assignee's usual code area"
        key_ref = bool(task.key and re.search(rf"\b{re.escape(task.key)}\b", reference_text, re.IGNORECASE))
        score, signals = composite(
            verdicts=judge["verdicts"], cosine=raw_cos, changed_files=changed_files, expected_prefixes=expected,
            expected_source=source, author=author_signal(author_user_id, task.assigned_to_user_id),
            related=judge["related"], task_key=task.key, key_referenced=key_ref,
        )
        verdicts = judge["verdicts"]
        if not judge["related"] and not key_ref:
            rec_status = "NO_CHANGE"
        elif verdicts and all(v == "ADDRESSED" for v in verdicts):
            rec_status = "DONE"            # final DONE vs IN_REVIEW is decided with branch + accumulated evidence
        else:
            rec_status = "IN_REVIEW"
        action = self.determine_action(score, effective_settings, rec_status=rec_status)
        if action == "IGNORE":
            return None
        return ReconciliationResult(
            matched_task=task, action=action, previous_status=task.status, recommended_status=rec_status,
            confidence_score=score, stage1_score=cand.similarity_score, reasoning=judge.get("reasoning") or "",
            is_auto_applied=action == "AUTO_APPLY", flagged_for_review=action == "FLAG_FOR_REVIEW",
            engine="LLM", judge_match=bool(judge["related"]), judge_confidence=None,
            alternatives=[{"task_id": c.task.id, "title": c.task.title, "similarity": round(c.similarity_score, 3)}
                          for c in candidates if c.task.id != task.id],
            confidence_method="weighted_signals_v1", signals=signals, criteria_verdicts=verdicts,
            criteria_details=judge["details"], related=bool(judge["related"]), provider_meta=judge.get("_meta", {}),
        )

    def _run_judge_v2(self, commit_metadata, intent, task) -> Optional[dict]:
        """Per-criterion judge through the provider layer. Returns None if unavailable (caller falls back)."""
        hunks = self._ctx.get("hunks") or []
        if not self.router or not hunks or not task.acceptance_criteria:
            return None
        from app.core.ai import AIUnavailable
        from app.core.ai.prompts import get_prompt, wrap_untrusted
        from app.core.diff_hunks import render_for_prompt
        from app.core.judge_v2 import JudgeV2Output, verify_verdicts
        prompt = get_prompt("commit_judge")
        try:
            result = self.router.generate_json(
                "commit_judge", system=prompt.system,
                user=prompt.render(
                    title=task.title, description=task.description or "(none)",
                    criteria="\n".join(f"{i + 1}. {c}" for i, c in enumerate(task.acceptance_criteria)),
                    message=commit_metadata.message, hunks=wrap_untrusted(render_for_prompt(hunks)),
                ),
                schema=JudgeV2Output, consent=self._ctx.get("consent"), temperature=0.0,
            )
        except AIUnavailable:
            return None
        verdicts, details = verify_verdicts(result.data, list(task.acceptance_criteria), hunks)
        return {"_v2": True, "_engine": "LLM", "related": result.data.related, "verdicts": verdicts,
                "details": details, "reasoning": result.data.reasoning, "_meta": result.decision_meta()}

    def _run_judge(
        self,
        commit_metadata: CommitMetadata,
        intent: CommitIntent,
        task: CandidateTask,
        domain_lexicon: Optional[Set[str]] = None
    ) -> dict:
        """Per-criterion judge (v2) when available; else the legacy LLM judge; else the heuristic."""
        v2 = self._run_judge_v2(commit_metadata, intent, task)
        if v2 is not None:
            return v2
        if not self.llm_client or not self.llm_client.is_alive(auto_start=False):
            return {**heuristic_judge(commit_metadata, intent, task, domain_lexicon=domain_lexicon), "_engine": "HEURISTIC"}

        crit_str = "\n".join(f"- {c}" for c in task.acceptance_criteria) if task.acceptance_criteria else "None specified"

        prompt = f"""Candidate Task on Board:
- ID: {task.id}
- Title: {task.title}
- Description: {task.description or 'No description'}
- Acceptance Criteria:
{crit_str}
- Current Status: {task.status}

Code Change (Derived from Git diff):
- Semantic Intent: {intent.primary_intent}
- Technical Tags: {', '.join(intent.technical_tags)}
- Architectural Scope: {intent.scope}
- Entities Modified: {', '.join(intent.changed_entities)}
- Developer's Raw Commit Message: "{commit_metadata.message}"

Does this code change fulfill or contribute toward this task?
Respond with strict JSON:
{{
  "match": true|false,
  "recommended_status": "DONE|IN_REVIEW|NO_CHANGE",
  "confidence": 0.00-1.00,
  "reasoning": "brief justification based on the code intent"
}}"""

        try:
            raw = self.llm_client.generate(
                prompt=prompt,
                system=JUDGE_SYSTEM_PROMPT,
                format_json=True,
                temperature=0.0
            )
            cleaned = clean_json_text(raw)
            parsed = json.loads(cleaned)
            if not isinstance(parsed, dict):
                raise ValueError("Judge did not return a JSON object")
            parsed["_engine"] = "LLM"
            return parsed
        except Exception:
            return {**heuristic_judge(commit_metadata, intent, task, domain_lexicon=domain_lexicon), "_engine": "HEURISTIC"}

