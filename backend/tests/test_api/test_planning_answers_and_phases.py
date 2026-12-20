"""
Reported on the Plan flow (wipit.dev):

1. Questions the document left open could only be read, not answered. The PM now answers them in place; the brief
   is rewritten to match, the questions close, and the answers survive "Read again" and reach later steps.
2. Phase lengths came straight from the document (a PRD's "Phase 1: 20 weeks" became 100 working days even when the
   PM gave the project 5 weeks). Suggested lengths now always fit the working days available.
3. A document without phases gets phases suggested for the time there is.
4. "Plan again" takes optional guidance (what was missed, what to focus on) that reaches the model.
5. The plan's history is kept and readable after its tasks are on the board.
"""
import json

import pytest

from app.core.ai.types import AIUnavailable, LLMResult
from app.core.planning import phase_fit
from app.core.planning.contracts import (
    BriefCapability,
    BriefOutput,
    FeatureOut,
    FeaturesOutput,
    PhaseAdviceItem,
    PhaseAdviceOutput,
    PhaseOut,
    TimelineFacts,
    TimelinePhaseFact,
)
from app.models import ProjectDraft, ProjectPlan
from app.services.document_service import document_service
from app.services.planning_service import planning_service
from app.services.understanding_service import Scope

QUESTION = ("Should Phase 1 support split-cart checkout across multiple distributors in one WhatsApp message, or "
            "consolidate to the highest-coverage single distributor?")

SPEC = """# Pharmacy ordering

## Ordering
Pharmacies order medicines from distributors through WhatsApp. The assistant reads the order, finds which
distributors stock each item and sends back a quote the pharmacist can confirm with one reply. Pharmacists must
be able to see every order they placed, its status and the distributor that accepted it, from a simple web page.
Distributors must be able to update their stock lists every morning so quotes only include medicines in stock.

## Payments
Pharmacies pay distributors on delivery or through a monthly statement. The assistant must send each pharmacy a
statement at the end of the month listing every delivered order, the amount owed and how to pay it.

## Roadmap
Phase 1 (20 weeks): ordering. Phase 2 (12 weeks): payments.
"""


class Router:
    """Scripted model: answers per task in order; None means "no model available"."""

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


def _brief(**over):
    base = dict(
        product_name="RxOrder", summary="Pharmacies order medicines on WhatsApp.",
        capabilities=[BriefCapability(name="Order on WhatsApp", description="Send an order as a message")],
        constraints=["Replies within 5 seconds"],
        timeline=TimelineFacts(phases=[
            TimelinePhaseFact(name="Phase 1", goal="Ordering", duration_weeks=20, quote="Phase 1 (20 weeks): ordering."),
            TimelinePhaseFact(name="Phase 2", goal="Payments", duration_weeks=12, quote="Phase 2 (12 weeks): payments."),
        ]),
        open_questions=[QUESTION, "Which payment methods come first?"],
    )
    base.update(over)
    return BriefOutput(**base)


@pytest.fixture
def scope(db_session):
    draft = ProjectDraft(current_step=4, data=json.dumps({"basics": {"name": "RxOrder"}, "roster": []}))
    db_session.add(draft)
    db_session.commit()
    doc, rejection, _ = document_service.ingest(db_session, draft_id=draft.id, text=SPEC)
    assert rejection is None
    doc.status = "ACCEPTED"
    db_session.commit()
    return Scope(draft_id=draft.id)


def _understood(db, scope, brief=None):
    planning_service.understand(db, scope, router=Router({"plan_understand": [brief or _brief()]}))
    return db.query(ProjectPlan).filter(ProjectPlan.draft_id == scope.draft_id).one()


# ----------------------------------------------------------------------------- 1. answering open questions

def test_answering_an_open_question_updates_the_brief_and_closes_it(db_session, scope):
    plan = _understood(db_session, scope)
    revised = _brief(
        summary="Pharmacies order medicines on WhatsApp and get one quote from the best-stocked distributor.",
        capabilities=[BriefCapability(name="Order on WhatsApp", description="Send an order as a message"),
                      BriefCapability(name="Second quote for missing items", description="Optional extra quote")],
        out_of_scope=["Split-cart checkout across distributors (later phase)"],
        timeline=TimelineFacts(),                     # the model may not touch document facts
        open_questions=[],
    )
    router = Router({"plan_understand": [revised]})
    answer = "Consolidate to one distributor in Phase 1, with an optional second quote for missing items."
    out = planning_service.answer_questions(db_session, scope, [{"question": QUESTION, "answer": answer}],
                                            router=router)
    assert answer in router.prompts["plan_understand"][0]
    db_session.refresh(plan)
    brief = plan.brief
    assert brief["open_questions"] == ["Which payment methods come first?"]          # only the answered one closes
    assert brief["answered_questions"] == [{"question": QUESTION, "answer": answer}]
    assert "best-stocked distributor" in brief["summary"]
    assert any(c["name"] == "Second quote for missing items" for c in brief["capabilities"])
    assert len(brief["timeline"]["phases"]) == 2                                     # kept from the document
    assert {"summary", "what it does", "not part of this project"} <= set(out["changed"])
    assert out["note"] is None

    # Reading the documents again keeps the answer and keeps the question closed
    plan = _understood(db_session, scope)
    assert plan.brief["answered_questions"][0]["answer"] == answer
    assert QUESTION not in plan.brief["open_questions"]

    # ... and planning features sends the answer to the model
    planning_service.update_timeline(db_session, scope, {"start_date": "2026-12-07", "confirm": True})
    feats = FeaturesOutput(phases=[PhaseOut(name="Phase 1"), PhaseOut(name="Phase 2")],
                           features=[FeatureOut(name="Order on WhatsApp", phase="Phase 1")])
    router = Router({"plan_features": [feats]})
    planning_service.generate_features(db_session, scope, router=router)
    assert "optional second quote" in router.prompts["plan_features"][0]


def test_answers_are_kept_even_without_a_model(db_session, scope):
    _understood(db_session, scope)
    out = planning_service.answer_questions(db_session, scope, [{"question": QUESTION, "answer": "One distributor."}],
                                            router=Router({}))
    assert "wasn't rewritten" in out["note"] and out["changed"] == []
    assert out["plan"]["brief"]["answered_questions"][0]["answer"] == "One distributor."
    assert QUESTION not in out["plan"]["brief"]["open_questions"]
    with pytest.raises(ValueError):
        planning_service.answer_questions(db_session, scope, [{"question": QUESTION, "answer": "  "}], router=Router({}))


# ----------------------------------------------------------------------------- 2 & 3. phase lengths

def test_fit_always_adds_up_to_the_days_available():
    assert phase_fit.fit([4, 1, 1.5], 22) == [13, 4, 5]
    for days in (2, 5, 9, 25, 61, 130):
        for weights in ([1], [1, 1], [100, 1, 1], [0, 0, 3], [5, 3, 2, 1, 1]):
            if days < len(weights):
                continue
            parts = phase_fit.fit(weights, days)
            assert sum(parts) == days and min(parts) >= 1
    with pytest.raises(ValueError):
        phase_fit.fit([1, 1, 1], 2)


def test_document_phase_lengths_are_fitted_to_a_short_deadline(db_session, scope):
    """The PM gives 5 weeks (25 working days); the document's 20 + 12 weeks must not survive as 100 + 60 days."""
    _understood(db_session, scope)
    advice = PhaseAdviceOutput(phases=[
        PhaseAdviceItem(name="Phase 1", share_percent=70, reason="Ordering is most of the product."),
        PhaseAdviceItem(name="Phase 2", share_percent=30, reason="Payments build on ordering."),
    ], advice="Cut payment methods before cutting ordering.")
    router = Router({"plan_features": [advice]})
    out = planning_service.advise_phases(db_session, scope, 25,
                                         [{"name": "Phase 1", "goal": "Ordering"}, {"name": "Phase 2", "goal": "Payments"}],
                                         router=router)
    days = [p["duration_days"] for p in out["phases"]]
    assert sum(days) + out["buffer_days"] == 25 and out["buffer_days"] == 2
    assert days == [16, 7]
    assert out["phases"][0]["reason"] == "Ordering is most of the product."
    assert "25" in router.prompts["plan_features"][0] and "Cut payment methods" in out["advice"]
    assert out["engine"]["model"] == "gemini-flash"


def test_advice_without_a_model_still_fits_and_keeps_the_pms_phases(db_session, scope):
    _understood(db_session, scope)
    out = planning_service.advise_phases(db_session, scope, 20, [
        {"name": "Design"}, {"name": "Build the core"}, {"name": "Testing"}, {"name": "Launch"}], router=Router({}))
    assert [p["name"] for p in out["phases"]] == ["Design", "Build the core", "Testing", "Launch"]
    days = [p["duration_days"] for p in out["phases"]]
    assert sum(days) == 18 and out["buffer_days"] == 2
    assert days[1] == max(days)                                     # building gets the most time
    assert out["engine"]["engine"] == "HEURISTIC"


def test_phases_are_suggested_when_the_document_has_none(db_session, scope):
    _understood(db_session, scope, _brief(timeline=TimelineFacts()))
    out = planning_service.advise_phases(db_session, scope, 40, [], router=Router({}))
    assert out["proposed_new_phases"] is True and 3 <= len(out["phases"]) <= 5
    assert sum(p["duration_days"] for p in out["phases"]) + out["buffer_days"] == 40
    short = planning_service.advise_phases(db_session, scope, 6, None, router=Router({}))
    assert len(short["phases"]) == 2 and sum(p["duration_days"] for p in short["phases"]) == 6


def test_a_model_proposal_with_bad_shares_falls_back_to_rules(db_session, scope):
    _understood(db_session, scope)
    junk = PhaseAdviceOutput(phases=[PhaseAdviceItem(name="Phase 1", share_percent=0)], advice="")
    out = planning_service.advise_phases(db_session, scope, 25, [{"name": "Phase 1"}, {"name": "Phase 2"}],
                                         router=Router({"plan_features": [junk]}))
    assert sum(p["duration_days"] for p in out["phases"]) + out["buffer_days"] == 25


# ----------------------------------------------------------------------------- 4. guidance

def test_plan_again_guidance_reaches_the_model_and_the_history(db_session, scope):
    _understood(db_session, scope)
    planning_service.update_timeline(db_session, scope, {"start_date": "2026-12-07", "confirm": True})
    feats = FeaturesOutput(phases=[PhaseOut(name="Phase 1"), PhaseOut(name="Phase 2")],
                           features=[FeatureOut(name="Order on WhatsApp", phase="Phase 1")])
    router = Router({"plan_features": [feats]})
    planning_service.generate_features(db_session, scope, router=router,
                                       guidance="You missed distributor onboarding. Focus on the quote flow.")
    prompt = router.prompts["plan_features"][0]
    assert "<pm-guidance>" in prompt and "distributor onboarding" in prompt

    history = planning_service.history(db_session, scope)
    kinds = [h["type"] for h in history]
    assert kinds[:3] == ["plan_features_generated", "plan_timeline_confirmed", "plan_understood"]
    assert history[0]["data"]["guidance"].startswith("You missed distributor onboarding")


# ----------------------------------------------------------------------------- 5. history after launch (API)

def test_history_and_board_count_are_served_for_a_project(client, db_session):
    from app.models import Feature, Project, Task
    project = Project(name="RxOrder")
    db_session.add(project)
    db_session.commit()
    scope = Scope(project_id=project.id)
    plan = planning_service.get_plan(db_session, scope)
    plan.brief = _brief().model_dump()
    plan.brief_status = "CONFIRMED"
    feature = Feature(plan_id=plan.id, project_id=project.id, key="F-1", name="Order on WhatsApp", status="PROPOSED")
    db_session.add(feature)
    db_session.flush()
    db_session.add(Task(project_id=project.id, title="Read an order message", feature_id=feature.id, status="TO_DO"))
    db_session.commit()
    planning_service._event(db_session, scope, "plan_committed", {"tasks": 1})

    snap = client.get(f"/api/v1/planning?project_id={project.id}").json()
    assert snap["plan"]["tasks_on_board"] == 1 and snap["plan"]["added_to_board_at"]
    hist = client.get(f"/api/v1/planning/history?project_id={project.id}").json()
    assert hist[0]["type"] == "plan_committed" and hist[0]["data"] == {"tasks": 1}

    res = client.post("/api/v1/planning/phases/advice", json={"project_id": project.id, "available_days": 2,
                                                              "phases": [{"name": "A"}, {"name": "B"}, {"name": "C"}]})
    assert res.status_code == 422 and "don't fit" in res.json()["detail"]


def test_new_planning_routes_are_closed_to_people_outside_the_project(client):
    def signup(name):
        r = client.post("/api/v1/auth/signup", json={"email": f"{name}@acme.com", "password": "pass1234", "name": name})
        return {"Authorization": f"Bearer {r.json()['access_token']}"}
    owner, stranger = signup("owner"), signup("stranger")
    pid = client.post("/api/v1/projects", json={"name": "Private"}, headers=owner).json()["id"]
    for method, url, body in (
        ("get", f"/api/v1/planning/history?project_id={pid}", None),
        ("post", "/api/v1/planning/brief/answers", {"project_id": pid, "answers": [{"question": "q", "answer": "a"}]}),
        ("post", "/api/v1/planning/phases/advice", {"project_id": pid, "available_days": 10}),
    ):
        res = getattr(client, method)(url, headers=stranger, **({"json": body} if body else {}))
        assert res.status_code in (403, 404), (url, res.status_code)
    assert client.get(f"/api/v1/planning/history?project_id={pid}", headers=owner).status_code == 200
