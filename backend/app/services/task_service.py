import json
import logging
from typing import List, Optional
from fastapi import HTTPException, status
from sqlalchemy.orm import Session
from app.core.task_status import normalize as normalize_status
from app.models import Task, Repository, User, Project, ProjectMember
from app.schemas.task import TaskCreate, TaskUpdate
from app.core.embeddings import EmbeddingEngine

logger = logging.getLogger("wipit.task_service")


class TaskService:
    def __init__(self, embedding_engine: Optional[EmbeddingEngine] = None):
        self.embedding_engine = embedding_engine or EmbeddingEngine()

    def create_task(self, db: Session, task_in: TaskCreate) -> Task:
        """Create a new task and compute its semantic embedding vector."""
        # Validate repo exists if repo_id provided
        if task_in.repo_id:
            repo = db.query(Repository).filter(Repository.id == task_in.repo_id).first()
            if not repo:
                raise ValueError(f"Repository with id '{task_in.repo_id}' not found.")

        # If project_id provided, validate project exists
        project_id = task_in.project_id
        if project_id and isinstance(project_id, str):
            proj = db.query(Project).filter(Project.id == project_id).first()
            if not proj:
                logger.warning(f"Project with id '{project_id}' not found; task will be created with null project_id.")
                project_id = None
        else:
            # Associate with project linked to repository if available
            proj_with_repo = db.query(Project).filter(Project.repo_id == task_in.repo_id).first()
            if proj_with_repo:
                project_id = proj_with_repo.id

        # Validate assignee is allocated to this project if project has members (Phase 1)
        if task_in.assigned_to:
            user = db.query(User).filter(User.id == task_in.assigned_to).first()
            if not user:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"User with id '{task_in.assigned_to}' not found.")
            if project_id:
                has_members = db.query(ProjectMember).filter(ProjectMember.project_id == project_id).count() > 0
                if has_members:
                    is_member = db.query(ProjectMember).filter(
                        ProjectMember.project_id == project_id,
                        ProjectMember.user_id == task_in.assigned_to
                    ).first()
                    if not is_member:
                        raise HTTPException(
                            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                            detail=f"User '{task_in.assigned_to}' is not an allocated member of project '{project_id}'."
                        )

        # Compute vector embedding
        embedding_blob = None
        try:
            embedding_blob = self.embedding_engine.embed_task(
                title=task_in.title,
                description=task_in.description or "",
                criteria=task_in.acceptance_criteria
            )
        except Exception as e:
            logger.warning(f"Could not generate initial embedding for task '{task_in.title}': {e}")

        task = Task(
            project_id=project_id,
            repo_id=task_in.repo_id,
            title=task_in.title,
            description=task_in.description,
            acceptance_criteria=json.dumps(task_in.acceptance_criteria),
            status=normalize_status(task_in.status),
            assigned_to=task_in.assigned_to,
            priority=task_in.priority,
            sort_order=task_in.sort_order,
            blocked_by=json.dumps(task_in.blocked_by) if task_in.blocked_by else "[]",
            blocks=json.dumps(task_in.blocks) if task_in.blocks else "[]",
            embedding=embedding_blob
        )
        db.add(task)
        db.commit()
        db.refresh(task)
        return task

    def update_task(self, db: Session, task_id: str, task_in: TaskUpdate) -> Task:
        """Update task details and re-embed if text changed."""
        task = db.query(Task).filter(Task.id == task_id).first()
        if not task:
            raise ValueError(f"Task with id '{task_id}' not found.")

        text_changed = False
        update_data = task_in.model_dump(exclude_unset=True)

        if "title" in update_data and update_data["title"] != task.title:
            task.title = update_data["title"]
            text_changed = True

        if "description" in update_data and update_data["description"] != task.description:
            task.description = update_data["description"]
            text_changed = True

        if "acceptance_criteria" in update_data:
            new_crit_json = json.dumps(update_data["acceptance_criteria"])
            if new_crit_json != task.acceptance_criteria:
                task.acceptance_criteria = new_crit_json
                text_changed = True

        if "status" in update_data:
            task.status = update_data["status"]
        if "assigned_to" in update_data:
            new_assigned_to = update_data["assigned_to"]
            if new_assigned_to:
                user = db.query(User).filter(User.id == new_assigned_to).first()
                if not user:
                    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"User with id '{new_assigned_to}' not found.")
                target_project_id = update_data.get("project_id") or task.project_id
                if target_project_id:
                    has_members = db.query(ProjectMember).filter(ProjectMember.project_id == target_project_id).count() > 0
                    if has_members:
                        is_member = db.query(ProjectMember).filter(
                            ProjectMember.project_id == target_project_id,
                            ProjectMember.user_id == new_assigned_to
                        ).first()
                        if not is_member:
                            raise HTTPException(
                                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                                detail=f"User '{new_assigned_to}' is not an allocated member of project '{target_project_id}'."
                            )
            if new_assigned_to and new_assigned_to != task.assigned_to:
                from app.core.access import current_user_id
                from app.services.collab_service import collab_service
                if new_assigned_to != current_user_id():
                    project = db.query(Project).filter(Project.id == task.project_id).first() if task.project_id else None
                    collab_service.notify(db, new_assigned_to, "TASK_ASSIGNED", f"New task for you: {task.title}",
                                          body=f"In {project.name}." if project else "", project_id=task.project_id,
                                          data={"task_id": task.id, "tab": "my-tasks"})
            task.assigned_to = new_assigned_to
        if "priority" in update_data:
            task.priority = update_data["priority"]
        for field in ("phase_id", "estimate_days", "planned_start", "planned_end"):
            if field in update_data:
                setattr(task, field, update_data[field])
        if "sort_order" in update_data:
            task.sort_order = update_data["sort_order"]
        if "project_id" in update_data:
            task.project_id = update_data["project_id"]
        if "blocked_by" in update_data and update_data["blocked_by"] is not None:
            task.blocked_by = json.dumps(update_data["blocked_by"])
        if "blocks" in update_data and update_data["blocks"] is not None:
            task.blocks = json.dumps(update_data["blocks"])

        # Recompute embedding if title/description/criteria changed
        if text_changed:
            try:
                criteria_list = json.loads(task.acceptance_criteria) if task.acceptance_criteria else []
                task.embedding = self.embedding_engine.embed_task(
                    title=task.title,
                    description=task.description or "",
                    criteria=criteria_list
                )
            except Exception as e:
                logger.warning(f"Failed to recompute embedding for task {task.id}: {e}")

        db.commit()
        db.refresh(task)
        return task

    def update_status(self, db: Session, task_id: str, new_status: str) -> Task:
        """Update only the task status (e.g. manual drag-and-drop or PM override)."""
        task = db.query(Task).filter(Task.id == task_id).first()
        if not task:
            raise ValueError(f"Task with id '{task_id}' not found.")
        task.status = normalize_status(new_status)
        db.commit()
        db.refresh(task)
        return task

    def list_tasks(
        self,
        db: Session,
        repo_id: Optional[str] = None,
        project_id: Optional[str] = None,
        status: Optional[str] = None,
        assigned_to: Optional[str] = None
    ) -> List[Task]:
        """Query tasks with optional filters."""
        query = db.query(Task)
        if project_id and isinstance(project_id, str):
            query = query.filter(Task.project_id == project_id)
        if repo_id and isinstance(repo_id, str):
            query = query.filter(Task.repo_id == repo_id)
        if status and isinstance(status, str):
            query = query.filter(Task.status == status)
        if assigned_to and isinstance(assigned_to, str):
            query = query.filter(Task.assigned_to == assigned_to)
        # Signed in: tasks of projects you manage, plus your own tasks in projects where you're a member.
        from app.core.access import accessible_project_ids, current_user_id
        me = current_user_id()
        if me:
            managed = list(accessible_project_ids(db, me, manage_only=True)) or ["__none__"]
            member = list(accessible_project_ids(db, me, manage_only=False)) or ["__none__"]
            query = query.filter(Task.project_id.in_(managed) |
                                 (Task.project_id.in_(member) & (Task.assigned_to == me)))
        return query.order_by(Task.sort_order.asc(), Task.created_at.desc()).all()

    def get_task(self, db: Session, task_id: str) -> Optional[Task]:
        """Get single task by ID."""
        return db.query(Task).filter(Task.id == task_id).first()

    def delete_task(self, db: Session, task_id: str) -> bool:
        """Delete task by ID."""
        task = db.query(Task).filter(Task.id == task_id).first()
        if not task:
            return False
        db.delete(task)
        db.commit()
        return True
