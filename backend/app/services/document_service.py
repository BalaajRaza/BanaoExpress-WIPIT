"""
Document ingestion workflow (improve02 §5).

ingest()   - synchronous, deterministic guardrails (no model call). Rejections return immediately with a
             specific code + message. Accepted documents are sectioned and a classification job is queued.
classify() - background job: heuristic + model classification -> DOC_CLASSIFICATION AIDecision.
confirm()  - PM decision for NEEDS_CONFIRMATION documents (use as requirements / context only).
"""
import json
import logging
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy.orm import Session

from app.config import cloud_ai_on_by_default
from app.core.ai import AIUnavailable, get_router
from app.core.ai.prompts import get_prompt, wrap_untrusted
from app.core.ingestion import IngestionRejected, InspectedDocument, inspect_text, inspect_upload
from app.core.ingestion.classify import (
    DOC_CLASSIFY_PROMPT,
    ModelClassification,
    classification_sample,
    combine,
    heuristic_classify,
)
from app.core.ingestion.sectioning import Section
from app.models import AIDecision, Document, DocumentSection, Project, ProjectDraft
from app.services.activity_service import activity_service
from app.services.decision_service import decision_service, signal

logger = logging.getLogger("wipit.document_service")


def consent_for_scope(db: Session, project_id: Optional[str], draft_id: Optional[str]) -> Dict[str, bool]:
    """Cloud consent flags for a project, or for an onboarding draft (taken from its AI-usage step)."""
    if project_id:
        from app.services.settings_resolver import ProjectSettingsResolver
        project = db.query(Project).filter(Project.id == project_id).first()
        eff = ProjectSettingsResolver.resolve(project)
        return {"cloud_documents_allowed": eff.cloud_documents_allowed, "cloud_commits_allowed": eff.cloud_commits_allowed}
    if draft_id:
        draft = db.query(ProjectDraft).filter(ProjectDraft.id == draft_id).first()
        automation = ((draft.draft_data if draft else {}) or {}).get("automation") or {}
        default = cloud_ai_on_by_default()
        return {"cloud_documents_allowed": bool(automation.get("cloud_documents_allowed", default)),
                "cloud_commits_allowed": bool(automation.get("cloud_commits_allowed", default))}
    default = cloud_ai_on_by_default()
    return {"cloud_documents_allowed": default, "cloud_commits_allowed": default}


class DocumentService:
    # ------------------------------------------------------------------ ingest (deterministic)
    def ingest(
        self,
        db: Session,
        *,
        project_id: Optional[str] = None,
        draft_id: Optional[str] = None,
        data: Optional[bytes] = None,
        text: Optional[str] = None,
        filename: Optional[str] = None,
    ) -> Tuple[Document, Optional[IngestionRejected], bool]:
        """
        Returns (document, rejection, duplicate). On rejection the document row is stored with
        status=REJECTED so the PM can see what happened; nothing is queued and no model is called.
        """
        if bool(project_id) == bool(draft_id):
            raise ValueError("Provide exactly one of project_id or draft_id.")
        if project_id and not db.query(Project.id).filter(Project.id == project_id).first():
            raise LookupError("Project not found")
        if draft_id and not db.query(ProjectDraft.id).filter(ProjectDraft.id == draft_id).first():
            raise LookupError("Onboarding draft not found")

        source_kind = "PASTE" if data is None else "UPLOAD"
        try:
            inspected = inspect_text(text or "") if data is None else inspect_upload(data, filename or "")
        except IngestionRejected as rejection:
            raw = data if data is not None else (text or "").encode("utf-8")
            doc = Document(
                project_id=project_id, draft_id=draft_id, filename=filename, source_kind=source_kind,
                size_bytes=len(raw), status="REJECTED", rejection_code=rejection.code,
                rejection_message=rejection.message, stats={"detail": rejection.detail},
            )
            db.add(doc)
            db.commit()
            db.refresh(doc)
            return doc, rejection, False

        duplicate = self._find_duplicate(db, project_id, draft_id, inspected.sha256)
        if duplicate:
            return duplicate, None, True

        doc = self._store(db, inspected, project_id=project_id, draft_id=draft_id, filename=filename,
                          source_kind=source_kind)
        from app.services.job_worker import job_worker
        job = job_worker.enqueue(
            db, job_type="PARSE_DOCUMENT", payload={"document_id": doc.id}, project_id=project_id,
            dedupe_key=f"document:{doc.id}",
        )
        doc.job_id = job.id
        db.commit()
        db.refresh(doc)
        return doc, None, False

    @staticmethod
    def _find_duplicate(db, project_id, draft_id, sha256) -> Optional[Document]:
        query = db.query(Document).filter(Document.sha256 == sha256, Document.status != "REJECTED")
        query = query.filter(Document.project_id == project_id) if project_id else query.filter(Document.draft_id == draft_id)
        return query.first()

    @staticmethod
    def _store(db, inspected: InspectedDocument, *, project_id, draft_id, filename, source_kind) -> Document:
        sections: List[Section] = inspected.sections
        skipped = [s.heading or f"Section {s.ordinal + 1}" for s in sections if not s.included]
        stats = inspected.stats.as_dict()
        stats.update({
            "sections_total": len(sections),
            "sections_used": sum(1 for s in sections if s.included),
            "sections_skipped": skipped,
        })
        doc = Document(
            project_id=project_id, draft_id=draft_id, filename=filename, source_kind=source_kind,
            mime_detected=inspected.detected.mime, detected_label=inspected.detected.label,
            size_bytes=inspected.size_bytes, sha256=inspected.sha256, status="PROCESSING",
            stats=stats, injection_flags=inspected.injection_flags,
        )
        db.add(doc)
        db.flush()
        for s in sections:
            db.add(DocumentSection(
                document_id=doc.id, ordinal=s.ordinal, heading=(s.heading or None) and s.heading[:255],
                page_start=s.page_start, page_end=s.page_end, text=s.text, char_count=s.char_count,
                role=s.role, included=s.included,
            ))
        db.commit()
        db.refresh(doc)
        return doc

    # ------------------------------------------------------------------ classify (background job)
    def classify(self, db: Session, document_id: str, router=None) -> Document:
        doc = db.query(Document).filter(Document.id == document_id).first()
        if not doc:
            raise LookupError(f"Document '{document_id}' not found")
        sections = [
            Section(ordinal=s.ordinal, heading=s.heading, text=s.text, page_start=s.page_start,
                    page_end=s.page_end, role=s.role, included=s.included)
            for s in doc.sections
        ]
        full_text = "\n\n".join(s.text for s in sections)
        heur = heuristic_classify(full_text, (doc.stats or {}).get("words") or len(full_text.split()))

        model_verdict: Optional[ModelClassification] = None
        meta: Dict[str, Any] = {"engine": "HEURISTIC", "provider": "none", "model": None, "data_egress": False}
        model_note = "AI model unavailable; classified by deterministic rules only."
        router = router or get_router()
        try:
            prompt = get_prompt("doc_classify")
            result = router.generate_json(
                "doc_classify",
                system=prompt.system,
                user=prompt.render(document=wrap_untrusted(classification_sample(sections))),
                schema=ModelClassification,
                consent=consent_for_scope(db, doc.project_id, doc.draft_id),
                temperature=0.0,
            )
            model_verdict = result.data
            meta = {**result.decision_meta(), "engine": "HYBRID"}
            label = {"REQUIREMENTS": "a requirements document", "PARTIAL": "partly relevant material",
                     "NOT_A_SPEC": "not a requirements document"}[model_verdict.classification]
            kind = model_verdict.category.replace("_", " ")
            model_note = f"The AI model judged this {label}" + (f" ({kind})." if kind not in ("other", "requirements") else ".")
        except AIUnavailable as e:
            logger.info("Document %s classified without a model: %s", doc.id, e)

        verdict = combine(heur, model_verdict)
        if verdict["agreement"] == "rules_decided":
            model_note += (" The rule-based check found strong requirement language and the model named no concrete "
                           "other kind of document, so the rules decided.")
        top_neg, top_score = max(heur.negative_scores.items(), key=lambda kv: kv[1])
        model_value = None
        if model_verdict:
            model_value = {"REQUIREMENTS": 1.0, "PARTIAL": 0.5, "NOT_A_SPEC": 0.0}[model_verdict.classification]
        signals = [
            signal("requirement_language", min(1.0, heur.requirement_density / 15.0), None,
                   f"{heur.requirement_density:.1f} requirement-style phrases per 1,000 words "
                   f"(shall, must, user can, acceptance criteria, ...)",
                   display=f"{heur.requirement_density:.1f}/1k"),
            signal("non_spec_markers", min(1.0, top_score / 10.0), None,
                   f"Strongest non-requirements pattern: {top_neg.replace('_', ' ')} ({top_score:.1f} per 1,000 words)",
                   display=f"{top_score:.1f}/1k"),
            signal("model_classification", model_value, None, model_note),
        ]
        sources = [
            {"type": "doc", "document_id": doc.id, "section_id": s.id, "label": s.heading or f"Section {s.ordinal + 1}",
             "quote": s.text[:160].strip() + ("…" if len(s.text) > 160 else ""), "verification": "VERIFIED",
             "page": s.page_start}
            for s in doc.sections[:2]
        ]
        decision = decision_service.create(
            db, kind="DOC_CLASSIFICATION", project_id=doc.project_id, draft_id=doc.draft_id,
            subject_type="DOCUMENT", subject_id=doc.id,
            inputs={"document_id": doc.id, "sections": len(sections), "sample_chars": 4000},
            sources=sources, signals=signals,
            output={
                "classification": verdict["classification"], "category": verdict["category"],
                "agreement": verdict["agreement"], "heuristic": heur.classification,
                "heuristic_reasons": heur.reasons,
                "model": model_verdict.model_dump() if model_verdict else None,
                "title": doc.filename or "Pasted text",
            },
            confidence=None, confidence_method="rules_plus_model_agreement",
            prompt_id=DOC_CLASSIFY_PROMPT.id if model_verdict else None,
            prompt_version=DOC_CLASSIFY_PROMPT.version if model_verdict else None,
            status="APPLIED" if verdict["status"] == "ACCEPTED" else "PROPOSED",
            **meta,
        )
        doc.classification = verdict["classification"]
        doc.category = verdict["category"]
        doc.status = verdict["status"]
        doc.use_as = "CONTEXT" if verdict["classification"] == "PARTIAL" else "REQUIREMENTS"
        doc.decision_id = decision.id
        db.commit()
        db.refresh(doc)
        self._publish(db, doc, "document_processed")
        return doc

    # ------------------------------------------------------------------ PM actions
    def confirm(self, db: Session, document_id: str, use_as: str, actor: Optional[str] = None) -> Document:
        doc = self._get(db, document_id)
        if doc.status not in ("NEEDS_CONFIRMATION", "ACCEPTED"):
            raise ValueError(f"Document is {doc.status.lower()}; it cannot be confirmed.")
        use_as = use_as.upper()
        if use_as not in ("REQUIREMENTS", "CONTEXT"):
            raise ValueError("use_as must be REQUIREMENTS or CONTEXT")
        was_pending = doc.status == "NEEDS_CONFIRMATION"
        doc.status = "ACCEPTED"
        doc.use_as = use_as
        if doc.decision_id and was_pending:
            decision = db.query(AIDecision).filter(AIDecision.id == doc.decision_id).first()
            if decision and decision.status == "PROPOSED":
                agrees = (use_as == "REQUIREMENTS") == (doc.classification == "REQUIREMENTS")
                decision_service.mark(db, decision, "ACCEPT" if agrees else "EDIT", actor=actor,
                                      note=f"PM chose to use this document as {use_as.lower()}",
                                      edited_output=None if agrees else {"use_as": use_as})
        db.commit()
        db.refresh(doc)
        self._publish(db, doc, "document_updated")
        return doc

    def set_section_included(self, db: Session, document_id: str, section_id: str, included: bool) -> DocumentSection:
        doc = self._get(db, document_id)
        section = next((s for s in doc.sections if s.id == section_id), None)
        if not section:
            raise LookupError("Section not found")
        section.included = bool(included)
        stats = dict(doc.stats or {})
        stats["sections_used"] = sum(1 for s in doc.sections if s.included)
        stats["sections_skipped"] = [s.heading or f"Section {s.ordinal + 1}" for s in doc.sections if not s.included]
        doc.stats = stats
        db.commit()
        db.refresh(section)
        return section

    def delete(self, db: Session, document_id: str) -> None:
        doc = self._get(db, document_id)
        db.delete(doc)
        db.commit()

    @staticmethod
    def reparent_draft(db: Session, draft_id: str, project_id: str) -> None:
        """On onboarding launch: move the draft's documents and decisions to the new project (no commit)."""
        db.query(Document).filter(Document.draft_id == draft_id).update(
            {Document.project_id: project_id}, synchronize_session=False)
        db.query(AIDecision).filter(AIDecision.draft_id == draft_id).update(
            {AIDecision.project_id: project_id}, synchronize_session=False)

    @staticmethod
    def _get(db: Session, document_id: str) -> Document:
        doc = db.query(Document).filter(Document.id == document_id).first()
        if not doc:
            raise LookupError("Document not found")
        return doc

    @staticmethod
    def _publish(db: Session, doc: Document, event_type: str) -> None:
        try:
            activity_service.record(
                db, event_type, "DOCUMENT", doc.id, project_id=doc.project_id,
                data={"id": doc.id, "draft_id": doc.draft_id, "status": doc.status,
                      "classification": doc.classification, "filename": doc.filename},
            )
        except Exception as e:  # the activity feed must never break ingestion
            logger.warning("Could not record %s for %s: %s", event_type, doc.id, e)


document_service = DocumentService()
