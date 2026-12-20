"""Teams, invitations, notifications and per-project access (owner / PM-PO / member)."""
import json


def _signup(client, name):
    email = f"{name.lower()}@acme.com"
    res = client.post("/api/v1/auth/signup", json={"email": email, "password": "pass1234", "name": name})
    assert res.status_code == 201, res.text
    body = res.json()
    return {"Authorization": f"Bearer {body['access_token']}"}, body["user"]["id"]


def _notifications(client, auth):
    return client.get("/api/v1/notifications", headers=auth).json()["items"]


def _team(client, auth, project_id, role):
    teams = client.get(f"/api/v1/projects/{project_id}/teams", headers=auth).json()["teams"]
    found = next((t for t in teams if t["role"] == role), None)
    if found:
        return found
    teams = client.post(f"/api/v1/projects/{project_id}/teams", json={"role": role}, headers=auth).json()["teams"]
    return next(t for t in teams if t["role"] == role)


def test_invite_accept_reject_and_access(client):
    a, a_id = _signup(client, "Alice")
    b, b_id = _signup(client, "Bob")
    c, c_id = _signup(client, "Cara")

    pid = client.post("/api/v1/projects", json={"name": "Presence"}, headers=a).json()["id"]
    projects = client.get("/api/v1/projects", headers=a).json()
    assert [(p["id"], p["access"]) for p in projects] == [(pid, "OWNER")]
    pm = _team(client, a, pid, "PM")
    assert [m["user_id"] for m in pm["members"]] == [a_id] and pm["members"][0]["is_owner"]

    # Only registered people can be found and invited
    assert [u["id"] for u in client.get("/api/v1/people/search?q=bob", headers=a).json()] == [b_id]
    backend = _team(client, a, pid, "BACKEND")
    frontend = _team(client, a, pid, "FRONTEND")
    res = client.post(f"/api/v1/projects/{pid}/invitations", json={"user_id": b_id, "team_id": backend["id"]}, headers=a)
    assert res.status_code == 200 and res.json()["status"] == "PENDING"

    # Bob is not in the project until he answers
    assert client.get(f"/api/v1/projects/{pid}", headers=b).status_code == 404
    invite = next(n for n in _notifications(client, b) if n["kind"] == "INVITE")
    assert invite["data"]["invitation_status"] == "PENDING" and len(invite["data"]["teams"]) == 3

    # Declining with a preference tells Alice
    inv_id = invite["data"]["invitation_id"]
    res = client.post(f"/api/v1/invitations/{inv_id}/reject", json={"preferred_team_id": frontend["id"], "note": "I do UI"},
                      headers=b)
    assert res.status_code == 200 and res.json()["preferred_team_name"] == "Frontend"
    rejected = next(n for n in _notifications(client, a) if n["kind"] == "INVITE_REJECTED")
    assert rejected["data"]["preferred_team_name"] == "Frontend" and "I do UI" in rejected["body"]
    assert client.post(f"/api/v1/invitations/{inv_id}/accept", headers=b).status_code == 422   # already answered

    # A new invite to the team he asked for; accepting adds him and tells Alice
    inv2 = client.post(f"/api/v1/projects/{pid}/invitations", json={"user_id": b_id, "team_id": frontend["id"]},
                       headers=a).json()["id"]
    assert client.post(f"/api/v1/invitations/{inv2}/accept", headers=b).status_code == 200
    assert any(n["kind"] == "INVITE_ACCEPTED" for n in _notifications(client, a))
    assert [(p["id"], p["access"]) for p in client.get("/api/v1/projects", headers=b).json()] == [(pid, "MEMBER")]

    # A member can read the project, its teams and progress, but can't change anything
    assert client.get(f"/api/v1/projects/{pid}", headers=b).status_code == 200
    assert client.get(f"/api/v1/projects/{pid}/teams", headers=b).json()["invitations"] == []
    assert client.get(f"/api/v1/projects/{pid}/my-progress", headers=b).status_code == 200
    assert client.get(f"/api/v1/projects/{pid}/settings", headers=b).status_code == 403
    assert client.put(f"/api/v1/projects/{pid}", json={"name": "Hacked"}, headers=b).status_code == 403
    assert client.post(f"/api/v1/projects/{pid}/teams", json={"role": "QA"}, headers=b).status_code == 403
    assert client.post("/api/v1/tasks", json={"title": "Mine", "project_id": pid}, headers=b).status_code == 403

    # Tasks: assigning notifies; members see only their own
    t1 = client.post("/api/v1/tasks", json={"title": "Chat screen", "project_id": pid}, headers=a).json()["id"]
    t2 = client.post("/api/v1/tasks", json={"title": "Server", "project_id": pid}, headers=a).json()["id"]
    assert client.put(f"/api/v1/tasks/{t1}", json={"assigned_to": b_id}, headers=a).status_code == 200
    assert any(n["kind"] == "TASK_ASSIGNED" for n in _notifications(client, b))
    assert [t["id"] for t in client.get(f"/api/v1/tasks?project_id={pid}", headers=b).json()] == [t1]
    assert {t["id"] for t in client.get(f"/api/v1/tasks?project_id={pid}", headers=a).json()} == {t1, t2}
    assert client.get(f"/api/v1/tasks/{t1}", headers=b).status_code == 200
    assert client.get(f"/api/v1/tasks/{t2}", headers=b).status_code == 403
    assert client.patch(f"/api/v1/tasks/{t1}/status", json={"status": "DONE"}, headers=b).status_code == 403
    mine = client.get("/api/v1/me/tasks", headers=b).json()
    assert [t["id"] for t in mine["tasks"]] == [t1] and mine["tasks"][0]["project_name"] == "Presence"

    # A second PM/PO can manage, but nobody can remove the creator from the PM/PO team
    inv3 = client.post(f"/api/v1/projects/{pid}/invitations", json={"user_id": c_id, "team_id": pm["id"]}, headers=a).json()["id"]
    client.post(f"/api/v1/invitations/{inv3}/accept", headers=c)
    assert client.put(f"/api/v1/projects/{pid}", json={"name": "Presence v2"}, headers=c).status_code == 200
    res = client.delete(f"/api/v1/teams/{pm['id']}/members/{a_id}", headers=c)
    assert res.status_code == 422 and "creator" in res.json()["detail"]
    assert client.delete(f"/api/v1/teams/{pm['id']}/members/{a_id}", headers=b).status_code == 403

    # Removing Bob from his only team takes him out of the project and frees his tasks
    assert client.delete(f"/api/v1/teams/{frontend['id']}/members/{b_id}", headers=a).status_code == 204
    assert client.get(f"/api/v1/projects/{pid}", headers=b).status_code == 404
    assert client.get(f"/api/v1/tasks/{t1}", headers=a).json()["assigned_to"] is None


def test_projects_are_private_to_their_people(client):
    a, _ = _signup(client, "Ann")
    b, b_id = _signup(client, "Ben")
    pa = client.post("/api/v1/projects", json={"name": "Ann's"}, headers=a).json()["id"]
    pb = client.post("/api/v1/projects", json={"name": "Ben's"}, headers=b).json()["id"]
    assert [p["id"] for p in client.get("/api/v1/projects", headers=a).json()] == [pa]
    assert [p["id"] for p in client.get("/api/v1/projects", headers=b).json()] == [pb]
    assert client.get(f"/api/v1/projects/{pb}", headers=a).status_code == 404
    assert client.get(f"/api/v1/tasks?project_id={pb}", headers=a).status_code == 404
    # People are added by invitation only
    assert client.post("/api/v1/users", json={"name": "X", "email": "x@acme.com", "role": "PM"}, headers=a).status_code == 403
    # Drafts belong to whoever started them
    draft = client.post("/api/v1/projects/drafts", json={"current_step": 1, "data": {}}, headers=a).json()["id"]
    assert client.get(f"/api/v1/projects/drafts/{draft}", headers=b).status_code == 404
    assert [d["id"] for d in client.get("/api/v1/projects/drafts", headers=b).json()] == []


def test_unregistered_people_cannot_be_invited(client):
    a, _ = _signup(client, "Owner")
    pid = client.post("/api/v1/projects", json={"name": "P"}, headers=a).json()["id"]
    team = _team(client, a, pid, "BACKEND")
    from app.models import User
    from app.database import SessionLocal  # noqa: F401  (session comes from the client fixture's override)
    res = client.post(f"/api/v1/projects/{pid}/invitations", json={"user_id": "nobody", "team_id": team["id"]}, headers=a)
    assert res.status_code == 422 and "account" in res.json()["detail"]
    assert User  # imported for clarity of the rule being tested


def test_signed_in_launch_invites_the_roster(client):
    owner, owner_id = _signup(client, "Olga")
    _, pia_id = _signup(client, "Pia")
    launch = {"basics": {"name": "Launched", "archetype": "MOBILE"},
              "roster": [{"name": "Pia", "email": "pia@acme.com", "role": "FRONTEND"}],
              "backlog": [], "automation": {"preset": "BALANCED"}}
    res = client.post("/api/v1/projects/onboard", json=launch, headers=owner)
    assert res.status_code == 201, res.text
    pid = res.json()["project_id"]
    teams = client.get(f"/api/v1/projects/{pid}/teams", headers=owner).json()
    pm = next(t for t in teams["teams"] if t["role"] == "PM")
    assert [m["user_id"] for m in pm["members"]] == [owner_id]
    frontend = next(t for t in teams["teams"] if t["role"] == "FRONTEND")
    assert frontend["members"] == []                                   # invited, not added
    assert [(i["invitee_id"], i["status"]) for i in teams["invitations"]] == [(pia_id, "PENDING")]

    # Someone without an account gets an email invitation that waits for them to sign up (it used to be a 422,
    # which made the wizard's team step a dead end for anyone whose teammates weren't on WIPit yet).
    launch["basics"]["name"] = "Another"
    launch["roster"] = [{"name": "Ghost", "email": "ghost@nowhere.com", "role": "BACKEND"}]
    res = client.post("/api/v1/projects/onboard", json=launch, headers=owner)
    assert res.status_code == 201, res.text
    invites = client.get(f"/api/v1/projects/{res.json()['project_id']}/teams", headers=owner).json()["invitations"]
    assert [(i["invitee_id"], i["invitee_email"], i["awaiting_signup"]) for i in invites] == [
        (None, "ghost@nowhere.com", True)]


def test_member_cannot_upload_or_plan(client):
    a, _ = _signup(client, "Abe")
    b, b_id = _signup(client, "Bea")
    pid = client.post("/api/v1/projects", json={"name": "P"}, headers=a).json()["id"]
    team = _team(client, a, pid, "QA")
    inv = client.post(f"/api/v1/projects/{pid}/invitations", json={"user_id": b_id, "team_id": team["id"]}, headers=a).json()["id"]
    client.post(f"/api/v1/invitations/{inv}/accept", headers=b)
    res = client.post("/api/v1/documents", data={"project_id": pid, "text": "The app must let users sign in. " * 20}, headers=b)
    assert res.status_code == 403
    assert client.post("/api/v1/planning/understand", json={"project_id": pid}, headers=b).status_code == 403
    assert client.get(f"/api/v1/planning?project_id={pid}", headers=b).status_code == 200
    assert client.get(f"/api/v1/projects/{pid}/risks", headers=b).status_code == 403


def test_project_named_in_body_is_checked_even_without_json_header(client):
    a, _ = _signup(client, "Amy")
    b, _ = _signup(client, "Bo")
    pa = client.post("/api/v1/projects", json={"name": "A"}, headers=a).json()["id"]
    pb = client.post("/api/v1/projects", json={"name": "B"}, headers=b).json()["id"]
    import json as _json
    # Amy names her own project in the query and Bo's in a body sent without a Content-Type
    res = client.post(f"/api/v1/tasks?project_id={pa}", content=_json.dumps({"title": "x", "project_id": pb}),
                      headers={**a, "Content-Type": "text/plain"})
    assert res.status_code in (404, 403)


def test_draft_jobs_cannot_be_cancelled_by_someone_else(client, db_session):
    from app.models import Job
    a, _ = _signup(client, "Dan")
    b, _ = _signup(client, "Eve")
    draft = client.post("/api/v1/projects/drafts", json={"current_step": 1, "data": {}}, headers=a).json()["id"]
    job = Job(job_type="PLAN_UNDERSTAND", project_id=None, payload=json.dumps({"draft_id": draft}), status="QUEUED")
    orphan = Job(job_type="X", project_id=None, payload="{}", status="QUEUED")
    db_session.add_all([job, orphan])
    db_session.commit()
    assert client.post(f"/api/v1/jobs/{job.id}/cancel", headers=b).status_code == 404
    assert client.post(f"/api/v1/jobs/{orphan.id}/cancel", headers=b).status_code == 404
    assert client.post(f"/api/v1/jobs/{job.id}/cancel", headers=a).status_code == 200
