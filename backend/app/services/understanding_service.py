"""
Two-pass understanding (improve02 §6) + explainable assignment v1 (§7).

Pass A  extract_requirements(): sections -> requirements with VERIFIED quotes + open questions.
        Checkpoint A: the PM confirms requirements and answers BLOCKING questions.
Pass B  decompose(): confirmed requirements -> validated task proposals (+ suggested assignees).
        Checkpoint B: coverage must be complete before materialize/commit.

Every output is an AIDecision. Without a model, deterministic fallbacks run and are labelled HEURISTIC.
"""
import json
import logging
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from sqlalchemy.orm import Session

from app.core.ai import AIUnavailable, get_router
from app.core.ai.prompts import get_prompt, wrap_untrusted
from app.core.assignment import Member, TaskSpec, assign_batch, compute_path_ownership
from app.core.understanding.contracts import (
    DECOMPOSE_PROMPT,
    REQ_EXTRACT_PROMPT,
    DecompositionOutput,
    ExtractedRequirement,
    ExtractionOutput,
    ProposedTask,
)
from app.core.understanding.fallback import extract_requirement_sentences, tasks_from_requirements
from app.core.understanding.quotes import normalize, verify_quote
from app.core.understanding.validation import hard_problems, validate_tasks
from app.core.text_cleanup import plain_text
from app.models import (
    AIDecision,
    Document,
    DocumentSection,
    GitIdentity,
    OpenQuestion,
    Project,
    ProjectDraft,
    ProjectMember,
    ProjectRepository,
    Requirement,
    RequirementTaskLink,
    Task,
    TaskProposal,
    User,
    UserSkill,
    Skill,
)
from app.services.activity_service import activity_service
from app.services.decision_service import decision_service, signal
from app.services.document_service import consent_for_scope

logger = logging.getLogger("wipit.understanding")

MAX_BATCH_CHARS = 12000
LOCAL_BATCH_CHARS = 3500   # small local models must answer within the output cap
DUPLICATE_JACCARD = 0.8


# ----------------------------------------------------------------------------- scope helpers

@dataclass(frozen=True)
class Scope:
    project_id: Optional[str] = None
    draft_id: Optional[str] = None

    def __post_init__(self):
        if bool(self.project_id) == bool(self.draft_id):
            raise ValueError("Provide exactly one of project_id or draft_id.")

    def filter(self, query, model):
        return query.filter(model.project_id == self.project_id) if self.project_id else \
            query.filter(model.draft_id == self.draft_id)

    def fields(self) -> Dict[str, Optional[str]]:
        return {"project_id": self.project_id, "draft_id": self.draft_id}


def _draft_data(db: Session, scope: Scope) -> Dict[str, Any]:
    if not scope.draft_id:
        return {}
    draft = db.query(ProjectDraft).filter(ProjectDraft.id == scope.draft_id).first()
    if not draft:
        raise LookupError("Onboarding draft not found")
    return draft.draft_data or {}


def _tokens(text: str) -> Set[str]:
    return {w for w in re.findall(r"[a-z0-9]{3,}", normalize(text))}


def _plain_reasons(error: AIUnavailable) -> List[str]:
    """Why no model answered, in words a PM can act on."""
    out = []
    for a in getattr(error, "attempts", []) or []:
        outcome = str(a.get("outcome", ""))
        name = a.get("provider", "model")
        if "consent" in outcome:
            out.append(f"{name}: not allowed for this project (cloud processing of documents is off)")
        elif "timed out" in outcome:
            out.append(f"{name}: too slow (timed out)")
        elif "invalid output" in outcome:
            out.append(f"{name}: returned output WIPIT could not use")
        elif "rate" in outcome.lower() or "quota" in outcome.lower():
            out.append(f"{name}: rate limit or daily quota reached")
        else:
            out.append(f"{name}: {outcome[:120]}")
    return out


# ----------------------------------------------------------------------------- service

class UnderstandingService:
    # ================================================================== Pass A
    def extract_requirements(self, db: Session, scope: Scope, router=None) -> Dict[str, Any]:
        router = router or get_router()
        docs = scope.filter(db.query(Document), Document).filter(Document.status == "ACCEPTED").all()
        if not docs:
            raise ValueError("No accepted documents to analyse. Upload a document first.")

        sections: List[Tuple[DocumentSection, Document]] = [
            (s, d) for d in docs for s in d.sections if s.included and s.role != "NON_REQUIREMENT"
        ]
        if not sections:
            raise ValueError("All sections are excluded. Include at least one section.")
        by_short = {f"sec_{s.id[:8]}": (s, d) for s, d in sections}

        self._supersede_unconfirmed(db, scope)
        consent = consent_for_scope(db, scope.project_id, scope.draft_id)
        extracted: List[Tuple[ExtractedRequirement, str]] = []   # (item, engine)
        questions: List[Tuple[Any, str]] = []
        meta: Dict[str, Any] = {"engine": "HEURISTIC", "provider": "none", "model": None, "data_egress": False}
        model_ok = True
        fallback_reasons: List[str] = []

        batch_chars = self._batch_chars(router, consent)
        for batch in self._batches(sections, batch_chars):
            if model_ok:
                try:
                    result = self._extract_batch(router, batch, consent, retry_note="")
                    items = list(result.data.requirements)
                    # §6.1.3 step 4: ONE retry for quotes that could not be found verbatim.
                    unverified = [r for r in items if self._locate(r, by_short)[2].verification == "UNVERIFIED"]
                    if unverified:
                        note = ("These quotes were not found verbatim in their section: "
                                + "; ".join(f'"{r.quote[:120]}"' for r in unverified[:15])
                                + ". Quote exactly from the section text or remove the requirement.\n\n")
                        try:
                            retry = self._extract_batch(router, batch, consent, retry_note=note)
                            fixed = [r for r in retry.data.requirements
                                     if self._locate(r, by_short)[2].verification != "UNVERIFIED"]
                            fixed_tokens = [_tokens(r.statement) for r in fixed]
                            still_unverified = [
                                r for r in unverified
                                if not any(t and len(t & _tokens(r.statement)) / len(t | _tokens(r.statement)) >= DUPLICATE_JACCARD
                                           for t in fixed_tokens)
                            ]
                            # Unverified items that were not fixed stay, in the "couldn't verify" group.
                            items = [r for r in items if r not in unverified] + fixed + still_unverified
                        except AIUnavailable:
                            pass
                    extracted += [(r, "LLM") for r in items]
                    questions += [(q, "LLM") for q in result.data.open_questions]
                    meta = result.decision_meta()
                    continue
                except AIUnavailable as e:
                    logger.info("Requirement extraction falling back to rules: %s", e)
                    model_ok = False
                    fallback_reasons = _plain_reasons(e)
            fallback = extract_requirement_sentences([(f"sec_{s.id[:8]}", s.heading, s.text) for s, _ in batch])
            extracted += [(r, "HEURISTIC") for r in fallback]

        created = self._store_requirements(db, scope, extracted, by_short, meta)
        stored_questions = self._store_questions(db, scope, questions, by_short, meta)
        merged = self._merge_duplicates(db, scope)
        db.commit()

        counts = {"VERIFIED": 0, "VERIFIED_FUZZY": 0, "UNVERIFIED": 0}
        for r in created:
            counts[r.verification] = counts.get(r.verification, 0) + 1
        summary = {
            "requirements": len(created), "verified": counts["VERIFIED"], "verified_fuzzy": counts["VERIFIED_FUZZY"],
            "unverified": counts["UNVERIFIED"], "open_questions": len(stored_questions), "merged_duplicates": merged,
            "engine": "LLM" if model_ok else ("MIXED" if any(e == "LLM" for _, e in extracted) else "HEURISTIC"),
            "fallback_reasons": fallback_reasons,
        }
        self._event(db, scope, "requirements_extracted", summary)
        return summary

    @staticmethod
    def _batch_chars(router, consent) -> int:
        """Large batches for capable (cloud) models; small ones when a local model will do the work."""
        try:
            for name in router.route("req_extract"):
                provider = router.providers[name]
                caps = provider.caps()
                if not caps.is_local and not (consent or {}).get("cloud_documents_allowed"):
                    continue
                if not provider.is_available():
                    continue
                return LOCAL_BATCH_CHARS if caps.is_local else min(MAX_BATCH_CHARS, caps.context_tokens * 2)
        except (AttributeError, KeyError, TypeError):
            pass  # test doubles without provider introspection
        return MAX_BATCH_CHARS

    def _batches(self, sections, max_chars: int = MAX_BATCH_CHARS):
        batch, size = [], 0
        for item in sections:
            length = len(item[0].text) + 80
            if batch and size + length > max_chars:
                yield batch
                batch, size = [], 0
            batch.append(item)
            size += length
        if batch:
            yield batch

    def _extract_batch(self, router, batch, consent, retry_note: str):
        body = "\n\n".join(
            f"[sec_{s.id[:8]}] ## {s.heading or 'Untitled section'}\n{s.text}" for s, _ in batch
        )
        prompt = get_prompt("req_extract")
        return router.generate_json(
            "req_extract", system=prompt.system,
            user=prompt.render(sections=wrap_untrusted(body), retry_note=retry_note),
            schema=ExtractionOutput, consent=consent, temperature=0.1,
            # A background job: wait for a rate-limit slot rather than dropping to the rule-based engine.
            wait_for_rate_limit=True,
        )

    @staticmethod
    def _source(section) -> str:
        """What a quote may come from: the section's heading (models often quote it) and its text."""
        return f"{section.heading}\n{section.text}" if section.heading else section.text

    def _locate(self, item: ExtractedRequirement, by_short):
        """Return (section, document, check), searching other sections if the cited id is wrong."""
        if item.section_id in by_short:
            s, d = by_short[item.section_id]
            check = verify_quote(item.quote, self._source(s))
            if check.verification != "UNVERIFIED":
                return s, d, check
        for s, d in by_short.values():
            check = verify_quote(item.quote, self._source(s))
            if check.verification != "UNVERIFIED":
                return s, d, check
        s, d = by_short.get(item.section_id, next(iter(by_short.values())))
        return s, d, verify_quote(item.quote, self._source(s))

    def _next_key_number(self, db: Session, scope: Scope, prefix: str = "R-") -> int:
        keys = [k for (k,) in scope.filter(db.query(Requirement.key), Requirement).all()]
        nums = [int(k.split("-", 1)[1]) for k in keys if k and k.startswith(prefix) and k.split("-", 1)[1].isdigit()]
        return max(nums, default=0) + 1

    def _store_requirements(self, db, scope, extracted, by_short, meta) -> List[Requirement]:
        created: List[Requirement] = []
        n = self._next_key_number(db, scope)
        seen_quotes: Set[str] = set()
        for item, engine in extracted:
            norm = normalize(item.quote)
            if norm in seen_quotes:
                continue
            seen_quotes.add(norm)
            section, document, check = self._locate(item, by_short)
            role = "CONTEXT" if document.use_as == "CONTEXT" else "REQUIREMENTS"
            req = Requirement(
                key=f"R-{n}", statement=plain_text(item.statement.strip()), kind=item.kind, priority_hint=item.priority_hint,
                module=(item.module or section.heading or "General")[:120], status="PROPOSED",
                document_id=document.id, section_id=section.id, quote=item.quote.strip(),
                verification=check.verification, verification_ratio=check.ratio, matched_span=check.matched_span,
                source_role=role, **scope.fields(),
            )
            db.add(req)
            db.flush()
            n += 1
            decision_meta = meta if engine == "LLM" else {"engine": "HEURISTIC", "provider": "none", "model": None,
                                                           "data_egress": False}
            decision = decision_service.create(
                db, kind="REQUIREMENT_EXTRACTION", subject_type="REQUIREMENT", subject_id=req.id,
                inputs={"document_id": document.id, "section_id": section.id, "section": section.heading},
                sources=[{
                    "type": "doc", "document_id": document.id, "section_id": section.id,
                    "label": f"{document.filename or 'Pasted text'} · {section.heading or 'section ' + str(section.ordinal + 1)}",
                    "page": section.page_start, "quote": item.quote.strip(), "verification": check.verification,
                }],
                signals=[
                    signal("quote_verification", check.ratio, None,
                           {"VERIFIED": "Quote found verbatim in the source section",
                            "VERIFIED_FUZZY": "Quote found with minor differences",
                            "UNVERIFIED": "Quote NOT found in the source: treat with caution"}[check.verification]),
                    signal("source_document_role", 1.0 if role == "REQUIREMENTS" else 0.5, None,
                           "From a requirements document" if role == "REQUIREMENTS"
                           else "From context material (e.g. meeting notes): lower confidence"),
                ],
                output={"key": req.key, "statement": req.statement, "kind": req.kind, "module": req.module,
                        "priority_hint": req.priority_hint},
                confidence=None, confidence_method="quote_verification",
                prompt_id=REQ_EXTRACT_PROMPT.id if engine == "LLM" else None,
                prompt_version=REQ_EXTRACT_PROMPT.version if engine == "LLM" else None,
                status="PROPOSED", **scope.fields(), **decision_meta,
            )
            req.decision_id = decision.id
            created.append(req)
        return created

    def _store_questions(self, db, scope, questions, by_short, meta) -> List[OpenQuestion]:
        stored = []
        seen: Set[str] = set()
        for q, _engine in questions:
            norm = normalize(q.text)
            if norm in seen:
                continue
            seen.add(norm)
            section_doc = by_short.get(q.section_id or "")
            oq = OpenQuestion(
                text=plain_text(q.text.strip()), why_it_matters=plain_text(q.why_it_matters), severity=q.severity, status="OPEN",
                section_id=section_doc[0].id if section_doc else None,
                document_id=section_doc[1].id if section_doc else None, **scope.fields(),
            )
            db.add(oq)
            db.flush()
            decision = decision_service.create(
                db, kind="OPEN_QUESTION", subject_type="QUESTION", subject_id=oq.id,
                sources=[{"type": "doc", "document_id": oq.document_id, "section_id": oq.section_id,
                          "label": section_doc[0].heading if section_doc else None}] if section_doc else [],
                output={"text": oq.text, "severity": oq.severity, "why_it_matters": oq.why_it_matters,
                        "summary": oq.text},
                prompt_id=REQ_EXTRACT_PROMPT.id, prompt_version=REQ_EXTRACT_PROMPT.version,
                status="PROPOSED", **scope.fields(), **meta,
            )
            oq.decision_id = decision.id
            stored.append(oq)
        return stored

    def _merge_duplicates(self, db: Session, scope: Scope) -> int:
        """Same module + near-identical wording -> merge into the best-verified survivor (undoable)."""
        reqs = scope.filter(db.query(Requirement), Requirement).filter(Requirement.status == "PROPOSED").all()
        rank = {"VERIFIED": 0, "VERIFIED_FUZZY": 1, "UNVERIFIED": 2}
        reqs.sort(key=lambda r: (rank.get(r.verification, 3), r.key))
        merged = 0
        survivors: List[Tuple[Requirement, Set[str]]] = []
        for r in reqs:
            tokens = _tokens(r.statement)
            match = None
            for s, s_tokens in survivors:
                if (s.module or "").lower() == (r.module or "").lower() and tokens and s_tokens:
                    if len(tokens & s_tokens) / len(tokens | s_tokens) >= DUPLICATE_JACCARD:
                        match = s
                        break
            if not match:
                survivors.append((r, tokens))
                continue
            r.status, r.merged_into_id = "MERGED", match.id
            match.extra_citations = list(match.extra_citations or []) + [{
                "requirement_key": r.key, "document_id": r.document_id, "section_id": r.section_id,
                "quote": r.quote, "verification": r.verification,
            }]
            decision_service.create(
                db, kind="REQUIREMENT_MERGE", subject_type="REQUIREMENT", subject_id=match.id,
                signals=[signal("wording_overlap", len(tokens & _tokens(match.statement)) /
                                max(1, len(tokens | _tokens(match.statement))), None,
                                "Share of words the two statements have in common (same module)")],
                output={"survivor": match.key, "merged": r.key, "summary": f"{r.key} merged into {match.key}"},
                engine="DETERMINISTIC", status="APPLIED", **scope.fields(),
            )
            merged += 1
        return merged

    def _supersede_unconfirmed(self, db: Session, scope: Scope) -> None:
        """Re-running extraction replaces everything the PM hasn't confirmed or answered."""
        stale = scope.filter(db.query(Requirement), Requirement).filter(
            Requirement.status.in_(["PROPOSED", "MERGED"])).all()
        stale_questions = scope.filter(db.query(OpenQuestion), OpenQuestion).filter(OpenQuestion.status == "OPEN").all()
        decision_ids = [r.decision_id for r in stale + stale_questions if r.decision_id]
        if decision_ids:
            db.query(AIDecision).filter(AIDecision.id.in_(decision_ids)).update(
                {AIDecision.status: "SUPERSEDED"}, synchronize_session=False)
        for row in stale + stale_questions:
            db.delete(row)
        db.flush()

    # ================================================================== Checkpoint A actions
    def confirm_verified(self, db: Session, scope: Scope, actor: Optional[str] = None) -> int:
        reqs = scope.filter(db.query(Requirement), Requirement).filter(
            Requirement.status == "PROPOSED", Requirement.verification.in_(["VERIFIED", "VERIFIED_FUZZY"])).all()
        for r in reqs:
            self._set_requirement_status(db, r, "CONFIRMED", actor)
        db.commit()
        return len(reqs)

    def _set_requirement_status(self, db, req: Requirement, status: str, actor=None, edited: Optional[Dict] = None):
        req.status = status
        if req.decision_id:
            decision = db.query(AIDecision).filter(AIDecision.id == req.decision_id).first()
            if decision and decision.status == "PROPOSED":
                action = "REJECT" if status == "REJECTED" else ("EDIT" if edited else "ACCEPT")
                decision_service.mark(db, decision, action, actor=actor, edited_output=edited)

    def update_requirement(self, db: Session, req_id: str, changes: Dict[str, Any], actor=None) -> Requirement:
        req = db.query(Requirement).filter(Requirement.id == req_id).first()
        if not req:
            raise LookupError("Requirement not found")
        edited = {k: v for k, v in changes.items() if k in ("statement", "module", "kind", "priority_hint") and v is not None}
        for k, v in edited.items():
            setattr(req, k, v)
        status = changes.get("status")
        if status:
            if status not in ("CONFIRMED", "REJECTED", "PROPOSED"):
                raise ValueError("status must be CONFIRMED, REJECTED or PROPOSED")
            self._set_requirement_status(db, req, status, actor, edited or None)
        db.commit()
        db.refresh(req)
        return req

    def unmerge(self, db: Session, req_id: str) -> Requirement:
        req = db.query(Requirement).filter(Requirement.id == req_id, Requirement.status == "MERGED").first()
        if not req:
            raise LookupError("Merged requirement not found")
        survivor = db.query(Requirement).filter(Requirement.id == req.merged_into_id).first()
        if survivor:
            survivor.extra_citations = [c for c in (survivor.extra_citations or []) if c.get("requirement_key") != req.key]
        req.status, req.merged_into_id = "PROPOSED", None
        db.commit()
        db.refresh(req)
        return req

    def update_question(self, db: Session, question_id: str, status: str, answer: Optional[str], actor=None) -> OpenQuestion:
        q = db.query(OpenQuestion).filter(OpenQuestion.id == question_id).first()
        if not q:
            raise LookupError("Question not found")
        if status not in ("OPEN", "ANSWERED", "DISMISSED"):
            raise ValueError("status must be OPEN, ANSWERED or DISMISSED")
        if status == "ANSWERED" and not (answer or "").strip():
            raise ValueError("An answer is required")
        q.status, q.answer = status, (answer or None)
        if q.decision_id and status != "OPEN":
            decision = db.query(AIDecision).filter(AIDecision.id == q.decision_id).first()
            if decision and decision.status == "PROPOSED":
                decision_service.mark(db, decision, "ACCEPT" if status == "ANSWERED" else "REJECT", actor=actor,
                                      note=answer)
        db.commit()
        db.refresh(q)
        return q

    # ================================================================== Pass B
    def decompose(self, db: Session, scope: Scope, requirement_keys: Optional[List[str]] = None, router=None) -> Dict[str, Any]:
        router = router or get_router()
        confirmed = scope.filter(db.query(Requirement), Requirement).filter(Requirement.status == "CONFIRMED").all()
        if requirement_keys:
            confirmed = [r for r in confirmed if r.key in set(requirement_keys)]
        if not confirmed:
            raise ValueError("Confirm at least one requirement before generating tasks.")
        if not requirement_keys:
            self._supersede_proposals(db, scope)

        ctx = self._context(db, scope)
        existing_titles = [t for (t,) in scope.filter(db.query(TaskProposal.title), TaskProposal).filter(
            TaskProposal.status != "REJECTED").all()]
        if scope.project_id:
            existing_titles += [t for (t,) in db.query(Task.title).filter(Task.project_id == scope.project_id).all()]
        consent = consent_for_scope(db, scope.project_id, scope.draft_id)

        by_module: Dict[str, List[Requirement]] = {}
        for r in confirmed:
            by_module.setdefault(r.module or "General", []).append(r)

        created: List[Tuple[TaskProposal, Any, Dict[str, Any], List[str]]] = []
        model_ok, engine_used = True, "LLM"
        ordinal = scope.filter(db.query(TaskProposal), TaskProposal).count()
        for module, reqs in by_module.items():
            keys = {r.key for r in reqs}
            tasks, meta = None, None
            if model_ok:
                try:
                    tasks, meta = self._decompose_module(router, module, reqs, ctx, consent, keys)
                except AIUnavailable as e:
                    logger.info("Decomposition falling back to one-task-per-requirement: %s", e)
                    model_ok, engine_used = False, "HEURISTIC"
            if tasks is None:
                section_ids = {r.section_id for r in reqs if r.section_id}
                sections = {s.id: (s.heading or "", s.text or "") for s in
                            db.query(DocumentSection).filter(DocumentSection.id.in_(section_ids)).all()} if section_ids else {}
                tasks = tasks_from_requirements(reqs, sections)
                meta = {"engine": "HEURISTIC", "provider": "none", "model": None, "data_egress": False}

            validated = validate_tasks(tasks, keys, existing_titles, repo_root=ctx["repo_root"])
            existing_titles += [v.task.title for v in validated]
            title_to_proposal: Dict[str, TaskProposal] = {}
            for v in validated:
                issues = list(v.issues)
                if meta["engine"] == "HEURISTIC":
                    issues.append("Planned without an AI model: check the title and acceptance criteria"
                                  if len(v.task.acceptance_criteria) >= 2 else
                                  "Fallback task (no AI model): review the title and add acceptance criteria")
                proposal = TaskProposal(
                    title=plain_text(v.task.title.strip()), description=plain_text(v.task.description), module=module,
                    requirement_keys=v.requirement_keys, acceptance_criteria=[plain_text(c) for c in v.task.acceptance_criteria],
                    skill_tags=v.task.skill_tags, expected_paths=v.task.expected_paths, size=v.task.size,
                    priority=v.task.priority, target_role=v.task.target_role, split_rationale=plain_text(v.task.split_rationale or "") or v.task.split_rationale,
                    issues=issues, source="REQUIREMENTS", status="PROPOSED", ordinal=ordinal, **scope.fields(),
                )
                ordinal += 1
                db.add(proposal)
                db.flush()
                title_to_proposal[proposal.title] = proposal
                created.append((proposal, v, meta, [r.key for r in reqs if r.key in v.requirement_keys]))
            for proposal, v, _, _ in created[-len(validated):] if validated else []:
                proposal.depends_on = [title_to_proposal[t].id for t in v.depends_on_titles if t in title_to_proposal]

        req_by_key = {r.key: r for r in confirmed}
        for proposal, v, meta, linked in created:
            decision = decision_service.create(
                db, kind="TASK_DECOMPOSITION", subject_type="PROPOSAL", subject_id=proposal.id,
                inputs={"module": proposal.module, "requirement_keys": proposal.requirement_keys},
                sources=[{"type": "requirement", "id": req_by_key[k].id, "label": f"{k}: {req_by_key[k].statement}",
                          "quote": req_by_key[k].quote, "verification": req_by_key[k].verification}
                         for k in linked if k in req_by_key],
                signals=[signal("requirement_links", 1.0 if linked else 0.0, None,
                                f"Implements {', '.join(linked) or 'no confirmed requirement (untraced)'}"),
                         signal("structural_checks", 0.0 if proposal.issues else 1.0, None,
                                "; ".join(proposal.issues) or "Passed all structural checks")],
                output={"title": proposal.title, "split_rationale": proposal.split_rationale,
                        "acceptance_criteria": proposal.acceptance_criteria, "size": proposal.size,
                        "expected_paths": v.path_notes or proposal.expected_paths},
                prompt_id=DECOMPOSE_PROMPT.id if meta["engine"] == "LLM" else None,
                prompt_version=DECOMPOSE_PROMPT.version if meta["engine"] == "LLM" else None,
                status="PROPOSED", **scope.fields(), **meta,
            )
            proposal.decision_id = decision.id

        self.suggest_assignments(db, scope, [p for p, *_ in created], ctx=ctx)
        db.commit()
        if engine_used == "HEURISTIC" and any(m["engine"] == "LLM" for _, _, m, _ in created):
            engine_used = "MIXED"
        summary = {"proposals": len(created), "engine": engine_used, "coverage": self.coverage(db, scope)}
        self._event(db, scope, "backlog_generated", {"proposals": len(created), "engine": engine_used})
        return summary

    def _decompose_module(self, router, module, reqs, ctx, consent, keys):
        prompt = get_prompt("decompose")
        lines = "\n".join(f"- {r.key}: {r.statement}" for r in reqs)
        render = lambda note: prompt.render(  # noqa: E731
            archetype=ctx["archetype"], stack=", ".join(ctx["stack"]) or "unknown", roles=", ".join(ctx["roles"]) or "unknown",
            answers=ctx["answers"] or "(none)", module=module, requirements=lines, retry_note=note,
        )
        result = router.generate_json("decompose", system=prompt.system, user=render(""),
                                      schema=DecompositionOutput, consent=consent, temperature=0.2,
                                      wait_for_rate_limit=True)
        tasks = result.data.tasks
        problems = hard_problems(tasks, keys)
        if problems:
            note = "Your previous answer had problems:\n- " + "\n- ".join(problems[:15]) + "\nFix them.\n\n"
            try:
                retry = router.generate_json("decompose", system=prompt.system, user=render(note),
                                             schema=DecompositionOutput, consent=consent, temperature=0.1,
                                             wait_for_rate_limit=True)
                if len(hard_problems(retry.data.tasks, keys)) < len(problems):
                    tasks, result = retry.data.tasks, retry
            except AIUnavailable:
                pass
        return tasks, result.decision_meta()

    def _supersede_proposals(self, db: Session, scope: Scope) -> None:
        stale = scope.filter(db.query(TaskProposal), TaskProposal).filter(
            TaskProposal.status == "PROPOSED", TaskProposal.pm_added == False).all()  # noqa: E712
        ids = [x for p in stale for x in (p.decision_id, p.assignment_decision_id) if x]
        if ids:
            db.query(AIDecision).filter(AIDecision.id.in_(ids)).update({AIDecision.status: "SUPERSEDED"},
                                                                      synchronize_session=False)
        for p in stale:
            db.delete(p)
        db.flush()

    def _context(self, db: Session, scope: Scope) -> Dict[str, Any]:
        answered = scope.filter(db.query(OpenQuestion), OpenQuestion).filter(OpenQuestion.status == "ANSWERED").all()
        answers = "\n".join(f"- Q: {q.text}\n  A: {q.answer}" for q in answered)
        members = self.members(db, scope)
        repo_root, stack, archetype = None, [], "CUSTOM"
        if scope.project_id:
            project = db.query(Project).filter(Project.id == scope.project_id).first()
            archetype = (project.archetype if project else None) or "CUSTOM"
            link = db.query(ProjectRepository).filter(ProjectRepository.project_id == scope.project_id,
                                                      ProjectRepository.is_primary == True).first()  # noqa: E712
            if link and link.repository:
                repo_root = link.repository.local_path
        else:
            data = _draft_data(db, scope)
            archetype = (data.get("basics") or {}).get("archetype") or "CUSTOM"
            codebase = data.get("codebase") or {}
            stack = list(codebase.get("detected_stack") or [])
            candidate = codebase.get("resolved_path") or codebase.get("path_or_url")
            if candidate and Path(str(candidate)).is_dir():
                repo_root = str(candidate)
        if repo_root and not stack:
            try:
                from app.core.git_ops import detect_tech_stack
                stack = list(detect_tech_stack(repo_root)[0] or [])
            except Exception:
                stack = []
        return {"answers": answers, "members": members, "roles": sorted({m.role for m in members}),
                "repo_root": repo_root, "stack": stack, "archetype": archetype}

    # ================================================================== assignment (§7)
    def members(self, db: Session, scope: Scope) -> List[Member]:
        if scope.project_id:
            rows = (db.query(User, ProjectMember).join(ProjectMember, ProjectMember.user_id == User.id)
                    .filter(ProjectMember.project_id == scope.project_id, User.is_active == True).all())  # noqa: E712
            out = []
            for user, pm in rows:
                identities = {user.email.lower()} | {
                    i.identity_value.lower() for i in db.query(GitIdentity).filter(GitIdentity.user_id == user.id).all()}
                skills = {s.name.lower() for s, us in db.query(Skill, UserSkill).join(UserSkill, UserSkill.skill_id == Skill.id)
                          .filter(UserSkill.user_id == user.id, UserSkill.confirmed == True).all()}  # noqa: E712
                capacity = None
                if pm.capacity_pts_per_week:
                    capacity = pm.capacity_pts_per_week * (pm.allocation_pct or 100) / 100.0
                open_tasks = db.query(Task).filter(Task.project_id == scope.project_id, Task.assigned_to == user.id,
                                                   Task.status.in_(("TO_DO", "IN_REVIEW"))).count()
                out.append(Member(ref=user.id, name=user.name, role=pm.project_role or user.role or "FULLSTACK",
                                  identities=identities, skills=skills, capacity_points=capacity,
                                  open_points=open_tasks * 3.0, seniority=getattr(user, "seniority", None)))
            return out
        roster = _draft_data(db, scope).get("roster") or []
        out = []
        for m in roster:
            email = (m.get("email") or "").strip().lower()
            if not email:
                continue
            identities = {email} | {e.strip().lower() for e in (m.get("extra_emails") or []) if e}
            if m.get("git_alias"):
                identities.add(str(m["git_alias"]).strip().lower())
            out.append(Member(ref=email, name=m.get("name") or email, role=(m.get("role") or "FULLSTACK").upper(),
                              identities=identities))
        return out

    def suggest_assignments(self, db: Session, scope: Scope, proposals: List[TaskProposal], ctx=None) -> int:
        ctx = ctx or self._context(db, scope)
        members: List[Member] = ctx["members"]
        if not proposals or not members:
            return 0
        ownership = compute_path_ownership(ctx["repo_root"]) if ctx["repo_root"] else {}
        specs = [TaskSpec(title=p.title, target_role=p.target_role, skill_tags=p.skill_tags or [],
                          expected_paths=p.expected_paths or [], size=p.size or "M", priority=p.priority or "MEDIUM")
                 for p in proposals]
        for suggestion in assign_batch(specs, members, ownership):
            p = proposals[suggestion.task_index]
            chosen = suggestion.chosen
            alternatives = [
                {"option": r.member.name, "name": r.member.name, "score": r.score,
                 "why_not": self._why_not(r, chosen)}
                for r in suggestion.ranked if not chosen or r.member.ref != chosen.member.ref
            ][:3]
            decision = decision_service.create(
                db, kind="ASSIGNMENT", subject_type="PROPOSAL", subject_id=p.id,
                inputs={"task": p.title, "target_role": p.target_role, "expected_paths": p.expected_paths,
                        "members_considered": len(suggestion.ranked)},
                signals=chosen.signals if chosen else (suggestion.ranked[0].signals if suggestion.ranked else []),
                output={"assignee_ref": chosen.member.ref if chosen else None,
                        "assignee_name": chosen.member.name if chosen else None,
                        "title": p.title, "note": suggestion.note,
                        "summary": (f"Suggested {chosen.member.name}" if chosen else suggestion.note)},
                alternatives=alternatives, confidence=chosen.score if chosen else None,
                confidence_method="weighted_factors_v1", engine="DETERMINISTIC", status="PROPOSED",
                **scope.fields(),
            )
            p.assignee_ref = chosen.member.ref if chosen else None
            p.assignee_name = chosen.member.name if chosen else None
            p.assignment_decision_id = decision.id
        return len(proposals)

    def resuggest_owners(self, db: Session, scope: Scope) -> Dict[str, Any]:
        """Suggest owners again after the team changed, without re-planning anything.

        Tasks, criteria and requirement links are untouched. An owner a person decided is kept: one they
        picked or cleared (assignment decision EDITED/ACCEPTED), or set by hand without a suggestion. Only
        machine suggestions that nobody acted on, and tasks with no owner at all, are recomputed.
        """
        proposals = scope.filter(db.query(TaskProposal), TaskProposal).filter(
            TaskProposal.status.notin_(["REJECTED", "COMMITTED"])).all()
        decisions = {d.id: d for d in db.query(AIDecision).filter(
            AIDecision.id.in_([p.assignment_decision_id for p in proposals if p.assignment_decision_id])).all()}

        def decided_by_person(p: TaskProposal) -> bool:
            d = decisions.get(p.assignment_decision_id) if p.assignment_decision_id else None
            if d is not None:
                return d.status in ("ACCEPTED", "EDITED")
            return bool(p.assignee_ref)

        kept = [p for p in proposals if decided_by_person(p)]
        redo = [p for p in proposals if not decided_by_person(p)]
        ctx = self._context(db, scope)
        if not ctx["members"]:
            return {"updated": 0, "kept": len(kept), "unassigned": sum(1 for p in proposals if not p.assignee_ref),
                    "members": 0}
        stale = [decisions[p.assignment_decision_id] for p in redo if p.assignment_decision_id in decisions]
        for d in stale:
            if d.status == "PROPOSED":
                d.status = "SUPERSEDED"
        self.suggest_assignments(db, scope, redo, ctx=ctx)
        db.commit()
        unassigned = sum(1 for p in proposals if not p.assignee_ref)
        self._event(db, scope, "owners_resuggested", {"updated": len(redo), "kept": len(kept), "unassigned": unassigned})
        return {"updated": len(redo), "kept": len(kept), "unassigned": unassigned, "members": len(ctx["members"])}

    @staticmethod
    def _why_not(r, chosen) -> str:
        if not chosen:
            return "below the minimum match score"
        weakest = min((s for s in r.signals if s["value"] is not None), key=lambda s: s["value"], default=None)
        return f"lower {weakest['name'].replace('_', ' ')}" if weakest else "less data available"

    # ================================================================== coverage & commit
    def coverage(self, db: Session, scope: Scope) -> Dict[str, Any]:
        reqs = scope.filter(db.query(Requirement), Requirement).filter(Requirement.status == "CONFIRMED").all()
        proposals = scope.filter(db.query(TaskProposal), TaskProposal).filter(TaskProposal.status != "REJECTED").all()
        covered: Set[str] = set()
        for p in proposals:
            covered.update(p.requirement_keys or [])
        untraced = [p for p in proposals if not (p.requirement_keys or []) and not p.pm_added and p.source == "REQUIREMENTS"]
        blocking = scope.filter(db.query(OpenQuestion), OpenQuestion).filter(
            OpenQuestion.status == "OPEN", OpenQuestion.severity == "BLOCKING").count()
        uncovered = [r for r in reqs if r.key not in covered]
        total = len(reqs)
        return {
            "confirmed_requirements": total,
            "covered": total - len(uncovered),
            "percent": round(100.0 * (total - len(uncovered)) / total, 1) if total else None,
            "uncovered": [{"id": r.id, "key": r.key, "statement": r.statement} for r in uncovered],
            "untraced_proposals": [{"id": p.id, "title": p.title} for p in untraced],
            "blocking_questions_open": blocking,
            "ready_to_commit": not uncovered and not untraced and blocking == 0 and bool(proposals),
        }

    def materialize(self, db: Session, scope: Scope, project: Project, resolve_assignee) -> List[str]:
        """
        Create Tasks from accepted proposals (no commit). `resolve_assignee(ref) -> user_id | None`.
        Raises ValueError if coverage gates are not met (§6.2.4).
        """
        cov = self.coverage(db, scope)
        if cov["blocking_questions_open"]:
            raise ValueError(f"{cov['blocking_questions_open']} blocking question(s) must be answered or dismissed first.")
        if cov["untraced_proposals"]:
            titles = ", ".join(p["title"] for p in cov["untraced_proposals"][:5])
            raise ValueError(f"Link these tasks to a requirement or mark them PM-added first: {titles}")
        proposals = scope.filter(db.query(TaskProposal), TaskProposal).filter(
            TaskProposal.status == "PROPOSED").order_by(TaskProposal.ordinal).all()
        reqs = {r.key: r for r in scope.filter(db.query(Requirement), Requirement).all()}
        created: Dict[str, Task] = {}
        for p in proposals:
            task = Task(
                project_id=project.id, title=p.title, description=p.description or "",
                acceptance_criteria=json.dumps(p.acceptance_criteria or []),
                priority=p.priority or "MEDIUM", status="TO_DO",
                assigned_to=resolve_assignee(p.assignee_ref) if p.assignee_ref else None,
                expected_paths=json.dumps(p.expected_paths or []),
            )
            db.add(task)
            db.flush()
            created[p.id] = task
            p.status, p.task_id = "COMMITTED", task.id
            for key in p.requirement_keys or []:
                if key in reqs:
                    db.add(RequirementTaskLink(requirement_id=reqs[key].id, task_id=task.id))
            for decision_id, kind in ((p.decision_id, "ACCEPT"), (p.assignment_decision_id, "ACCEPT")):
                decision = db.query(AIDecision).filter(AIDecision.id == decision_id).first() if decision_id else None
                if decision and decision.status == "PROPOSED":
                    decision_service.mark(db, decision, kind, note="Accepted when the backlog was committed")
        for p in proposals:
            deps = [created[d].id for d in (p.depends_on or []) if d in created]
            if deps:
                created[p.id].blocked_by = json.dumps(deps)
                for dep_id in deps:
                    blocker = next(t for t in created.values() if t.id == dep_id)
                    blocker.blocks = json.dumps(sorted(set(json.loads(blocker.blocks or "[]")) | {created[p.id].id}))
        return [t.id for t in created.values()]

    def commit_backlog(self, db: Session, project_id: str) -> List[str]:
        project = db.query(Project).filter(Project.id == project_id).first()
        if not project:
            raise LookupError("Project not found")
        ids = self.materialize(db, Scope(project_id=project_id), project, resolve_assignee=lambda ref: ref)
        db.commit()
        from app.services.job_worker import job_worker
        if ids:
            job_worker.enqueue(db, job_type="EMBED_TASKS", payload={"task_ids": ids}, project_id=project_id)
        self._event(db, Scope(project_id=project_id), "backlog_committed", {"tasks": len(ids)})
        return ids

    @staticmethod
    def reparent_draft(db: Session, draft_id: str, project_id: str) -> None:
        for model in (Requirement, OpenQuestion, TaskProposal):
            db.query(model).filter(model.draft_id == draft_id).update({model.project_id: project_id},
                                                                     synchronize_session=False)

    @staticmethod
    def _event(db: Session, scope: Scope, event_type: str, data: Dict[str, Any]) -> None:
        try:
            activity_service.record(db, event_type, "PROJECT", scope.project_id or scope.draft_id,
                                    project_id=scope.project_id, data={**data, "draft_id": scope.draft_id})
        except Exception as e:
            logger.warning("Could not record %s: %s", event_type, e)


understanding_service = UnderstandingService()
