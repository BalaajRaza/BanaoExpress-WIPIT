import logging
from typing import List, Optional, Dict, Any
from sqlalchemy.orm import Session

from app.core.task_status import normalize as normalize_status
from app.models import Repository, Project, User, ProjectMember
from app.schemas.task import TaskCreate
from app.schemas.prd import PRDTaskProposal
from app.core.prd_parser import (
    PRDParser,
    smart_assign_tasks_to_users
)
from app.services.task_service import TaskService
from app.services.event_bus import event_bus

logger = logging.getLogger("wipit.services.prd")


class PRDService:
    def __init__(self):
        self.task_service = TaskService()
        self.parser = PRDParser()

    def parse_prd(
        self,
        db: Session,
        text_content: str,
        fallback_title: str,
        archetype: Optional[str] = None,
        intent: Optional[str] = None,
        project_id: Optional[str] = None,
        candidate_roster: Optional[List[Dict[str, Any]]] = None,
        parser: Optional[PRDParser] = None
    ) -> Dict[str, Any]:
        """
        Deconstruct PRD text into structured tasks and assign to relevant project members.
        """
        active_parser = parser or self.parser
        parsed_result = active_parser.parse_prd(
            text=text_content,
            fallback_title=fallback_title,
            archetype=archetype,
            intent=intent
        )

        # Retrieve eligible assignees: prefer candidate roster if provided (onboarding),
        # else project members if project_id is provided, else active users
        user_dicts: List[Dict[str, Any]] = []
        if candidate_roster:
            user_dicts = [
                {
                    "id": r.get("email") or r.get("name"),
                    "name": r.get("name", ""),
                    "role": r.get("role", "FULLSTACK"),
                    "email": r.get("email", "")
                }
                for r in candidate_roster if r.get("name") or r.get("email")
            ]
        elif project_id:
            members = (
                db.query(User, ProjectMember)
                .join(ProjectMember, User.id == ProjectMember.user_id)
                .filter(ProjectMember.project_id == project_id, User.is_active == True)
                .all()
            )
            if members:
                from app.models import MemberModuleOwnership, Skill, UserSkill
                ownership_rows = (
                    db.query(MemberModuleOwnership)
                    .filter(MemberModuleOwnership.project_id == project_id)
                    .all()
                )
                ownership_by_user = {}
                for row in ownership_rows:
                    ownership_by_user.setdefault(row.user_id, {})[row.path_prefix] = row.share

                for u, pm in members:
                    user_skills = [
                        s.name for s, us in db.query(Skill, UserSkill)
                        .join(UserSkill, Skill.id == UserSkill.skill_id)
                        .filter(UserSkill.user_id == u.id, UserSkill.confirmed == True)
                        .all()
                    ]
                    user_dicts.append({
                        "id": u.id,
                        "name": u.name,
                        "role": pm.project_role or u.role,
                        "email": u.email,
                        "seniority": u.seniority,
                        "skills": user_skills,
                        "module_ownership": ownership_by_user.get(u.id, {}),
                        "capacity_pts_per_week": pm.capacity_pts_per_week,
                        "allocation_pct": pm.allocation_pct
                    })

        if not user_dicts and not candidate_roster:
            active_users = db.query(User).filter(User.is_active == True).all()
            user_dicts = [
                {"id": u.id, "name": u.name, "role": u.role, "email": u.email}
                for u in active_users
            ]

        assigned_tasks = smart_assign_tasks_to_users(parsed_result["tasks"], user_dicts)

        return {
            "project_name": parsed_result["project_name"],
            "project_summary": parsed_result["project_summary"],
            "detected_modules": parsed_result["detected_modules"],
            "tasks": assigned_tasks
        }

    def commit_tasks(
        self,
        db: Session,
        repo_id: Optional[str],
        project_id: Optional[str],
        tasks: List[PRDTaskProposal]
    ) -> List[str]:
        """
        Commit approved PRD tasks into database and broadcast event notifications.
        """
        target_project_id = project_id
        if not target_project_id and repo_id:
            proj = db.query(Project).filter(Project.repo_id == repo_id).first()
            if proj:
                target_project_id = proj.id

        created_ids: List[str] = []

        for item in tasks:
            task_in = TaskCreate(
                project_id=item.project_id or target_project_id,
                repo_id=repo_id,
                title=item.title,
                description=item.description,
                acceptance_criteria=item.acceptance_criteria,
                status=normalize_status(item.status) or "TO_DO",
                assigned_to=item.assigned_to,
                priority=item.priority or "MEDIUM"
            )
            task = self.task_service.create_task(db, task_in)
            created_ids.append(task.id)

            from app.services.activity_service import activity_service
            activity_service.record(
                db=db,
                event_type="task_created",
                entity_type="TASK",
                entity_id=task.id,
                project_id=task.project_id,
                data={
                    "id": task.id,
                    "project_id": task.project_id,
                    "repo_id": task.repo_id,
                    "title": task.title,
                    "status": task.status,
                    "priority": task.priority,
                    "assigned_to": task.assigned_to
                }
            )

        if created_ids:
            try:
                from app.services.job_worker import job_worker
                job_worker.enqueue(
                    db=db,
                    job_type="EMBED_TASKS",
                    payload={"task_ids": created_ids},
                    project_id=target_project_id
                )
            except Exception as e:
                logger.warning(f"Could not enqueue EMBED_TASKS job: {e}")

        return created_ids


prd_service = PRDService()
