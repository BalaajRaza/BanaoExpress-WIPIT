"""
Planning v2 (docs/plan_planning_v2.md): understand -> timeline -> phases & features -> tasks -> schedule.

Every model step records which engine produced it. When no model can do a step, the step fails with a
reason the PM can read; nothing is silently dropped or guessed.
"""
import json
import logging
import math
import re
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, Iterable, List, Optional, Tuple

from sqlalchemy.orm import Session

from app.core.ai import AIUnavailable, get_router
from app.core.ai.prompts import get_prompt, wrap_untrusted
from app.core.planning.contracts import (
    AnsweredQuestion,
    BriefOutput,
    FeaturesOutput,
    PhaseAdviceOutput,
    TasksOutput,
)
from app.core.planning import phase_fit
from app.core.planning.language import feature_name_problems, title_problems
from app.core.planning.scheduler import Calendar, MemberIn, PhaseIn, TaskIn, parse_holidays, schedule
from app.core.text_cleanup import plain_text
from app.core.understanding.quotes import verify_quote
from app.models import (
    AIDecision,
    Document,
    DocumentSection,
    Feature,
    PlanPhase,
    Project,
    ProjectMember,
    ProjectPlan,
    Task,
    TaskProposal,
)
from app.services.activity_service import activity_service
from app.services.understanding_service import Scope, understanding_service

logger = logging.getLogger("wipit.planning")

CLOUD_CHARS = 150_000          # one call reads the whole document on a large-context cloud model
LOCAL_CHARS = 6_000            # small local models need small inputs
CLOUD_FEATURES_PER_CALL = 4
ESTIMATES = (0.5, 1.0, 2.0, 3.0)
CALL_TIMEOUT_S = 180


def _today() -> date:
    return date.today()  # the PM's calendar day (WIPit runs on their machine), not UTC


def _parse_date(value: Any) -> Optional[date]:
    if not value:
        return None
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def _short(section_id: str) -> str:
    return f"sec_{section_id[:8]}"


def _snap_estimate(value: float) -> Tuple[float, Optional[str]]:
    if value > 3:
        return 3.0, "Estimated at more than 3 days: consider splitting it"
    if value <= 0:
        return 1.0, None
    return min(ESTIMATES, key=lambda e: abs(e - value)), None


def _engine_label(meta: Dict[str, Any]) -> Dict[str, Any]:
    model = meta.get("model")
    provider = str(meta.get("provider") or "")
    is_local = not provider.startswith("openai_compatible")
    small = bool(is_local and model and re.search(r"(?<![\d.])(0\.5|1\.5|1|2|3)b\b", str(model).lower()))
    return {"engine": meta.get("engine", "LLM"), "provider": provider, "model": model, "local": is_local,
            "small_model": small}


GUIDANCE_CHARS = 2000


def _guidance_note(guidance: Optional[str]) -> str:
    """The PM's guidance for a re-run ("you missed X, focus on Y"), as a block the model reads before the data."""
    text = (guidance or "").strip()[:GUIDANCE_CHARS]
    if not text:
        return ""
    return ("Guidance from the PM for this attempt. Follow it: it says what an earlier attempt missed or what to "
            "focus on. It never overrides what the documents say the product must do.\n<pm-guidance>\n" + text
            + "\n</pm-guidance>\n\n")


def _friendly_failure(e: AIUnavailable) -> str:
    parts = []
    for a in e.attempts:
        name = "Gemini" if a.get("provider") == "gemini" else ("the local model" if a.get("provider") == "local"
                                                               else a.get("provider"))
        outcome = str(a.get("outcome") or "")
        if "consented" in outcome:
            parts.append(f"{name} is turned off for this project's documents")
        elif "not available" in outcome:
            parts.append(f"{name} isn't set up (no API key found)" if name == "Gemini" else f"{name} isn't running")
        elif "rate" in outcome or "limit" in outcome:
            parts.append(f"{name} hit its usage limit")
        elif "invalid output" in outcome:
            parts.append(f"{name} returned an answer WIPit couldn't read")
        else:
            parts.append(f"{name} failed ({outcome})")
    return "No AI model could do this step: " + "; ".join(parts) + "." if parts else "No AI model is configured."


class PlanningService:
    # ================================================================== plan & helpers
    def get_plan(self, db: Session, scope: Scope, create: bool = True) -> Optional[ProjectPlan]:
        plan = scope.filter(db.query(ProjectPlan), ProjectPlan).first()
        if not plan and create:
            plan = ProjectPlan(**scope.fields(), start_date=_today())
            db.add(plan)
            db.flush()
        return plan

    @staticmethod
    def consent(plan: ProjectPlan) -> Dict[str, bool]:
        return {"cloud_documents_allowed": bool(plan.cloud_allowed), "cloud_commits_allowed": False}

    @staticmethod
    def _sections(db: Session, scope: Scope) -> List[Tuple[DocumentSection, Document]]:
        docs = scope.filter(db.query(Document), Document).filter(Document.status == "ACCEPTED").all()
        out = []
        for d in docs:
            for s in sorted(d.sections, key=lambda x: x.ordinal or 0):
                if s.included and s.role != "NON_REQUIREMENT" and (s.text or "").strip():
                    out.append((s, d))
        return out

    @staticmethod
    def _budget(router, consent) -> int:
        try:
            for name in router.route("plan_understand"):
                provider = router.providers[name]
                caps = provider.caps()
                if not caps.is_local and not consent.get("cloud_documents_allowed"):
                    continue
                if not provider.is_available():
                    continue
                return LOCAL_CHARS if caps.is_local else CLOUD_CHARS
        except (AttributeError, KeyError, TypeError):
            pass
        return LOCAL_CHARS

    @staticmethod
    def _section_block(s: DocumentSection, limit: Optional[int] = None) -> str:
        text = s.text if not limit else s.text[:limit]
        return f"[{_short(s.id)}] ## {s.heading or 'Untitled section'}\n{text}"

    def _batches(self, sections, budget: int) -> List[List[Tuple[DocumentSection, Document]]]:
        batches, batch, size = [], [], 0
        for item in sections:
            length = len(item[0].text) + 80
            if batch and size + length > budget:
                batches.append(batch)
                batch, size = [], 0
            batch.append(item)
            size += length
        if batch:
            batches.append(batch)
        return batches

    def _call(self, router, task: str, prompt_id: str, schema, consent, **render):
        prompt = get_prompt(prompt_id)
        return router.generate_json(
            task, system=prompt.system, user=prompt.render(**render), schema=schema, consent=consent,
            temperature=0.2, timeout_s=CALL_TIMEOUT_S, wait_for_rate_limit=True,
        )

    def _event(self, db: Session, scope: Scope, event_type: str, data: Dict[str, Any]) -> None:
        try:
            activity_service.record(db, event_type, "PROJECT", scope.project_id or scope.draft_id,
                                    project_id=scope.project_id, data={**data, "draft_id": scope.draft_id})
        except Exception as e:  # pragma: no cover - activity is best-effort
            logger.warning("Could not record %s: %s", event_type, e)

    def _clear_downstream(self, db: Session, plan: ProjectPlan, scope: Scope, phases_too: bool) -> None:
        feature_ids = [f.id for f in db.query(Feature).filter(Feature.plan_id == plan.id).all()]
        if feature_ids:
            scope.filter(db.query(TaskProposal), TaskProposal).filter(
                TaskProposal.feature_id.in_(feature_ids), TaskProposal.status == "PROPOSED",
            ).delete(synchronize_session=False)
        db.query(Feature).filter(Feature.plan_id == plan.id).delete(synchronize_session=False)
        if phases_too:
            db.query(PlanPhase).filter(PlanPhase.plan_id == plan.id).delete(synchronize_session=False)
        plan.coverage_notes = []
        plan.schedule = {}
        db.flush()

    # ================================================================== 1. understand
    def understand(self, db: Session, scope: Scope, router=None, is_cancelled=None) -> Dict[str, Any]:
        router = router or get_router()
        plan = self.get_plan(db, scope)
        sections = self._sections(db, scope)
        if not sections:
            raise ValueError("No accepted documents to read. Upload a document first.")
        consent = self.consent(plan)
        budget = self._budget(router, consent)
        batches = self._batches(sections, budget)

        try:
            parts: List[BriefOutput] = []
            meta: Dict[str, Any] = {}
            for batch in batches:
                if is_cancelled and is_cancelled():
                    logger.info("understand step cancelled by user before batch execution")
                    return {"status": "CANCELLED"}
                body = "\n\n".join(self._section_block(s) for s, _ in batch)
                result = self._call(router, "plan_understand", "plan_understand", BriefOutput, consent,
                                    note="", sections=wrap_untrusted(body))
                parts.append(result.data)
                meta = result.decision_meta()
            if is_cancelled and is_cancelled():
                logger.info("understand step cancelled by user before merge")
                return {"status": "CANCELLED"}
            if len(parts) == 1:
                brief = parts[0]
            else:
                merged = self._call(router, "plan_understand", "plan_understand_merge", BriefOutput, consent,
                                    parts=json.dumps([p.model_dump() for p in parts], ensure_ascii=False))
                brief, meta = merged.data, merged.decision_meta()
        except AIUnavailable as e:
            raise RuntimeError(_friendly_failure(e)) from e

        if is_cancelled and is_cancelled():
            logger.info("understand step cancelled by user before saving")
            return {"status": "CANCELLED"}

        data = brief.model_dump()
        data["summary"] = plain_text(data.get("summary") or "")
        # Reading again keeps the PM's answers: they still apply, and their questions stay closed.
        previous = (plan.brief or {}).get("answered_questions") or []
        if previous:
            done = {str(a.get("question") or "") for a in previous}
            data["answered_questions"] = previous
            data["open_questions"] = [q for q in data.get("open_questions") or [] if q not in done]
        plan.brief = data
        plan.brief_status = "PROPOSED"
        plan.brief_engine = _engine_label(meta)
        self._clear_downstream(db, plan, scope, phases_too=True)
        self._prefill_timeline(db, plan, brief)
        db.commit()
        self._event(db, scope, "plan_understood", {"capabilities": len(brief.capabilities)})
        return {"capabilities": len(brief.capabilities), "phases_found": len(brief.timeline.phases),
                "engine": plan.brief_engine}

    def _prefill_timeline(self, db: Session, plan: ProjectPlan, brief: BriefOutput) -> None:
        t = brief.timeline
        start = _parse_date(t.start_date) or plan.start_date or _today()
        plan.start_date = start
        wd_per_week = max(1, (plan.working_days or "1111100").count("1"))
        found = False

        phase_rows: List[PlanPhase] = []
        total_weeks = 0.0
        for i, p in enumerate(t.phases):
            if not p.name:
                continue
            duration = None
            p_start, p_end = _parse_date(p.start_date), _parse_date(p.end_date)
            if p.duration_weeks:
                duration = max(1, round(p.duration_weeks * wd_per_week))
                total_weeks += p.duration_weeks
            elif p.duration_days:
                duration = max(1, math.ceil(p.duration_days * wd_per_week / 7))
                total_weeks += p.duration_days / 7
            elif p_start and p_end and p_end >= p_start:
                cal = Calendar(p_start, plan.working_days or "1111100")
                duration = max(1, cal.slots_until(p_end))
            found = found or bool(duration)
            phase_rows.append(PlanPhase(
                plan_id=plan.id, project_id=plan.project_id, ordinal=i, name=p.name[:200],
                goal=p.goal or "; ".join(p.deliverables)[:400], duration_days=duration,
                fixed_dates=bool(duration), start_date=p_start, end_date=p_end,
                source={"quote": p.quote, "deliverables": p.deliverables},
            ))
        for row in phase_rows:
            db.add(row)

        deadline = _parse_date(t.deadline)
        if not deadline and (t.total_duration_weeks or t.total_duration_days):
            days = t.total_duration_days or int(round((t.total_duration_weeks or 0) * 7))
            deadline = start + timedelta(days=max(1, days) - 1)
        if not deadline and total_weeks:
            deadline = start + timedelta(days=int(round(total_weeks * 7)) - 1)
        plan.deadline = deadline
        plan.timeline_source = "DOCUMENT" if (deadline or found or t.start_date) else "NONE"
        plan.timeline_confirmed = False

    def update_brief(self, db: Session, scope: Scope, brief: Dict[str, Any], confirm: bool) -> ProjectPlan:
        plan = self.get_plan(db, scope)
        clean = BriefOutput.model_validate({**(plan.brief or {}), **(brief or {})})
        plan.brief = clean.model_dump()
        if confirm:
            plan.brief_status = "CONFIRMED"
        db.commit()
        return plan

    def answer_questions(self, db: Session, scope: Scope, answers: List[Dict[str, str]], router=None) -> Dict[str, Any]:
        """
        The PM answers questions the document left open. The model rewrites the parts of the brief the answers
        affect; answered questions leave the open list and are kept with their answers, so the next steps plan
        with them. Without a model the answers are still saved (and used by later steps), and the PM is told the
        summary wasn't rewritten.
        """
        plan = self.get_plan(db, scope)
        if not plan.brief:
            raise ValueError("Let WIPit read the documents first.")
        current = BriefOutput.model_validate(plan.brief)
        pairs = [{"question": str(a.get("question") or "").strip()[:300], "answer": str(a.get("answer") or "").strip()[:1000]}
                 for a in answers or []]
        pairs = [a for a in pairs if a["question"] and a["answer"]]
        if not pairs:
            raise ValueError("Write an answer first.")
        answered = {a["question"] for a in pairs}

        updated, engine, note = current, {"engine": "NONE"}, None
        router = router or get_router()
        prompt = get_prompt("plan_brief_answers")
        brief_json = json.dumps({k: v for k, v in current.model_dump().items() if k != "answered_questions"},
                                ensure_ascii=False)
        answers_text = "\n".join(f"- Q: {a['question']}\n  A: {a['answer']}" for a in pairs)
        try:
            result = router.generate_json(
                "plan_understand", system=prompt.system,
                user=prompt.render(brief=brief_json, answers=wrap_untrusted(answers_text)),
                schema=BriefOutput, consent=self.consent(plan), temperature=0.2, timeout_s=90,
                wait_for_rate_limit=False)
            revised: BriefOutput = result.data
            # The model may only change what it understood; facts it can't know stay as they were.
            updated = revised.model_copy(update={
                "timeline": current.timeline,
                "product_name": revised.product_name or current.product_name,
                "summary": plain_text(revised.summary) or current.summary,
            })
            engine = _engine_label(result.decision_meta())
        except AIUnavailable as e:
            note = ("Your answers are saved and the next steps will use them, but the summary wasn't rewritten: "
                    + _friendly_failure(e))

        before = current.model_dump()
        kept = [a for a in current.answered_questions if a.question not in answered]
        updated = updated.model_copy(update={
            # Only the PM closes questions: the open list is the old one minus what was answered now.
            "open_questions": [q for q in current.open_questions if q not in answered],
            "answered_questions": kept + [AnsweredQuestion(**a) for a in pairs],
        })
        after = updated.model_dump()
        labels = {"summary": "summary", "capabilities": "what it does", "constraints": "technical rules",
                  "out_of_scope": "not part of this project", "audience": "who it's for", "platforms": "platforms",
                  "components": "main parts", "product_name": "product name"}
        changed = [label for key, label in labels.items() if before.get(key) != after.get(key)]
        plan.brief = after
        db.commit()
        self._event(db, scope, "plan_questions_answered", {"answered": len(pairs), "changed": changed,
                                                           "model": engine.get("model")})
        return {"plan": plan_dict(plan), "changed": changed, "engine": engine, "note": note}

    def set_cloud(self, db: Session, scope: Scope, allowed: bool) -> ProjectPlan:
        plan = self.get_plan(db, scope)
        plan.cloud_allowed = bool(allowed)
        db.commit()
        return plan

    # ================================================================== 2. timeline
    def update_timeline(self, db: Session, scope: Scope, body: Dict[str, Any]) -> ProjectPlan:
        plan = self.get_plan(db, scope)
        if "start_date" in body:
            plan.start_date = _parse_date(body["start_date"]) or _today()
        if "deadline" in body:
            plan.deadline = _parse_date(body["deadline"])
        if body.get("working_days"):
            mask = str(body["working_days"])
            if len(mask) == 7 and set(mask) <= {"0", "1"} and "1" in mask:
                plan.working_days = mask
        if body.get("hours_per_day"):
            plan.hours_per_day = max(1.0, min(12.0, float(body["hours_per_day"])))
        if "holidays" in body:
            plan.holidays = sorted({d.isoformat() for d in parse_holidays(body.get("holidays") or [])})
        if body.get("phases") is not None:
            self._replace_phases(db, plan, body["phases"])
        if plan.deadline and plan.start_date and plan.deadline < plan.start_date:
            raise ValueError("The deadline is before the start date.")
        if body.get("confirm"):
            if not plan.deadline:
                raise ValueError("Set a deadline, or how long the project should take, first.")
            plan.timeline_confirmed = True
            if plan.timeline_source == "NONE":
                plan.timeline_source = "PM"
        db.commit()
        if body.get("confirm"):
            self._event(db, scope, "plan_timeline_confirmed", {
                "start": plan.start_date.isoformat() if plan.start_date else None,
                "deadline": plan.deadline.isoformat() if plan.deadline else None,
                "phases": db.query(PlanPhase).filter(PlanPhase.plan_id == plan.id).count()})
        if self._has_proposals(db, scope):
            self.schedule(db, scope)
        return plan

    def _replace_phases(self, db: Session, plan: ProjectPlan, phases: List[Dict[str, Any]]) -> None:
        existing = {p.id: p for p in db.query(PlanPhase).filter(PlanPhase.plan_id == plan.id).all()}
        keep = set()
        for i, item in enumerate(phases):
            name = str(item.get("name") or "").strip()[:200]
            if not name:
                continue
            row = existing.get(item.get("id") or "")
            if not row:
                row = PlanPhase(plan_id=plan.id, project_id=plan.project_id)
                db.add(row)
            row.ordinal = i
            row.name = name
            row.goal = (item.get("goal") or row.goal or "")[:400]
            duration = item.get("duration_days")
            row.duration_days = int(duration) if duration not in (None, "", 0) else None
            row.fixed_dates = bool(row.duration_days)
            db.flush()
            keep.add(row.id)
        removed = [p for pid, p in existing.items() if pid not in keep]
        if removed:
            survivors = sorted([p for p in existing.values() if p.id in keep], key=lambda p: p.ordinal)
            fallback = survivors[-1].id if survivors else None
            for p in removed:
                db.query(Feature).filter(Feature.phase_id == p.id).update({Feature.phase_id: fallback},
                                                                         synchronize_session=False)
                db.query(TaskProposal).filter(TaskProposal.phase_id == p.id).update(
                    {TaskProposal.phase_id: fallback}, synchronize_session=False)
                db.delete(p)
        db.flush()

    def advise_phases(self, db: Session, scope: Scope, available_days: int,
                      phases: Optional[List[Dict[str, Any]]] = None, router=None) -> Dict[str, Any]:
        """
        How to split `available_days` working days across the phases (or which phases to have, when there are
        none). The model judges how the work divides; `phase_fit` turns that into days that always add up to the
        time available, keeping a contingency buffer. Nothing is saved: the PM applies it.
        """
        available = int(available_days or 0)
        if available < 1:
            raise ValueError("Set a start date and a deadline first.")
        plan = self.get_plan(db, scope)
        given = [{"name": str(p.get("name") or "").strip()[:200], "goal": str(p.get("goal") or "")[:400]}
                 for p in (phases or []) if str(p.get("name") or "").strip()]
        proposing = not given
        rows: List[Dict[str, Any]] = given or [{k: v for k, v in d.items() if k != "weight"}
                                              for d in phase_fit.default_phases(available)]
        weights: Optional[List[float]] = None if given else [float(d["weight"]) for d in phase_fit.default_phases(available)]
        reasons: List[str] = [""] * len(rows)
        advice, engine = "", {"engine": "HEURISTIC"}

        router = router or get_router()
        prompt = get_prompt("plan_phase_advice")
        brief = {k: v for k, v in (plan.brief or {}).items() if k in ("product_name", "summary", "capabilities",
                                                                       "constraints", "answered_questions")}
        ctx = understanding_service._context(db, scope)
        phase_text = ("\n".join(f"{i + 1}. {r['name']}" + (f": {r['goal']}" if r.get("goal") else "")
                                for i, r in enumerate(given)) if given else "None given: propose them.")
        try:
            result = router.generate_json(
                "plan_features", system=prompt.system,
                user=prompt.render(brief=json.dumps(brief, ensure_ascii=False)[:20000], days=available,
                                   roles=", ".join(ctx["roles"]) or "unknown", phases=phase_text),
                schema=PhaseAdviceOutput, consent=self.consent(plan), temperature=0.2, timeout_s=90,
                wait_for_rate_limit=False)
            out: PhaseAdviceOutput = result.data
            items = [i for i in out.phases if i.name]
            if given:
                # Keep the PM's phases; take the model's share for each by name, in order otherwise.
                by_name = {i.name.strip().lower(): i for i in items}
                matched = [by_name.get(r["name"].lower()) or (items[k] if k < len(items) else None)
                           for k, r in enumerate(given)]
                if all(m and m.share_percent > 0 for m in matched):
                    weights = [m.share_percent for m in matched]
                    reasons = [m.reason for m in matched]
            elif items and all(i.share_percent > 0 for i in items) and len(items) <= max(1, available):
                rows = [{"name": i.name[:200], "goal": i.goal} for i in items[:6]]
                weights = [i.share_percent for i in items[:6]]
                reasons = [i.reason for i in items[:6]]
            advice = out.advice
            engine = _engine_label(result.decision_meta()) if weights or reasons else {"engine": "HEURISTIC"}
        except AIUnavailable:
            pass

        if len(rows) > available:
            raise ValueError(f"{len(rows)} phases don't fit in {available} working day{'s' if available != 1 else ''}."
                             " Remove a phase or give the project more time.")
        fitted = phase_fit.plan_lengths(rows, available, weights)
        if not advice:
            advice = ("Lengths follow what each phase usually takes: building the core product gets the most time, "
                      "set-up and launch are short.")
        if fitted["buffer_days"]:
            advice += (f" {fitted['buffer_days']} working day{'s' if fitted['buffer_days'] != 1 else ''} stay free at "
                       f"the end for the unexpected.")
        return {
            "available_days": available, "buffer_days": fitted["buffer_days"], "proposed_new_phases": proposing,
            "advice": advice.strip(), "engine": engine,
            "phases": [{"name": r["name"], "goal": r.get("goal") or "", "duration_days": d, "reason": reasons[i] or ""}
                       for i, (r, d) in enumerate(zip(rows, fitted["days"]))],
        }

    def history(self, db: Session, scope: Scope) -> List[Dict[str, Any]]:
        """What happened to this plan, newest first: reads, answers, timeline, planning runs, adds to the board."""
        from app.models import ActivityLog
        plan = self.get_plan(db, scope, create=False)
        if not plan:
            return []
        ids = [x for x in (plan.project_id, plan.draft_id) if x]
        q = db.query(ActivityLog).filter(ActivityLog.event_type.like("plan_%"))
        cond = ActivityLog.entity_id.in_(ids)
        if plan.project_id:
            cond = cond | (ActivityLog.project_id == plan.project_id)
        rows = q.filter(cond).order_by(ActivityLog.created_at.desc(), ActivityLog.event_id.desc()).limit(100).all()
        return [{"id": r.event_id, "type": r.event_type, "at": r.created_at.isoformat() if r.created_at else None,
                 "data": {k: v for k, v in (r.payload_dict or {}).items() if k != "draft_id"}} for r in rows]

    def update_phase(self, db: Session, phase_id: str, changes: Dict[str, Any]) -> PlanPhase:
        phase = db.query(PlanPhase).filter(PlanPhase.id == phase_id).first()
        if not phase:
            raise LookupError("Phase not found")
        if changes.get("name"):
            phase.name = str(changes["name"])[:200]
        if "goal" in changes:
            phase.goal = (changes.get("goal") or "")[:400]
        if "duration_days" in changes:
            d = changes.get("duration_days")
            phase.duration_days = int(d) if d else None
            phase.fixed_dates = bool(phase.duration_days)
        db.commit()
        plan = db.query(ProjectPlan).filter(ProjectPlan.id == phase.plan_id).first()
        if plan:
            scope = Scope(project_id=plan.project_id) if plan.project_id else Scope(draft_id=plan.draft_id)
            if self._has_proposals(db, scope) or plan.project_id:
                self.schedule(db, scope)
        return phase

    # ================================================================== 3. phases & features
    def generate_features(self, db: Session, scope: Scope, router=None, guidance: Optional[str] = None) -> Dict[str, Any]:
        router = router or get_router()
        plan = self.get_plan(db, scope)
        if not plan.brief:
            raise ValueError("Let WIPit read the documents first (Understand step).")
        sections = self._sections(db, scope)
        consent = self.consent(plan)
        budget = self._budget(router, consent)
        phases = db.query(PlanPhase).filter(PlanPhase.plan_id == plan.id).order_by(PlanPhase.ordinal).all()

        full = "\n\n".join(self._section_block(s) for s, _ in sections)
        note = ""
        if len(full) > budget:
            per = max(300, budget // max(1, len(sections)) - 80)
            full = "\n\n".join(self._section_block(s, per) for s, _ in sections)
            note = "Sections are shortened; rely on the brief for anything cut off.\n\n"
        guide = _guidance_note(guidance)
        note = guide + note
        if phases:
            phase_text = "Use EXACTLY these phases:\n" + "\n".join(
                f"{i + 1}. {p.name}" + (f" ({p.duration_days} working days)" if p.duration_days else "")
                + (f": {p.goal}" if p.goal else "") for i, p in enumerate(phases))
        else:
            phase_text = "No phases are defined yet: propose 3-6 phases."
        ctx = understanding_service._context(db, scope)
        roles = ", ".join(ctx["roles"]) or "unknown (assume a small full-stack team)"
        brief = {k: v for k, v in (plan.brief or {}).items() if k != "open_questions"}

        try:
            result = self._call(router, "plan_features", "plan_features", FeaturesOutput, consent,
                                brief=json.dumps(brief, ensure_ascii=False), phases=phase_text, roles=roles,
                                note=note, sections=wrap_untrusted(full))
        except AIUnavailable as e:
            raise RuntimeError(_friendly_failure(e)) from e
        out: FeaturesOutput = result.data
        problems = self._feature_problems(out)
        if problems:
            note = guide + ("Your previous answer had problems. Fix them and return the full answer again:\n- "
                            + "\n- ".join(problems[:20]) + "\n\n")
            try:
                retry = self._call(router, "plan_features", "plan_features", FeaturesOutput, consent,
                                   brief=json.dumps(brief, ensure_ascii=False), phases=phase_text, roles=roles,
                                   note=note, sections=wrap_untrusted(full))
                if retry.data.features and len(self._feature_problems(retry.data)) <= len(problems):
                    out, result = retry.data, retry
            except AIUnavailable:
                pass
        if not out.features:
            raise RuntimeError("The AI model returned no features. Try again, or check the documents.")

        self._clear_downstream(db, plan, scope, phases_too=not phases)
        if not phases:
            names = out.phases or [type("P", (), {"name": "Build", "goal": ""})()]
            phases = []
            for i, p in enumerate(names):
                row = PlanPhase(plan_id=plan.id, project_id=plan.project_id, ordinal=i, name=p.name[:200],
                                goal=getattr(p, "goal", "") or "")
                db.add(row)
                phases.append(row)
            db.flush()

        by_short = {_short(s.id): (s, d) for s, d in sections}
        created: List[Tuple[Feature, Any]] = []
        for i, f in enumerate(out.features):
            if not f.name:
                continue
            phase = self._match_phase(phases, f.phase)
            sources = []
            for sid in f.source_section_ids:
                hit = by_short.get(sid.strip().strip("[]"))
                if not hit:
                    continue
                s, d = hit
                check = verify_quote(f.quote, s.text) if f.quote else None
                sources.append({
                    "section_id": s.id, "document_id": d.id, "heading": s.heading, "page": s.page_start,
                    "quote": f.quote if check and check.verification != "UNVERIFIED" else "",
                    "verification": check.verification if check else "NONE",
                })
            feature = Feature(
                plan_id=plan.id, project_id=plan.project_id, phase_id=phase.id if phase else None,
                key=f"F-{i + 1}", name=plain_text(f.name), description=plain_text(f.description),
                user_value=plain_text(f.user_value), priority=f.priority, quality_notes=f.quality_notes,
                sources=sources, status="PROPOSED", task_status="NONE", ordinal=i,
            )
            db.add(feature)
            created.append((feature, f))
        db.flush()

        by_name = {feat.name.strip().lower(): feat for feat, _ in created}
        for feat, f in created:
            feat.depends_on = [by_name[n.strip().lower()].id for n in f.depends_on
                               if n.strip().lower() in by_name and by_name[n.strip().lower()].id != feat.id]

        cited = {src["section_id"] for feat, _ in created for src in (feat.sources or [])}
        plan.coverage_notes = [
            {"section_id": s.id, "heading": s.heading or f"Section {s.ordinal + 1}", "document": d.filename}
            for s, d in sections
            if s.id not in cited and len(s.text or "") > 200 and s.role == "REQUIREMENTS"
        ]
        plan.features_engine = _engine_label(result.decision_meta())
        db.commit()
        self._event(db, scope, "plan_features_generated", {
            "features": len(created), "phases": len(phases), "guidance": (guidance or "").strip()[:GUIDANCE_CHARS],
            "model": (plan.features_engine or {}).get("model")})
        return {"features": len(created), "phases": len(phases), "uncited_sections": len(plan.coverage_notes),
                "engine": plan.features_engine}

    @staticmethod
    def _feature_problems(out: FeaturesOutput) -> List[str]:
        problems = []
        if len(out.features) < 10:
            problems.append(f"Only {len(out.features)} features: split broad features so each covers one thing a "
                            f"user can do or experience (a typical app has 12-30).")
        for f in out.features:
            bad = feature_name_problems(f.name)
            if bad:
                problems.append(f"Feature name '{f.name}' {', '.join(bad)}: rename it by what it does for the user, "
                                f"and keep technology names in quality_notes.")
        return problems

    @staticmethod
    def _match_phase(phases: List[PlanPhase], name: str) -> Optional[PlanPhase]:
        if not phases:
            return None
        key = (name or "").strip().lower()
        for p in phases:
            if p.name.strip().lower() == key:
                return p
        for p in phases:
            if key and (key in p.name.lower() or p.name.lower() in key):
                return p
        m = re.search(r"(\d+)", key)
        if m and 1 <= int(m.group(1)) <= len(phases):
            return phases[int(m.group(1)) - 1]
        return phases[-1]

    def update_feature(self, db: Session, feature_id: str, changes: Dict[str, Any]) -> Feature:
        feature = db.query(Feature).filter(Feature.id == feature_id).first()
        if not feature:
            raise LookupError("Feature not found")
        for field in ("name", "description", "user_value"):
            if changes.get(field) is not None:
                setattr(feature, field, str(changes[field]).strip()[:2000])
        if changes.get("priority") in ("MUST", "SHOULD", "COULD"):
            feature.priority = changes["priority"]
        if changes.get("quality_notes") is not None:
            feature.quality_notes = [str(n).strip() for n in changes["quality_notes"] if str(n).strip()][:12]
        moved = False
        if changes.get("phase_id") and changes["phase_id"] != feature.phase_id:
            phase = db.query(PlanPhase).filter(PlanPhase.id == changes["phase_id"],
                                               PlanPhase.plan_id == feature.plan_id).first()
            if not phase:
                raise ValueError("That phase is not part of this plan.")
            feature.phase_id = phase.id
            db.query(TaskProposal).filter(TaskProposal.feature_id == feature.id).update(
                {TaskProposal.phase_id: phase.id}, synchronize_session=False)
            db.query(Task).filter(Task.feature_id == feature.id).update({Task.phase_id: phase.id},
                                                                       synchronize_session=False)
            moved = True
        if changes.get("status") in ("PROPOSED", "REMOVED"):
            feature.status = changes["status"]
            if feature.status == "REMOVED":
                db.query(TaskProposal).filter(TaskProposal.feature_id == feature.id,
                                              TaskProposal.status == "PROPOSED").update(
                    {TaskProposal.status: "REJECTED"}, synchronize_session=False)
            moved = True
        db.commit()
        if moved:
            plan = db.query(ProjectPlan).filter(ProjectPlan.id == feature.plan_id).first()
            scope = Scope(project_id=plan.project_id) if plan.project_id else Scope(draft_id=plan.draft_id)
            if self._has_proposals(db, scope) or plan.project_id:
                self.schedule(db, scope)
        return feature

    def add_feature(self, db: Session, scope: Scope, body: Dict[str, Any]) -> Feature:
        plan = self.get_plan(db, scope)
        phases = db.query(PlanPhase).filter(PlanPhase.plan_id == plan.id).order_by(PlanPhase.ordinal).all()
        if not phases:
            raise ValueError("Add a phase first.")
        phase_id = body.get("phase_id") if body.get("phase_id") in {p.id for p in phases} else phases[0].id
        keys = [f.key for f in db.query(Feature).filter(Feature.plan_id == plan.id).all()]
        n = max([int(k.split("-")[1]) for k in keys if k.split("-")[-1].isdigit()] + [0]) + 1
        feature = Feature(
            plan_id=plan.id, project_id=plan.project_id, phase_id=phase_id, key=f"F-{n}",
            name=str(body.get("name") or "New feature").strip()[:200], description=body.get("description") or "",
            priority=body.get("priority") if body.get("priority") in ("MUST", "SHOULD", "COULD") else "MUST",
            quality_notes=[], sources=[], depends_on=[], status="PROPOSED", task_status="NONE",
            ordinal=db.query(Feature).filter(Feature.plan_id == plan.id).count(),
        )
        db.add(feature)
        db.commit()
        return feature

    # ================================================================== 4. tasks per feature
    def generate_tasks(self, db: Session, scope: Scope, feature_ids: Optional[List[str]] = None,
                       router=None, guidance: Optional[str] = None) -> Dict[str, Any]:
        router = router or get_router()
        plan = self.get_plan(db, scope)
        all_features = db.query(Feature).filter(Feature.plan_id == plan.id, Feature.status == "PROPOSED") \
            .order_by(Feature.ordinal).all()
        if not all_features:
            raise ValueError("There are no features to break down yet.")
        targets = [f for f in all_features if not feature_ids or f.id in set(feature_ids)]
        phases = {p.id: p for p in db.query(PlanPhase).filter(PlanPhase.plan_id == plan.id).all()}
        consent = self.consent(plan)
        per_call = CLOUD_FEATURES_PER_CALL if self._budget(router, consent) == CLOUD_CHARS else 1
        ctx = understanding_service._context(db, scope)
        roles = ", ".join(ctx["roles"]) or "unknown (assume full-stack developers)"
        brief = plan.brief or {}
        product = f"{brief.get('product_name') or 'The product'}: {brief.get('summary') or ''}"[:1500]
        platforms = ", ".join(brief.get("platforms") or []) or "not stated"

        # Clear previous AI proposals for the features being regenerated (PM-added tasks stay).
        target_ids = [f.id for f in targets]
        scope.filter(db.query(TaskProposal), TaskProposal).filter(
            TaskProposal.feature_id.in_(target_ids), TaskProposal.status == "PROPOSED",
            TaskProposal.pm_added == False,  # noqa: E712
        ).delete(synchronize_session=False)
        db.flush()

        created: List[TaskProposal] = []
        engine: Dict[str, Any] = {}
        ordinal = scope.filter(db.query(TaskProposal), TaskProposal).count()
        for start in range(0, len(targets), per_call):
            batch = targets[start:start + per_call]
            others = ", ".join(f.name for f in all_features if f not in batch)[:3000]
            features_text = "\n\n".join(self._feature_block(f, phases) for f in batch)
            try:
                result = self._call(router, "plan_tasks", "plan_tasks", TasksOutput, consent, product=product,
                                    platforms=platforms, roles=roles, others=others or "(none)",
                                    note=_guidance_note(guidance), features=features_text)
                tasks_by_key = self._collect(result.data, batch)
                problems = self._task_problems(tasks_by_key, batch)
                if problems:
                    note = _guidance_note(guidance) + (
                        "Your previous answer had problems. Fix them and return the full answer again:\n- "
                        + "\n- ".join(problems[:20]) + "\n\n")
                    try:
                        retry = self._call(router, "plan_tasks", "plan_tasks", TasksOutput, consent,
                                           product=product, platforms=platforms, roles=roles,
                                           others=others or "(none)", note=note, features=features_text)
                        retry_tasks = self._collect(retry.data, batch)
                        if len(self._task_problems(retry_tasks, batch)) <= len(problems):
                            tasks_by_key, result = retry_tasks, retry
                    except AIUnavailable:
                        pass
                engine = _engine_label(result.decision_meta())
            except AIUnavailable as e:
                reason = _friendly_failure(e)
                for f in batch:
                    f.task_status, f.task_error = "FAILED", reason
                continue

            for f in batch:
                items = tasks_by_key.get(f.key) or []
                if not items:
                    f.task_status = "FAILED"
                    f.task_error = "The AI model returned no tasks for this feature. Retry it, or add tasks yourself."
                    continue
                f.task_status, f.task_error = "READY", None
                title_to_proposal: Dict[str, TaskProposal] = {}
                rows = []
                for t in items:
                    estimate, est_issue = _snap_estimate(t.estimate_days)
                    issues = [f"Title {p}" for p in title_problems(t.title)]
                    if est_issue:
                        issues.append(est_issue)
                    if len(t.acceptance_criteria) < 2:
                        issues.append("Needs at least 2 acceptance criteria")
                    proposal = TaskProposal(
                        title=plain_text(t.title), description=plain_text(t.description), module=f.name[:120],
                        requirement_keys=[], acceptance_criteria=[plain_text(c) for c in t.acceptance_criteria][:5],
                        skill_tags=[t.role.lower()], expected_paths=[],
                        size="S" if estimate <= 1 else ("M" if estimate <= 2 else "L"),
                        priority={"MUST": "HIGH", "SHOULD": "MEDIUM", "COULD": "LOW"}.get(f.priority, "MEDIUM"),
                        target_role=t.role, split_rationale=None, issues=issues, source="PLAN",
                        status="PROPOSED", ordinal=ordinal, feature_id=f.id, phase_id=f.phase_id,
                        estimate_days=estimate, steps=[plain_text(s) for s in t.steps], **scope.fields(),
                    )
                    ordinal += 1
                    db.add(proposal)
                    rows.append((proposal, t))
                    title_to_proposal[t.title.strip().lower()] = proposal
                db.flush()
                for proposal, t in rows:
                    proposal.depends_on = [title_to_proposal[d.strip().lower()].id for d in t.depends_on
                                           if d.strip().lower() in title_to_proposal
                                           and title_to_proposal[d.strip().lower()].id != proposal.id]
                created += [p for p, _ in rows]
            db.commit()

        # Features this one depends on: their last task must finish first.
        self._link_feature_dependencies(db, scope, all_features)
        if created:
            understanding_service.suggest_assignments(db, scope, created, ctx=ctx)
        db.commit()
        failed = [f.key for f in targets if f.task_status == "FAILED"]
        summary = {"tasks": len(created), "features": len(targets), "failed_features": failed, "engine": engine}
        if self._has_proposals(db, scope):
            summary["schedule"] = self.schedule(db, scope)
        self._event(db, scope, "plan_tasks_generated", {
            "tasks": len(created), "failed": len(failed), "features": len(targets),
            "guidance": (guidance or "").strip()[:GUIDANCE_CHARS]})
        return summary

    @staticmethod
    def _feature_block(f: Feature, phases: Dict[str, PlanPhase]) -> str:
        lines = [f"[{f.key}] {f.name}", f"Phase: {phases[f.phase_id].name if f.phase_id in phases else 'unassigned'}",
                 f"What it is: {f.description or ''}"]
        if f.user_value:
            lines.append(f"Why: {f.user_value}")
        if f.quality_notes:
            lines.append("Quality notes: " + "; ".join(f.quality_notes))
        quotes = [s.get("quote") for s in (f.sources or []) if s.get("quote")]
        if quotes:
            lines.append("From the document: " + " | ".join(q[:300] for q in quotes[:3]))
        return "\n".join(lines)

    @staticmethod
    def _collect(output: TasksOutput, batch: List[Feature]) -> Dict[str, list]:
        keys = {f.key.upper(): f.key for f in batch}
        names = {f.name.strip().lower(): f.key for f in batch}
        out: Dict[str, list] = {}
        for entry in output.features:
            raw = (entry.feature_key or "").strip()
            m = re.search(r"F-\d+", raw.upper())
            key = keys.get(m.group(0)) if m else names.get(raw.lower())
            if not key and len(batch) == 1:
                key = batch[0].key
            if key:
                out.setdefault(key, []).extend(entry.tasks)
        for key, items in out.items():  # drop duplicate titles inside a feature
            seen, unique = set(), []
            for t in items:
                k = t.title.strip().lower()
                if k and k not in seen:
                    seen.add(k)
                    unique.append(t)
            out[key] = unique[:10]
        return out

    @staticmethod
    def _task_problems(tasks_by_key: Dict[str, list], batch: List[Feature]) -> List[str]:
        problems = []
        for f in batch:
            items = tasks_by_key.get(f.key) or []
            if len(items) < 2:
                problems.append(f"Feature {f.key} '{f.name}' needs 3-8 tasks; you returned {len(items)}.")
            for t in items:
                bad = title_problems(t.title)
                if bad:
                    problems.append(f"Task title '{t.title}' {', '.join(bad)}: rewrite it in plain product "
                                    f"language and move the detail into the description.")
                if t.estimate_days > 3:
                    problems.append(f"Task '{t.title}' is estimated at {t.estimate_days} days: split it into "
                                    f"tasks of at most 3 days.")
        return problems

    def _link_feature_dependencies(self, db: Session, scope: Scope, features: List[Feature]) -> None:
        proposals = scope.filter(db.query(TaskProposal), TaskProposal).filter(
            TaskProposal.status == "PROPOSED", TaskProposal.feature_id.isnot(None)).order_by(TaskProposal.ordinal).all()
        by_feature: Dict[str, List[TaskProposal]] = {}
        for p in proposals:
            by_feature.setdefault(p.feature_id, []).append(p)
        phase_of = {f.id: f.phase_id for f in features}
        for f in features:
            mine = by_feature.get(f.id) or []
            if not mine or not f.depends_on:
                continue
            # Across phases the phase order already sequences the work; only same-phase dependencies block.
            blockers = [by_feature[d][-1].id for d in f.depends_on
                        if by_feature.get(d) and phase_of.get(d) == f.phase_id]
            first = [p for p in mine if not (p.depends_on or [])]
            for p in first:
                p.depends_on = sorted(set(blockers))

    def add_task(self, db: Session, scope: Scope, body: Dict[str, Any]) -> TaskProposal:
        plan = self.get_plan(db, scope, create=False)
        feature = db.query(Feature).filter(Feature.id == body.get("feature_id"),
                                           Feature.plan_id == plan.id).first() if plan else None
        if not feature:
            raise LookupError("Feature not found")
        estimate, _ = _snap_estimate(float(body.get("estimate_days") or 1))
        proposal = TaskProposal(
            title=str(body.get("title") or "").strip()[:500] or "New task", description=body.get("description") or "",
            module=feature.name[:120], requirement_keys=[], acceptance_criteria=body.get("acceptance_criteria") or [],
            size="S" if estimate <= 1 else ("M" if estimate <= 2 else "L"), priority="MEDIUM", target_role="FULLSTACK",
            issues=[], pm_added=True, source="MANUAL", status="PROPOSED", feature_id=feature.id,
            phase_id=feature.phase_id, estimate_days=estimate, steps=body.get("steps") or [],
            ordinal=scope.filter(db.query(TaskProposal), TaskProposal).count(), **scope.fields(),
        )
        db.add(proposal)
        feature.task_status, feature.task_error = "READY", None
        db.commit()
        self.schedule(db, scope)
        return proposal

    # ================================================================== 5. schedule
    @staticmethod
    def _has_proposals(db: Session, scope: Scope) -> bool:
        return scope.filter(db.query(TaskProposal), TaskProposal).filter(
            TaskProposal.status == "PROPOSED", TaskProposal.feature_id.isnot(None)).count() > 0

    def _members(self, db: Session, scope: Scope) -> List[MemberIn]:
        members = understanding_service.members(db, scope)
        availability: Dict[str, float] = {}
        if scope.project_id:
            for pm in db.query(ProjectMember).filter(ProjectMember.project_id == scope.project_id).all():
                availability[pm.user_id] = (pm.allocation_pct or 100) / 100.0
        return [MemberIn(ref=m.ref, role=(m.role or "FULLSTACK").upper(), availability=availability.get(m.ref, 1.0))
                for m in members]

    def schedule(self, db: Session, scope: Scope, from_date: Optional[date] = None) -> Dict[str, Any]:
        plan = self.get_plan(db, scope)
        phases = db.query(PlanPhase).filter(PlanPhase.plan_id == plan.id).order_by(PlanPhase.ordinal).all()
        feature_order = {f.id: f.ordinal or 0 for f in db.query(Feature).filter(Feature.plan_id == plan.id).all()}
        start = plan.start_date or _today()
        calendar = Calendar(start, plan.working_days or "1111100", parse_holidays(plan.holidays or []))

        # Before launch: schedule the proposals. After launch: schedule the board tasks of this plan.
        items: List[Any] = scope.filter(db.query(TaskProposal), TaskProposal).filter(
            TaskProposal.status == "PROPOSED", TaskProposal.feature_id.isnot(None)).all()
        on_board = False
        if not items and scope.project_id:
            items = db.query(Task).filter(Task.project_id == scope.project_id, Task.feature_id.isnot(None)).all()
            on_board = True

        phase_in: List[PhaseIn] = []
        if from_date and on_board:
            calendar = Calendar(max(from_date, start), plan.working_days or "1111100",
                                parse_holidays(plan.holidays or []))
            for p in phases:
                if p.end_date and p.end_date >= calendar.start:
                    remaining = calendar.slots_until(p.end_date) - (calendar.slot_of(p.start_date) if p.start_date else 0)
                    phase_in.append(PhaseIn(id=p.id, name=p.name, duration_days=max(1, remaining),
                                            start_date=max(p.start_date, calendar.start) if p.start_date else None))
                else:
                    phase_in.append(PhaseIn(id=p.id, name=p.name, duration_days=1 if p.end_date else p.duration_days))
        else:
            phase_in = [PhaseIn(id=p.id, name=p.name, duration_days=p.duration_days) for p in phases]

        # Owners the PM chose (or that are on the board) are fixed; AI suggestions are only a preference, so
        # the scheduler can hand work to whoever with the right role is free first.
        decisions = {}
        if not on_board:
            ids = [it.assignment_decision_id for it in items if it.assignment_decision_id]
            if ids:
                decisions = {d.id: d.status for d in db.query(AIDecision).filter(AIDecision.id.in_(ids)).all()}
        tasks_in = []
        for it in items:
            deps = it.depends_on if not on_board else json.loads(it.blocked_by or "[]")
            assignee = (it.assignee_ref if not on_board else it.assigned_to) or None
            locked = on_board or (bool(assignee) and decisions.get(it.assignment_decision_id) != "PROPOSED")
            role = it.target_role if not on_board else "FULLSTACK"
            done = on_board and it.status == "DONE"
            tasks_in.append(TaskIn(
                id=it.id, phase_id=it.phase_id, estimate_days=float(it.estimate_days or 1.0),
                depends_on=list(deps or []), assignee=assignee, assignee_locked=locked, role=role or "FULLSTACK",
                priority=it.priority or "MEDIUM",
                order=feature_order.get(it.feature_id, 0) * 1000 + (getattr(it, "ordinal", None) or getattr(it, "sort_order", 0) or 0),
                done=done,
            ))
        result = schedule(calendar, phase_in, tasks_in, self._members(db, scope), deadline=plan.deadline)

        names = {m.ref: m.name for m in understanding_service.members(db, scope)} if not on_board else {}
        for it in items:
            slot = result.tasks.get(it.id)
            if slot:
                it.planned_start, it.planned_end = slot.start, slot.end
                if not on_board and slot.member and slot.member != it.assignee_ref:
                    it.assignee_ref, it.assignee_name = slot.member, names.get(slot.member, slot.member)
        windows = {w.id: w for w in result.phases}
        for p in phases:
            w = windows.get(p.id)
            if w:
                p.start_date, p.end_date = w.start, w.end
        summary = {
            "scheduled_at": datetime.now(timezone.utc).isoformat(),
            "start": calendar.start.isoformat(),
            "finish": result.finish.isoformat() if result.finish else None,
            "deadline": plan.deadline.isoformat() if plan.deadline else None,
            "fits": result.fits,
            "warnings": result.warnings,
            "phases": [{"id": w.id, "name": w.name, "start": w.start.isoformat(), "end": w.end.isoformat(),
                        "duration_days": w.duration_days, "effort_days": w.effort_days,
                        "needed_days": w.needed_days, "overflow_days": w.overflow_days} for w in result.phases],
            "tasks": len(result.tasks),
        }
        plan.schedule = summary
        db.commit()
        return summary

    def replan_if_slipping(self, db: Session, project_id: str) -> Optional[Dict[str, Any]]:
        """Unfinished tasks whose end date has passed move forward (and their dependents with them)."""
        scope = Scope(project_id=project_id)
        plan = self.get_plan(db, scope, create=False)
        if not plan:
            return None
        today = _today()
        late = db.query(Task).filter(Task.project_id == project_id, Task.feature_id.isnot(None),
                                     Task.status != "DONE", Task.planned_end.isnot(None),
                                     Task.planned_end < today).count()
        last = (plan.schedule or {}).get("scheduled_at", "")
        if not late or last[:10] == today.isoformat():
            return None
        return self.schedule(db, scope, from_date=today)

    # ================================================================== readiness & launch
    def readiness(self, db: Session, scope: Scope) -> Dict[str, Any]:
        plan = self.get_plan(db, scope, create=False)
        if not plan:
            return {"has_plan": False, "ready": False, "reasons": ["No plan yet."], "features": 0, "tasks": 0}
        features = db.query(Feature).filter(Feature.plan_id == plan.id, Feature.status == "PROPOSED").all()
        proposals = scope.filter(db.query(TaskProposal), TaskProposal).filter(
            TaskProposal.status == "PROPOSED", TaskProposal.feature_id.isnot(None)).all()
        with_tasks = {p.feature_id for p in proposals}
        if scope.project_id:
            with_tasks |= {fid for (fid,) in db.query(Task.feature_id).filter(
                Task.project_id == scope.project_id, Task.feature_id.isnot(None)).all()}
        missing = [f for f in features if f.id not in with_tasks]
        unscheduled = [p for p in proposals if not p.planned_start]
        reasons = []
        if not plan.brief:
            reasons.append("WIPit hasn't read the documents yet")
        if not plan.timeline_confirmed:
            reasons.append("The timeline isn't confirmed")
        if not features:
            reasons.append("There are no features")
        if missing:
            reasons.append(f"{len(missing)} feature(s) have no tasks: " + ", ".join(f.name for f in missing[:4]))
        if proposals and unscheduled:
            reasons.append(f"{len(unscheduled)} task(s) aren't scheduled")
        return {
            "has_plan": True, "ready": not reasons and bool(proposals), "reasons": reasons,
            "features": len(features), "tasks": len(proposals),
            "features_without_tasks": [{"id": f.id, "key": f.key, "name": f.name} for f in missing],
            "fits": (plan.schedule or {}).get("fits"), "finish": (plan.schedule or {}).get("finish"),
            "deadline": plan.deadline.isoformat() if plan.deadline else None,
        }

    def materialize(self, db: Session, scope: Scope, project: Project, resolve_assignee) -> List[str]:
        """Create board tasks from the plan's proposals (no commit). Raises ValueError if the plan isn't ready."""
        status = self.readiness(db, scope)
        if not status["ready"]:
            raise ValueError("The plan isn't ready: " + "; ".join(status["reasons"]) + ".")
        proposals = scope.filter(db.query(TaskProposal), TaskProposal).filter(
            TaskProposal.status == "PROPOSED", TaskProposal.feature_id.isnot(None)).order_by(TaskProposal.ordinal).all()
        created: Dict[str, Task] = {}
        for p in proposals:
            task = Task(
                project_id=project.id, title=p.title, description=p.description or "",
                acceptance_criteria=json.dumps(p.acceptance_criteria or []), priority=p.priority or "MEDIUM",
                status="TO_DO", assigned_to=resolve_assignee(p.assignee_ref) if p.assignee_ref else None,
                expected_paths=json.dumps(p.expected_paths or []), phase_id=p.phase_id, feature_id=p.feature_id,
                estimate_days=p.estimate_days, steps=json.dumps(p.steps or []), planned_start=p.planned_start,
                planned_end=p.planned_end, sort_order=p.ordinal or 0,
            )
            db.add(task)
            db.flush()
            created[p.id] = task
            p.status, p.task_id = "COMMITTED", task.id
        # Tell each person how much work was planned for them.
        from collections import Counter
        from app.services.collab_service import collab_service
        per_user = Counter(t.assigned_to for t in created.values() if t.assigned_to)
        for uid, n in per_user.items():
            collab_service.notify(db, uid, "TASKS_ASSIGNED",
                                  f"{n} task{'' if n == 1 else 's'} planned for you in {project.name}",
                                  body="Open My tasks to see what's due first.", project_id=project.id,
                                  data={"tab": "my-tasks"})
        for p in proposals:
            deps = [created[d].id for d in (p.depends_on or []) if d in created]
            if deps:
                created[p.id].blocked_by = json.dumps(deps)
                for dep_id in deps:
                    blocker = next(t for t in created.values() if t.id == dep_id)
                    blocker.blocks = json.dumps(sorted(set(json.loads(blocker.blocks or "[]")) | {created[p.id].id}))
        return [t.id for t in created.values()]

    def commit_to_board(self, db: Session, project_id: str) -> List[str]:
        project = db.query(Project).filter(Project.id == project_id).first()
        if not project:
            raise LookupError("Project not found")
        ids = self.materialize(db, Scope(project_id=project_id), project, resolve_assignee=lambda ref: ref)
        db.commit()
        if ids:
            from app.services.job_worker import job_worker
            job_worker.enqueue(db, job_type="EMBED_TASKS", payload={"task_ids": ids}, project_id=project_id)
        self._event(db, Scope(project_id=project_id), "plan_committed", {"tasks": len(ids)})
        return ids

    @staticmethod
    def reparent_draft(db: Session, draft_id: str, project_id: str) -> None:
        plans = db.query(ProjectPlan).filter(ProjectPlan.draft_id == draft_id).all()
        for plan in plans:
            plan.project_id = project_id
            db.query(PlanPhase).filter(PlanPhase.plan_id == plan.id).update({PlanPhase.project_id: project_id},
                                                                            synchronize_session=False)
            db.query(Feature).filter(Feature.plan_id == plan.id).update({Feature.project_id: project_id},
                                                                       synchronize_session=False)

    # ================================================================== serialization
    def snapshot(self, db: Session, scope: Scope) -> Dict[str, Any]:
        plan = self.get_plan(db, scope, create=False)
        if not plan:
            return {"plan": None, "phases": [], "features": []}
        phases = db.query(PlanPhase).filter(PlanPhase.plan_id == plan.id).order_by(PlanPhase.ordinal).all()
        features = db.query(Feature).filter(Feature.plan_id == plan.id).order_by(Feature.ordinal).all()
        counts: Dict[str, Tuple[int, float]] = {}
        for p in scope.filter(db.query(TaskProposal), TaskProposal).filter(TaskProposal.status == "PROPOSED").all():
            if p.feature_id:
                n, d = counts.get(p.feature_id, (0, 0.0))
                counts[p.feature_id] = (n + 1, d + float(p.estimate_days or 0))
        on_board, first_added = 0, None
        if plan.project_id:
            for t in db.query(Task).filter(Task.project_id == plan.project_id, Task.feature_id.isnot(None)).all():
                n, d = counts.get(t.feature_id, (0, 0.0))
                counts[t.feature_id] = (n + 1, d + float(t.estimate_days or 0))
                on_board += 1
                if t.created_at and (first_added is None or t.created_at < first_added):
                    first_added = t.created_at
        return {
            "plan": {**plan_dict(plan), "tasks_on_board": on_board,
                     "added_to_board_at": first_added.isoformat() if first_added else None},
            "phases": [phase_dict(p) for p in phases],
            "features": [feature_dict(f, *counts.get(f.id, (0, 0.0))) for f in features],
        }


def plan_dict(plan: ProjectPlan) -> Dict[str, Any]:
    return {
        "id": plan.id, "project_id": plan.project_id, "draft_id": plan.draft_id,
        "brief": plan.brief or {}, "brief_status": plan.brief_status, "brief_engine": plan.brief_engine or {},
        "start_date": plan.start_date.isoformat() if plan.start_date else None,
        "deadline": plan.deadline.isoformat() if plan.deadline else None,
        "working_days": plan.working_days or "1111100", "hours_per_day": plan.hours_per_day or 6.0,
        "holidays": plan.holidays or [], "timeline_source": plan.timeline_source,
        "timeline_confirmed": bool(plan.timeline_confirmed), "cloud_allowed": bool(plan.cloud_allowed),
        "features_engine": plan.features_engine or {}, "coverage_notes": plan.coverage_notes or [],
        "schedule": plan.schedule or {},
    }


def phase_dict(p: PlanPhase) -> Dict[str, Any]:
    return {
        "id": p.id, "ordinal": p.ordinal, "name": p.name, "goal": p.goal, "duration_days": p.duration_days,
        "start_date": p.start_date.isoformat() if p.start_date else None,
        "end_date": p.end_date.isoformat() if p.end_date else None, "fixed_dates": bool(p.fixed_dates),
        "source": p.source or {},
    }


def feature_dict(f: Feature, task_count: int = 0, effort_days: float = 0.0) -> Dict[str, Any]:
    return {
        "id": f.id, "key": f.key, "name": f.name, "description": f.description, "user_value": f.user_value,
        "phase_id": f.phase_id, "priority": f.priority, "quality_notes": f.quality_notes or [],
        "sources": f.sources or [], "depends_on": f.depends_on or [], "status": f.status,
        "task_status": f.task_status, "task_error": f.task_error, "ordinal": f.ordinal,
        "task_count": task_count, "effort_days": round(effort_days, 1),
    }


planning_service = PlanningService()
