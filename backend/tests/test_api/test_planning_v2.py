"""Planning v2 (docs/plan_planning_v2.md): scheduler, plain-language checks, and the full service flow."""
import json
from datetime import date

import pytest

from app.core.ai.types import AIUnavailable, LLMResult
from app.core.ingestion.textfix import clean_pdf_text
from app.core.planning.contracts import (
    BriefCapability,
    BriefOutput,
    FeatureOut,
    FeaturesOutput,
    FeatureTasksOut,
    PhaseOut,
    TaskOut,
    TasksOutput,
    TimelineFacts,
    TimelinePhaseFact,
)
from app.core.planning.language import title_problems
from app.core.planning.scheduler import Calendar, MemberIn, PhaseIn, TaskIn, schedule
from app.models import Document, Feature, PlanPhase, Project, ProjectDraft, ProjectPlan, Task, TaskProposal
from app.services.document_service import document_service
from app.services.planning_service import planning_service
from app.services.understanding_service import Scope

MONDAY = date(2026, 11, 16)

SPEC = """# Companion App

## Chat
Users chat with the companion and see replies appear word by word. Replies must start within a second so the
conversation feels natural, and the full history of the current chat stays visible while the user scrolls.

## Memory
The companion remembers past conversations and uses them in later replies. Users must be able to see what the
companion remembers about them and delete any memory they do not want kept, at any time, from their profile page.

## Roadmap
Phase 1 (Weeks 1-2): chat. Phase 2 (Weeks 3-4): memory.
"""


class ScriptedRouter:
    def __init__(self, script):
        self.script = {k: list(v) for k, v in script.items()}
        self.prompts = {}

    def generate_json(self, task, *, user, **kwargs):
        self.prompts.setdefault(task, []).append(user)
        queue = self.script.get(task) or []
        item = queue.pop(0) if queue else None
        if item is None:
            raise AIUnavailable(task, [{"provider": "gemini", "outcome": "skipped: not available"}])
        return LLMResult(data=item, raw_text="{}", provider="gemini", provider_type="openai_compatible",
                         model="gemini-flash", latency_ms=3, repaired=False, data_egress=True)


# ----------------------------------------------------------------------------- pure functions

def test_calendar_skips_weekends_and_holidays():
    cal = Calendar(MONDAY, "1111100", {date(2026, 11, 18)})
    assert cal.day(0) == MONDAY
    assert cal.day(2) == date(2026, 11, 19)          # Wednesday is a holiday
    assert cal.day(4) == date(2026, 11, 23)          # weekend skipped
    assert cal.slots_until(date(2026, 11, 22)) == 4


def test_scheduler_respects_dependencies_capacity_and_reports_overload():
    cal = Calendar(MONDAY)
    phases = [PhaseIn("p1", "Phase 1", duration_days=2), PhaseIn("p2", "Phase 2")]
    tasks = [
        TaskIn("a", "p1", 2, role="BACKEND"),
        TaskIn("b", "p1", 1, depends_on=["a"], role="BACKEND"),        # pushes Phase 1 past its 2 days
        TaskIn("c", "p2", 1, role="FRONTEND"),
    ]
    members = [MemberIn("ali", "BACKEND"), MemberIn("sara", "FRONTEND")]
    result = schedule(cal, phases, tasks, members)
    assert result.tasks["a"].start == MONDAY and result.tasks["a"].end == date(2026, 11, 17)
    assert result.tasks["b"].start == date(2026, 11, 18)               # after its dependency
    assert result.tasks["b"].member == "ali" and result.tasks["c"].member == "sara"
    assert result.tasks["c"].start >= date(2026, 11, 18)               # phase 2 opens after phase 1's window
    overload = [w for w in result.warnings if w["kind"] == "PHASE_OVERLOAD"]
    assert overload and overload[0]["phase_id"] == "p1" and overload[0]["overflow_days"] == 1
    # 3 person-days of work fit the team's 4 in that window, so the cause is sequencing, not capacity.
    assert overload[0]["cause"] == "SEQUENCING"


def test_scheduler_spreads_flexible_phases_to_the_deadline():
    cal = Calendar(MONDAY)
    phases = [PhaseIn("p1", "A"), PhaseIn("p2", "B")]
    tasks = [TaskIn("a", "p1", 1), TaskIn("b", "p2", 3)]
    result = schedule(cal, phases, tasks, [MemberIn("x")], deadline=date(2026, 11, 27))   # 10 working days
    durations = {p.id: p.duration_days for p in result.phases}
    assert sum(durations.values()) == 10 and durations["p2"] > durations["p1"]
    assert result.fits


def test_scheduler_reports_past_deadline():
    cal = Calendar(MONDAY)
    result = schedule(cal, [PhaseIn("p1", "A", duration_days=10)], [TaskIn("a", "p1", 3)], [MemberIn("x")],
                      deadline=date(2026, 11, 20))
    assert any(w["kind"] == "PAST_DEADLINE" for w in result.warnings)


def test_cloud_provider_falls_back_to_the_next_model_when_overloaded(monkeypatch):
    import httpx
    from app.config import AIProviderSettings
    from app.core.ai.providers import OpenAICompatibleProvider

    calls = []

    def handler(request):
        model = json.loads(request.content)["model"]
        calls.append(model)
        if model == "big":
            return httpx.Response(503, json={"error": "high demand"})
        return httpx.Response(200, json={"choices": [{"message": {"content": "{\"ok\": true}"}}]})

    monkeypatch.setenv("TEST_KEY", "k")
    cfg = AIProviderSettings(type="openai_compatible", base_url="https://example.test/v1", model="big",
                             fallback_models=["small"], api_key_env="TEST_KEY")
    provider = OpenAICompatibleProvider("cloud", cfg, http=httpx.Client(transport=httpx.MockTransport(handler)))
    out = provider.complete(system="s", user="u", json_mode=False, temperature=0)
    assert out == "{\"ok\": true}" and provider.last_model == "small" and calls == ["big", "small"]
    provider.complete(system="s", user="u", json_mode=False, temperature=0)
    assert calls[-1] == "small" and calls.count("big") == 1        # the overloaded model cools down


def test_suggested_owners_are_rebalanced_but_chosen_owners_are_kept():
    cal = Calendar(MONDAY)
    tasks = [TaskIn("a", None, 2, assignee="ali", assignee_locked=False, role="BACKEND"),
             TaskIn("b", None, 2, assignee="ali", assignee_locked=False, role="BACKEND"),
             TaskIn("c", None, 2, assignee="ali", assignee_locked=True, role="BACKEND")]
    result = schedule(cal, [], tasks, [MemberIn("ali", "BACKEND"), MemberIn("baqir", "FULLSTACK")])
    assert result.tasks["a"].member == "ali" and result.tasks["b"].member == "baqir"
    assert result.tasks["c"].member == "ali"


def test_plain_language_checker():
    assert title_problems("Implement TTFT endpoint")
    assert title_problems("Add POST /api/v1/auth/register")
    assert title_problems("Keep replies under 800ms")
    assert not title_problems("Show AI replies word by word as they stream in")
    assert not title_problems("Build the iOS sign-in screen")


def test_pdf_cleanup_joins_headings_and_drops_toc_and_page_numbers():
    raw = "Contents\n7.1\nPerformance & Latency . . . . . . . 7\n7\n7.1\nPerformance & Latency\n Fast replies must be execu-\ntion ready.\n8"
    text = clean_pdf_text(raw)
    assert "7.1 Performance & Latency" in text and ". . . ." not in text
    assert "• Fast replies must be execution ready." in text
    assert not text.strip().endswith("8")


# ----------------------------------------------------------------------------- service flow

@pytest.fixture
def draft(db_session):
    d = ProjectDraft(current_step=4, data=json.dumps({
        "basics": {"name": "Companion", "archetype": "MOBILE"},
        "roster": [
            {"name": "Ali", "email": "ali@acme.com", "role": "BACKEND"},
            {"name": "Sara", "email": "sara@acme.com", "role": "FRONTEND"},
        ],
    }))
    db_session.add(d)
    db_session.commit()
    return d


def _doc(db, draft):
    doc, rejection, _ = document_service.ingest(db, draft_id=draft.id, text=SPEC)
    assert rejection is None
    doc.status = "ACCEPTED"
    db.commit()
    return {s.heading: f"sec_{s.id[:8]}" for s in db.query(Document).get(doc.id).sections}


def _brief():
    return BriefOutput(
        product_name="Companion", summary="A chat companion that remembers you.",
        capabilities=[BriefCapability(name="Chat", description="Talk to the companion")],
        timeline=TimelineFacts(phases=[
            TimelinePhaseFact(name="Phase 1", goal="Chat", duration_weeks=2, quote="Phase 1 (Weeks 1-2): chat."),
            TimelinePhaseFact(name="Phase 2", goal="Memory", duration_weeks=2, quote="Phase 2 (Weeks 3-4): memory."),
        ]),
    )


def _task(title, days=1, role="BACKEND", deps=None):
    return TaskOut(title=title, description="d", steps=["one", "two"], acceptance_criteria=["a", "b"],
                   estimate_days=days, role=role, depends_on=deps or [])


def test_full_plan_flow_from_document_to_board(db_session, draft):
    sec = _doc(db_session, draft)
    scope = Scope(draft_id=draft.id)
    features = FeaturesOutput(
        phases=[PhaseOut(name="Phase 1"), PhaseOut(name="Phase 2")],
        features=[
            FeatureOut(name="Live chat replies", description="Replies appear as they are written", phase="Phase 1",
                       quality_notes=["First words within 800ms"], source_section_ids=[sec["Chat"]],
                       quote="see replies appear word by word"),
            FeatureOut(name="Conversation memory", phase="Phase 2", depends_on=["Live chat replies"],
                       source_section_ids=[sec["Memory"]]),
        ],
    )
    first_tasks = TasksOutput(features=[FeatureTasksOut(feature_key="F-1", tasks=[
        _task("Implement TTFT endpoint", 2),                                   # jargon: triggers the retry
        _task("Show replies word by word", 1, "FRONTEND", deps=["Implement TTFT endpoint"]),
    ])])
    fixed_tasks = TasksOutput(features=[FeatureTasksOut(feature_key="F-1", tasks=[
        _task("Send replies to the app as they are written", 2),
        _task("Show replies word by word", 5, "FRONTEND", deps=["Send replies to the app as they are written"]),
        _task("Test reply speed on a phone", 0.7, "QA"),
    ])])
    router = ScriptedRouter({
        "plan_understand": [_brief()],
        "plan_features": [features],
        "plan_tasks": [first_tasks, fixed_tasks, None],       # memory feature: model unavailable
    })

    planning_service.understand(db_session, scope, router=router)
    plan = db_session.query(ProjectPlan).filter(ProjectPlan.draft_id == draft.id).one()
    phases = db_session.query(PlanPhase).filter(PlanPhase.plan_id == plan.id).order_by(PlanPhase.ordinal).all()
    assert [p.duration_days for p in phases] == [10, 10] and plan.timeline_source == "DOCUMENT"
    assert plan.deadline is not None and "<doc-" in router.prompts["plan_understand"][0]

    planning_service.update_timeline(db_session, scope, {"start_date": "2026-11-16", "confirm": True})
    planning_service.generate_features(db_session, scope, router=router)
    feats = db_session.query(Feature).filter(Feature.plan_id == plan.id).order_by(Feature.ordinal).all()
    assert [f.name for f in feats] == ["Live chat replies", "Conversation memory"]
    assert feats[0].sources[0]["verification"] != "UNVERIFIED" and feats[1].depends_on == [feats[0].id]
    assert feats[0].quality_notes == ["First words within 800ms"]

    summary = planning_service.generate_tasks(db_session, scope, router=router)
    assert "rewrite it in plain product language" in router.prompts["plan_tasks"][1]
    assert summary["tasks"] == 3 and summary["failed_features"] == ["F-2"]
    db_session.expire_all()
    memory = db_session.get(Feature, feats[1].id)
    assert memory.task_status == "FAILED" and "Gemini isn't set up" in memory.task_error

    proposals = db_session.query(TaskProposal).filter(TaskProposal.draft_id == draft.id).order_by(TaskProposal.ordinal).all()
    assert [p.estimate_days for p in proposals] == [2.0, 3.0, 0.5]           # 5 -> 3 (split hint), 0.7 -> 0.5
    assert any("splitting" in i for i in proposals[1].issues)
    assert all(p.planned_start and p.planned_end for p in proposals)
    assert proposals[1].planned_start > proposals[0].planned_end             # dependency respected
    assert proposals[0].planned_start == date(2026, 11, 16)

    status = planning_service.readiness(db_session, scope)
    assert not status["ready"] and "Conversation memory" in status["reasons"][0]

    # The PM covers the failed feature by hand; the plan becomes ready and launches onto the board.
    planning_service.add_task(db_session, scope, {"feature_id": memory.id, "title": "Remember past chats",
                                                  "estimate_days": 2})
    assert planning_service.readiness(db_session, scope)["ready"]

    project = Project(name="Companion")
    db_session.add(project)
    db_session.flush()
    planning_service.reparent_draft(db_session, draft.id, project.id)
    ids = planning_service.materialize(db_session, scope, project, resolve_assignee=lambda ref: None)
    db_session.commit()
    tasks = db_session.query(Task).filter(Task.id.in_(ids)).all()
    assert len(tasks) == 4 and all(t.phase_id and t.feature_id and t.planned_start for t in tasks)
    remember = next(t for t in tasks if t.title == "Remember past chats")
    assert remember.phase_id == phases[1].id
    assert db_session.query(Feature).filter(Feature.project_id == project.id).count() == 2


def test_understand_failure_is_readable(db_session, draft):
    _doc(db_session, draft)
    with pytest.raises(RuntimeError) as exc:
        planning_service.understand(db_session, Scope(draft_id=draft.id), router=ScriptedRouter({}))
    assert "Gemini isn't set up" in str(exc.value)


def test_understand_pause_stops_execution_without_saving(db_session, draft):
    _doc(db_session, draft)
    # Even if router has output, cancellation check prevents saving
    res = planning_service.understand(
        db_session,
        Scope(draft_id=draft.id),
        router=ScriptedRouter({}),
        is_cancelled=lambda: True
    )
    assert res == {"status": "CANCELLED"}
    plan = db_session.query(ProjectPlan).filter(ProjectPlan.draft_id == draft.id).first()
    assert plan is None or not plan.brief


def test_pause_planning_endpoint(db_session, draft):
    from app.models.job import Job
    from app.api.planning import pause_plan_step, ScopeBody
    from app.api.jobs import cancel_job

    # Create a running job
    job = Job(job_type="PLAN_UNDERSTAND", status="RUNNING", payload=json.dumps({"draft_id": draft.id}))
    db_session.add(job)
    db_session.commit()

    # Pause via planning endpoint
    body = ScopeBody(draft_id=draft.id)
    resp = pause_plan_step(body, db=db_session)
    assert resp["status"] == "PAUSED"
    assert job.id in resp["cancelled_jobs"]

    db_session.refresh(job)
    assert job.status == "CANCELLED"

    # Also test cancel_job direct endpoint
    job2 = Job(job_type="PLAN_FEATURES", status="RUNNING")
    db_session.add(job2)
    db_session.commit()

    res2 = cancel_job(job2.id, db=db_session)
    assert res2.status == "CANCELLED"

