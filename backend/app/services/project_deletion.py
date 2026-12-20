"""
Delete a project and everything scoped to it.

The schema declares ON DELETE CASCADE, but SQLite only honours it on connections with foreign_keys=ON, and
older databases may predate some constraints. Deleting children explicitly makes the result the same either
way: no orphaned documents, requirements, decisions or board rows. Repositories, commits and users are
shared across projects and are kept.
"""
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.models import (
    ActivityLog, AIDecision, Document, DocumentSection, Job, MemberModuleOwnership, OpenQuestion, Project,
    ProjectMember, ProjectRepository, Reconciliation, Requirement, RequirementTaskLink, Task, TaskCriteriaEvidence,
    TaskProposal, ProjectPlan, PlanPhase, Feature, Team, TeamMember, Invitation, Notification, IgnoredAuthor,
)


def delete_project(db: Session, project: Project) -> None:
    pid = project.id
    task_ids = db.query(Task.id).filter(Task.project_id == pid).subquery().select()
    req_ids = db.query(Requirement.id).filter(Requirement.project_id == pid).subquery().select()
    doc_ids = db.query(Document.id).filter(Document.project_id == pid).subquery().select()

    # Queued work would otherwise run against deleted data. A RUNNING job finishes or fails on its own.
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    db.query(Job).filter(Job.project_id == pid, Job.status == "QUEUED").update(
        {Job.status: "FAILED", Job.error: "Project was deleted", Job.finished_at: now}, synchronize_session=False)

    bulk = dict(synchronize_session=False)
    db.query(RequirementTaskLink).filter(
        RequirementTaskLink.task_id.in_(task_ids) | RequirementTaskLink.requirement_id.in_(req_ids)).delete(**bulk)
    db.query(TaskCriteriaEvidence).filter(TaskCriteriaEvidence.task_id.in_(task_ids)).delete(**bulk)
    db.query(Reconciliation).filter(Reconciliation.task_id.in_(task_ids)).delete(**bulk)
    db.query(Task).filter(Task.project_id == pid).delete(**bulk)
    db.query(TaskProposal).filter(TaskProposal.project_id == pid).delete(**bulk)
    plan_ids = db.query(ProjectPlan.id).filter(ProjectPlan.project_id == pid).subquery().select()
    db.query(Feature).filter(Feature.plan_id.in_(plan_ids)).delete(**bulk)
    db.query(PlanPhase).filter(PlanPhase.plan_id.in_(plan_ids)).delete(**bulk)
    db.query(ProjectPlan).filter(ProjectPlan.project_id == pid).delete(**bulk)
    db.query(OpenQuestion).filter(OpenQuestion.project_id == pid).delete(**bulk)
    db.query(Requirement).filter(Requirement.project_id == pid).delete(**bulk)
    db.query(DocumentSection).filter(DocumentSection.document_id.in_(doc_ids)).delete(**bulk)
    db.query(Document).filter(Document.project_id == pid).delete(**bulk)
    db.query(AIDecision).filter(AIDecision.project_id == pid).delete(**bulk)
    db.query(ActivityLog).filter(ActivityLog.project_id == pid).delete(**bulk)
    db.query(MemberModuleOwnership).filter(MemberModuleOwnership.project_id == pid).delete(**bulk)
    team_ids = db.query(Team.id).filter(Team.project_id == pid).subquery().select()
    db.query(Invitation).filter(Invitation.project_id == pid).delete(**bulk)
    db.query(TeamMember).filter(TeamMember.team_id.in_(team_ids)).delete(**bulk)
    db.query(Team).filter(Team.project_id == pid).delete(**bulk)
    db.query(Notification).filter(Notification.project_id == pid).delete(**bulk)
    db.query(IgnoredAuthor).filter(IgnoredAuthor.project_id == pid).delete(**bulk)
    db.query(ProjectMember).filter(ProjectMember.project_id == pid).delete(**bulk)
    db.query(ProjectRepository).filter(ProjectRepository.project_id == pid).delete(**bulk)
    db.expire(project)  # its task/member collections were just removed underneath it
    db.query(Project).filter(Project.id == pid).delete(**bulk)
    db.commit()
