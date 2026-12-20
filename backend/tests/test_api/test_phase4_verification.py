import os
import tempfile
import subprocess
import pytest
from app.models import (
    User, 
    Project, 
    Repository, 
    ProjectRepository, 
    ProjectMember, 
    Task, 
    Skill, 
    UserSkill, 
    MemberModuleOwnership
)
from app.core.prd_parser import smart_assign_tasks_to_users
from app.core.expertise_inferer import ExpertiseInferer, run_git_numstat
from app.api.users import (
    get_user_profile, 
    update_user_profile, 
    add_user_skill, 
    confirm_user_skill,
    add_user_domain
)
from app.schemas.team import UserProfileUpdate, SkillCreate
from app.api.projects import get_project_workload


def test_smart_assign_v2_with_capacity_and_receipts():
    """Verify Smart Assignment v2 uses role, skill, and respects capacity headroom without exceeding 100%."""
    users = [
        {
            "id": "u-lead",
            "name": "Sarah Lead",
            "role": "BACKEND",
            "seniority": "LEAD",
            "skills": ["python", "fastapi", "sql"],
            "capacity_pts_per_week": 10,
            "allocation_pct": 100,
            "assigned_points": 9  # Only 1 pt free!
        },
        {
            "id": "u-mid",
            "name": "Alex Mid",
            "role": "BACKEND",
            "seniority": "MID",
            "skills": ["python", "docker"],
            "capacity_pts_per_week": 10,
            "allocation_pct": 100,
            "assigned_points": 0  # 10 pts free!
        }
    ]

    tasks = [
        {
            "title": "Build FastAPI microservice for transactions",
            "description": "Python service with SQL database",
            "priority": "HIGH",  # 3 points!
            "target_role": "BACKEND",
            "acceptance_criteria": ["FastAPI endpoints working"]
        }
    ]

    assigned = smart_assign_tasks_to_users(tasks, users)
    assert len(assigned) == 1
    task = assigned[0]

    # Sarah Lead only had 1 pt free, so a 3-pt task would exceed capacity (120%).
    # Alex Mid has 10 pts free, so Alex must win the assignment!
    assert task["assigned_to"] == "u-mid"
    assert task["assigned_user_name"] == "Alex Mid"
    assert "assignment_receipt" in task
    receipt = task["assignment_receipt"]
    assert receipt.startswith("Suggested Alex Mid")
    # Every factor is named, missing data is stated honestly, and alternatives are listed.
    for part in ("role ", "skills ", "ownership no code-ownership data", "workload ", "Alternatives: Sarah Lead"):
        assert part in receipt


def test_user_profile_enrichment_and_skills(db_session):
    """Verify user profile enrichment, skill addition, and confirmation."""
    user = User(name="Elena Rostova", email="elena@company.org", role="PM")
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)

    # 1. Update profile
    update_in = UserProfileUpdate(
        title="Staff Technical PM",
        seniority="SENIOR",
        years_experience=8,
        timezone="Europe/London",
        notes="Specialized in fintech systems."
    )
    profile = update_user_profile(user_id=user.id, profile_in=update_in, db=db_session)
    assert profile.title == "Staff Technical PM"
    assert profile.seniority == "SENIOR"
    assert profile.years_experience == 8
    assert profile.timezone == "Europe/London"

    # 2. Add manual skill
    skill_in = SkillCreate(name="Agile Architecture", category="DOMAIN", proficiency=4)
    skill_item = add_user_skill(user_id=user.id, skill_in=skill_in, db=db_session)
    assert skill_item.name == "Agile Architecture"
    assert skill_item.confirmed is True

    # 3. Add inferred skill and confirm it
    inferred_in = SkillCreate(name="Python", category="LANGUAGE", proficiency=2, source="INFERRED", confirmed=False)
    inferred_item = add_user_skill(user_id=user.id, skill_in=inferred_in, db=db_session)
    assert inferred_item.source == "INFERRED"
    assert inferred_item.confirmed is False

    confirmed_item = confirm_user_skill(user_id=user.id, skill_id=inferred_item.id, db=db_session)
    assert confirmed_item.confirmed is True

    # 4. Add domain tag
    domain_res = add_user_domain(user_id=user.id, domain_payload={"domain": "Fintech"}, db=db_session)
    assert domain_res["status"] == "SUCCESS"

    # 5. Fetch full profile
    full_profile = get_user_profile(user_id=user.id, db=db_session)
    assert len(full_profile.skills) == 2
    assert "Fintech" in full_profile.domains


def test_expertise_inference_idempotency_and_no_overwrite(db_session):
    """Verify running inference twice does not duplicate skills or overwrite confirmed skills."""
    with tempfile.TemporaryDirectory() as temp_repo:
        subprocess.run(["git", "init", temp_repo], check=True, capture_output=True)
        subprocess.run(["git", "-C", temp_repo, "config", "user.name", "Dev Alice"], check=True)
        subprocess.run(["git", "-C", temp_repo, "config", "user.email", "alice@test.local"], check=True)

        # Create files and commit
        py_file = os.path.join(temp_repo, "service.py")
        with open(py_file, "w") as f:
            f.write("# Python code\n" * 50)
        subprocess.run(["git", "-C", temp_repo, "add", "."], check=True)
        subprocess.run(["git", "-C", temp_repo, "commit", "-m", "Initial python commit"], check=True)

        user = User(name="Dev Alice", email="alice@test.local", role="BACKEND")
        repo = Repository(name="Inference Repo", local_path=temp_repo)
        project = Project(name="Inference Project", archetype="API")
        db_session.add_all([user, repo, project])
        db_session.commit()

        link = ProjectRepository(project_id=project.id, repo_id=repo.id, is_primary=True)
        member = ProjectMember(project_id=project.id, user_id=user.id, project_role="BACKEND")
        db_session.add_all([link, member])
        db_session.commit()

        # Pre-seed a confirmed skill manually
        skill = Skill(name="Python", category="LANGUAGE")
        db_session.add(skill)
        db_session.flush()
        manual_skill = UserSkill(
            user_id=user.id,
            skill_id=skill.id,
            proficiency=4,  # Manually marked Expert!
            source="MANUAL",
            confirmed=True
        )
        db_session.add(manual_skill)
        db_session.commit()

        # Run inference 1st time
        inferer = ExpertiseInferer(db_session)
        res1 = inferer.infer_and_persist(project.id)
        assert res1["status"] == "SUCCESS"

        # Check manual skill proficiency was NOT overwritten
        check1 = db_session.query(UserSkill).filter(UserSkill.user_id == user.id, UserSkill.skill_id == skill.id).first()
        assert check1.proficiency == 4
        assert check1.source == "MANUAL"
        assert check1.confirmed is True

        # Run inference 2nd time (test idempotency)
        res2 = inferer.infer_and_persist(project.id)
        assert res2["status"] == "SUCCESS"

        skills_count = db_session.query(UserSkill).filter(UserSkill.user_id == user.id).count()
        assert skills_count == 1  # No duplicate rows created!


def test_project_workload_and_overload_calculation(db_session):
    """Verify workload calculation, effective capacity, and overload risk detection."""
    user = User(name="Charlie", email="charlie@team.com", role="FRONTEND")
    project = Project(name="Workload Project", archetype="SAAS")
    db_session.add_all([user, project])
    db_session.commit()

    member = ProjectMember(
        project_id=project.id,
        user_id=user.id,
        project_role="FRONTEND",
        capacity_pts_per_week=5,
        allocation_pct=100
    )
    db_session.add(member)

    # Assign 2 CRITICAL tasks (5 pts each = 10 pts total vs 5 pts capacity -> 200% load!)
    t1 = Task(project_id=project.id, title="Critical auth bug", status="IN_REVIEW", priority="CRITICAL", assigned_to=user.id)
    t2 = Task(project_id=project.id, title="Critical UI freeze", status="TO_DO", priority="CRITICAL", assigned_to=user.id)
    db_session.add_all([t1, t2])
    db_session.commit()

    workload = get_project_workload(project_id=project.id, db=db_session)
    assert workload.total_open_tasks == 2
    assert workload.total_open_points == 10
    assert len(workload.members) == 1

    charlie_load = workload.members[0]
    assert charlie_load.open_points == 10
    assert charlie_load.effective_capacity == 5
    assert charlie_load.load_pct == 200
    assert charlie_load.is_overloaded is True
    assert workload.overloaded_members_count == 1
    assert workload.suggested_rebalances_available is True
