"""
Teams, invitations and notifications (see app/models/collab.py).

Rules:
- Only registered users (who have signed up) can be invited.
- Inviting never adds anyone: the invitee accepts or declines from their notifications. Declining can name a
  team they would rather join; the inviter is told either way.
- The project owner is always in the PM/PO team and nobody else can remove them.
- `project_members` mirrors team membership so assignment and the board keep working.
"""
import logging
import re
from datetime import date, datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.access import can_manage, project_access
from app.core.roles import normalize_role
from app.models import Invitation, Notification, Project, ProjectMember, Task, Team, TeamMember, User
from app.models.collab import DEFAULT_TEAM_NAMES, TEAM_ROLES

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

logger = logging.getLogger("wipit.collab")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def iso(dt: Optional[datetime]) -> Optional[str]:
    """UTC timestamp with an explicit zone (SQLite hands back naive datetimes; browsers would read them as local)."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.isoformat().replace("+00:00", "Z")


class CollabError(ValueError):
    """A rule was broken; the message is shown to the user as is."""


class CollabService:
    # ================================================================== notifications
    def notify(self, db: Session, user_id: Optional[str], kind: str, title: str, body: str = "",
               project_id: Optional[str] = None, data: Optional[Dict[str, Any]] = None,
               dedupe_key: Optional[str] = None) -> Optional[Notification]:
        """Add a notification (no commit). With a dedupe_key, the same notification is never added twice."""
        if not user_id:
            return None
        if dedupe_key and db.query(Notification).filter(Notification.user_id == user_id,
                                                        Notification.dedupe_key == dedupe_key).first():
            return None
        n = Notification(user_id=user_id, kind=kind, title=title[:300], body=body, project_id=project_id,
                         data=data or {}, dedupe_key=dedupe_key)
        try:
            with db.begin_nested():  # a duplicate (raced dedupe key) must not undo the caller's transaction
                db.add(n)
                db.flush()
        except IntegrityError:
            return None
        self._publish(n)
        return n

    @staticmethod
    def _publish(n: Notification) -> None:
        """Tell the user's open tabs (SSE) that something new arrived."""
        try:
            from app.services.event_bus import event_bus
            event_bus.publish("notification", {"event_type": "notification", "project_id": None,
                                               "user_id": n.user_id, "data": {"user_id": n.user_id, "kind": n.kind,
                                                                              "title": n.title}})
        except Exception as e:  # pragma: no cover - live updates are best-effort
            logger.debug("Could not publish notification: %s", e)

    def notify_many(self, db: Session, user_ids, *args, **kwargs) -> None:
        for uid in set(user_ids or []):
            self.notify(db, uid, *args, **kwargs)

    def list_notifications(self, db: Session, user_id: str, limit: int = 50) -> List[Notification]:
        self._due_today(db, user_id)
        return (db.query(Notification).filter(Notification.user_id == user_id)
                .order_by(Notification.created_at.desc()).limit(limit).all())

    def _due_today(self, db: Session, user_id: str) -> None:
        """Once a day, remind people of tasks planned to finish today or already late."""
        today = date.today()
        rows = (db.query(Task, Project.name).join(Project, Project.id == Task.project_id)
                .filter(Task.assigned_to == user_id, Task.status != "DONE", Task.planned_end.isnot(None),
                        Task.planned_end <= today).all())
        by_project: Dict[str, List[Task]] = {}
        names: Dict[str, str] = {}
        for task, pname in rows:
            by_project.setdefault(task.project_id, []).append(task)
            names[task.project_id] = pname
        for pid, tasks in by_project.items():
            late = [t for t in tasks if t.planned_end < today]
            due = [t for t in tasks if t.planned_end == today]
            parts = []
            if due:
                parts.append(f"{len(due)} due today")
            if late:
                parts.append(f"{len(late)} late")
            self.notify(db, user_id, "TASKS_DUE", f"{names[pid]}: {' and '.join(parts)}",
                        body=", ".join(t.title for t in (late + due)[:3]) + ("…" if len(tasks) > 3 else ""),
                        project_id=pid, data={"tab": "my-tasks"}, dedupe_key=f"due:{pid}:{today.isoformat()}")
        db.commit()

    def mark_read(self, db: Session, user_id: str, notification_id: Optional[str] = None) -> int:
        q = db.query(Notification).filter(Notification.user_id == user_id, Notification.read_at.is_(None))
        if notification_id:
            q = q.filter(Notification.id == notification_id)
        n = q.update({Notification.read_at: _now()}, synchronize_session=False)
        db.commit()
        return n

    # ================================================================== teams
    def ensure_default_teams(self, db: Session, project: Project, roles: List[str]) -> Dict[str, Team]:
        """The PM/PO team always exists; other teams are created for the roles asked for."""
        teams = {t.role: t for t in db.query(Team).filter(Team.project_id == project.id).all()}
        for role in ["PM"] + [r for r in roles if r != "PM"]:
            role = role if role in TEAM_ROLES else "FULLSTACK"
            if role not in teams:
                t = Team(project_id=project.id, name=DEFAULT_TEAM_NAMES[role], role=role)
                db.add(t)
                db.flush()
                teams[role] = t
        return teams

    def add_to_team(self, db: Session, team: Team, user_id: str, added_by: Optional[str] = None) -> None:
        if not db.get(TeamMember, (team.id, user_id)):
            db.add(TeamMember(team_id=team.id, user_id=user_id, added_by=added_by))
            db.flush()
        self._sync_member(db, team.project_id, user_id)

    def _sync_member(self, db: Session, project_id: str, user_id: str) -> None:
        """Keep project_members in step: present while the user is in any team, with their main role."""
        roles = [r for (r,) in db.query(Team.role).join(TeamMember, TeamMember.team_id == Team.id)
                 .filter(Team.project_id == project_id, TeamMember.user_id == user_id).all()]
        pm = db.query(ProjectMember).filter(ProjectMember.project_id == project_id,
                                            ProjectMember.user_id == user_id).first()
        if not roles:
            if pm:
                db.delete(pm)
                db.flush()
            return
        main = next((r for r in roles if r != "PM"), "PM")
        if pm:
            pm.project_role = main
        else:
            db.add(ProjectMember(project_id=project_id, user_id=user_id, project_role=main))
        db.flush()

    def teams_view(self, db: Session, project_id: str, viewer_id: Optional[str]) -> Dict[str, Any]:
        project = db.get(Project, project_id)
        access = project_access(db, viewer_id, project_id) if viewer_id else "OWNER"
        teams = db.query(Team).filter(Team.project_id == project_id).order_by(Team.created_at).all()
        users = {u.id: u for u in db.query(User).join(TeamMember, TeamMember.user_id == User.id)
                 .join(Team, Team.id == TeamMember.team_id).filter(Team.project_id == project_id).all()}
        out_teams = []
        for t in sorted(teams, key=lambda t: (t.role != "PM", t.created_at or _now())):
            members = db.query(TeamMember).filter(TeamMember.team_id == t.id).order_by(TeamMember.joined_at).all()
            out_teams.append({
                "id": t.id, "name": t.name, "role": t.role,
                "members": [{"user_id": m.user_id, "name": users[m.user_id].name if m.user_id in users else "",
                             "email": users[m.user_id].email if m.user_id in users else "",
                             "is_owner": project.owner_id == m.user_id, "joined_at": iso(m.joined_at)}
                            for m in members if m.user_id in users],
            })
        invites = []
        if can_manage(access):
            for inv in db.query(Invitation).filter(Invitation.project_id == project_id).order_by(
                    Invitation.created_at.desc()).limit(50).all():
                invitee = db.get(User, inv.invitee_id) if inv.invitee_id else None
                invites.append(self.invitation_dict(db, inv, invitee))
        return {"project_id": project_id, "owner_id": project.owner_id, "access": access,
                "teams": out_teams, "invitations": invites}

    def create_team(self, db: Session, project_id: str, name: str, role: str) -> Team:
        role = (role or "FULLSTACK").upper()
        if role not in TEAM_ROLES:
            raise CollabError("Pick a team type: " + ", ".join(TEAM_ROLES))
        if role == "PM" and db.query(Team).filter(Team.project_id == project_id, Team.role == "PM").first():
            raise CollabError("This project already has a PM/PO team.")
        team = Team(project_id=project_id, name=(name or DEFAULT_TEAM_NAMES[role]).strip()[:120], role=role)
        db.add(team)
        db.commit()
        return team

    def update_team(self, db: Session, team_id: str, name: Optional[str]) -> Team:
        team = db.get(Team, team_id)
        if not team:
            raise LookupError("Team not found")
        if name and name.strip():
            team.name = name.strip()[:120]
        db.commit()
        return team

    def delete_team(self, db: Session, team_id: str) -> None:
        team = db.get(Team, team_id)
        if not team:
            raise LookupError("Team not found")
        if team.role == "PM":
            raise CollabError("The PM/PO team can't be deleted.")
        members = [m.user_id for m in db.query(TeamMember).filter(TeamMember.team_id == team_id).all()]
        db.query(Invitation).filter(Invitation.team_id == team_id, Invitation.status == "PENDING").update(
            {Invitation.status: "CANCELLED"}, synchronize_session=False)
        db.query(TeamMember).filter(TeamMember.team_id == team_id).delete(synchronize_session=False)
        project_id = team.project_id
        db.delete(team)
        db.flush()
        for uid in members:
            self._sync_member(db, project_id, uid)
        db.commit()

    def remove_member(self, db: Session, team_id: str, user_id: str, actor_id: Optional[str]) -> None:
        team = db.get(Team, team_id)
        if not team:
            raise LookupError("Team not found")
        project = db.get(Project, team.project_id)
        if team.role == "PM" and project.owner_id == user_id:
            raise CollabError("The project creator can't be removed from the PM/PO team.")
        row = db.get(TeamMember, (team_id, user_id))
        if not row:
            raise LookupError("This person isn't in the team")
        db.delete(row)
        db.flush()
        self._sync_member(db, team.project_id, user_id)
        still_member = db.query(ProjectMember).filter(ProjectMember.project_id == team.project_id,
                                                      ProjectMember.user_id == user_id).first()
        if not still_member:  # left the project entirely: their open tasks need a new owner
            db.query(Task).filter(Task.project_id == team.project_id, Task.assigned_to == user_id,
                                  Task.status != "DONE").update({Task.assigned_to: None}, synchronize_session=False)
        if actor_id != user_id:
            self.notify(db, user_id, "REMOVED_FROM_TEAM", f"You were removed from {team.name} in {project.name}",
                        project_id=project.id)
        db.commit()

    # ================================================================== invitations
    @staticmethod
    def registered(user: Optional[User]) -> bool:
        """A person who signed up (password or GitHub) and confirmed their email, as opposed to a record made from
        commit history. GitHub-only accounts have no password and used to be impossible to find or invite."""
        if not (user and user.is_active) or user.email_verified is False:
            return False
        return bool(user.hashed_password or getattr(user, "github_account", None) or getattr(user, "google_sub", None))

    def known_people(self, db: Session, me: str) -> List[Dict[str, Any]]:
        """
        People the signed-in user already works with: everyone in a team of a project the user can open, with
        their role(s) in each of those projects. Only shared projects are listed (never someone's other projects),
        and only registered accounts. Most recently joined first.
        """
        from app.core.access import accessible_project_ids
        pids = list(accessible_project_ids(db, me))
        if not pids:
            return []
        projects = {p.id: p.name for p in db.query(Project).filter(Project.id.in_(pids)).all()}
        # (user, project) -> roles, with the latest join time to order people by.
        seen: Dict[str, Dict[str, Any]] = {}

        def note(user_id: str, project_id: str, role: str, joined) -> None:
            person = seen.setdefault(user_id, {"projects": {}, "last": None})
            roles = person["projects"].setdefault(project_id, [])
            if role and role not in roles:
                roles.append(role)
            if joined and (person["last"] is None or joined > person["last"]):
                person["last"] = joined

        rows = (db.query(TeamMember.user_id, Team.project_id, Team.role, TeamMember.joined_at)
                .join(Team, Team.id == TeamMember.team_id).filter(Team.project_id.in_(pids)).all())
        for uid, pid, role, joined in rows:
            note(uid, pid, role, joined)
        # Projects from before teams existed only have the flat member list.
        for m in db.query(ProjectMember).filter(ProjectMember.project_id.in_(pids)).all():
            if not seen.get(m.user_id, {}).get("projects", {}).get(m.project_id):
                note(m.user_id, m.project_id, normalize_role(m.project_role), m.joined_at)
        seen.pop(me, None)
        if not seen:
            return []
        users = {u.id: u for u in db.query(User).filter(User.id.in_(list(seen))).all()}
        out = []
        for uid, info in seen.items():
            user = users.get(uid)
            if not self.registered(user):
                continue
            shared = sorted(({"project_id": pid, "project_name": projects.get(pid, ""), "roles": roles}
                             for pid, roles in info["projects"].items()), key=lambda r: r["project_name"].lower())
            # The role they hold most often across shared projects suggests the team to put them in.
            counts: Dict[str, int] = {}
            for row in shared:
                for r in row["roles"]:
                    counts[r] = counts.get(r, 0) + 1
            engineering = {r: c for r, c in counts.items() if r != "PM"} or counts
            usual = max(engineering, key=lambda r: (engineering[r], r != "FULLSTACK")) if engineering else "FULLSTACK"
            out.append({"id": uid, "name": user.name, "email": user.email, "usual_role": usual,
                        "projects": shared, "_last": info["last"]})
        out.sort(key=lambda p: (p["_last"] is None, -(p["_last"].timestamp() if p["_last"] else 0), p["name"].lower()))
        for p in out:
            p.pop("_last")
        return out

    def search_users(self, db: Session, query: str, exclude: Optional[str] = None, limit: int = 8) -> List[User]:
        q = (query or "").strip().lower()
        if len(q) < 2:
            return []
        like = f"%{q}%"
        rows = (db.query(User).filter(User.is_active == True)  # noqa: E712
                .filter((User.email.ilike(like)) | (User.name.ilike(like))).limit(limit * 4).all())
        return [u for u in rows if u.id != exclude and self.registered(u)][:limit]

    def invite(self, db: Session, project_id: str, team_id: str, invitee_id: str, inviter_id: Optional[str],
               message: Optional[str] = None, commit: bool = True) -> Invitation:
        project = db.get(Project, project_id)
        team = db.get(Team, team_id)
        if not team or team.project_id != project_id:
            raise CollabError("That team isn't part of this project.")
        invitee = db.get(User, invitee_id)
        if not self.registered(invitee):
            raise CollabError("Only people who have a WIPit account can be invited. Ask them to sign up first.")
        if db.get(TeamMember, (team_id, invitee_id)):
            raise CollabError(f"{invitee.name} is already in {team.name}.")
        pending = db.query(Invitation).filter(Invitation.project_id == project_id, Invitation.team_id == team_id,
                                              Invitation.invitee_id == invitee_id,
                                              Invitation.status == "PENDING").first()
        if pending:
            return pending
        inv = Invitation(project_id=project_id, team_id=team_id, invitee_id=invitee_id, invited_by=inviter_id,
                         message=(message or "").strip()[:500] or None, status="PENDING")
        db.add(inv)
        db.flush()
        inviter = db.get(User, inviter_id) if inviter_id else None
        self.notify(db, invitee_id, "INVITE", f"{inviter.name if inviter else 'Someone'} invited you to {project.name}",
                    body=f"Join the {team.name} team." + (f" “{inv.message}”" if inv.message else ""),
                    project_id=project_id, data={"invitation_id": inv.id, "team_id": team_id,
                                                 "team_name": team.name, "project_name": project.name})
        if commit:
            db.commit()
        return inv

    def invite_email(self, db: Session, project_id: str, team_id: str, email: str, inviter_id: Optional[str],
                     message: Optional[str] = None, commit: bool = True, send: bool = True) -> Dict[str, Any]:
        """Invite by email address. Someone with a WIPit account gets the normal in-app invite; anyone else gets an
        email, and the invitation waits for them to sign up with that address (see claim_email_invitations).
        Returns {"invitation": Invitation, "emailed": bool, "email_error": Optional[str]}."""
        from app.core import mailer
        email = (email or "").strip().lower()
        if not EMAIL_RE.match(email):
            raise CollabError("Enter a valid email address.")
        user = db.query(User).filter(User.email == email).first()
        if self.registered(user):
            return {"invitation": self.invite(db, project_id, team_id, user.id, inviter_id, message, commit=commit),
                    "emailed": False, "email_error": None}
        project = db.get(Project, project_id)
        team = db.get(Team, team_id)
        if not team or team.project_id != project_id:
            raise CollabError("That team isn't part of this project.")
        inv = db.query(Invitation).filter(Invitation.project_id == project_id, Invitation.team_id == team_id,
                                          Invitation.invitee_email == email, Invitation.status == "PENDING").first()
        if inv is None:
            inv = Invitation(project_id=project_id, team_id=team_id, invitee_id=None, invitee_email=email,
                             invited_by=inviter_id, message=(message or "").strip()[:500] or None, status="PENDING")
            db.add(inv)
            db.flush()
        if commit:
            db.commit()
        emailed, error = self.send_invitation_email(db, inv) if send else (False, None)
        return {"invitation": inv, "emailed": emailed, "email_error": error}

    def send_invitation_email(self, db: Session, inv: Invitation):
        """Email an invitation to someone without an account. Returns (emailed, error message or None)."""
        from urllib.parse import quote
        from app.core import mailer
        if not mailer.is_configured():
            return False, "Email isn't set up on this server, so share the sign-up link with them yourself."
        project, team = db.get(Project, inv.project_id), db.get(Team, inv.team_id)
        inviter = db.get(User, inv.invited_by) if inv.invited_by else None
        try:
            mailer.send_invitation(inv.invitee_email, inviter.name if inviter else "A teammate", project.name,
                                   team.name, mailer.app_url(f"/#/signup?email={quote(inv.invitee_email)}"),
                                   inv.message)
            return True, None
        except mailer.EmailError as e:
            return False, str(e)

    def claim_email_invitations(self, db: Session, user: User, emails: Optional[List[str]] = None) -> int:
        """Attach invitations sent to an address before it had an account, and notify the user. Call this only
        with addresses the person has proven they own: `emails` (e.g. GitHub-verified ones), else the account's
        email, and that only once it is confirmed."""
        if emails is None:
            emails = [user.email] if user.email_verified else []
        emails = sorted({(e or "").strip().lower() for e in emails if e})
        if not emails:
            return 0
        rows = db.query(Invitation).filter(Invitation.invitee_id.is_(None), Invitation.invitee_email.in_(emails),
                                           Invitation.status == "PENDING").all()
        for inv in rows:
            if db.get(TeamMember, (inv.team_id, user.id)):
                inv.status = "CANCELLED"
                continue
            inv.invitee_id = user.id
            project, team = db.get(Project, inv.project_id), db.get(Team, inv.team_id)
            inviter = db.get(User, inv.invited_by) if inv.invited_by else None
            self.notify(db, user.id, "INVITE", f"{inviter.name if inviter else 'Someone'} invited you to {project.name}",
                        body=f"Join the {team.name} team." + (f" “{inv.message}”" if inv.message else ""),
                        project_id=project.id, data={"invitation_id": inv.id, "team_id": team.id,
                                                     "team_name": team.name, "project_name": project.name})
        if rows:
            db.commit()
        return len(rows)

    def respond(self, db: Session, invitation_id: str, user_id: str, accept: bool,
                preferred_team_id: Optional[str] = None, note: Optional[str] = None) -> Invitation:
        inv = db.get(Invitation, invitation_id)
        if not inv or inv.invitee_id != user_id:
            raise LookupError("Invitation not found")
        if inv.status != "PENDING":
            raise CollabError("This invitation was already answered or withdrawn.")
        project = db.get(Project, inv.project_id)
        team = db.get(Team, inv.team_id)
        invitee = db.get(User, user_id)
        inv.responded_at = _now()
        inv.response_note = (note or "").strip()[:500] or None
        if accept:
            inv.status = "ACCEPTED"
            self.add_to_team(db, team, user_id, added_by=inv.invited_by)
            # Now that they're on the project, earlier commits that match them can be credited.
            from app.services.contributors_service import reattribute_project
            reattribute_project(db, project.id)
            self.notify(db, inv.invited_by, "INVITE_ACCEPTED", f"{invitee.name} joined {team.name} in {project.name}",
                        body=inv.response_note or "", project_id=project.id,
                        data={"invitation_id": inv.id, "tab": "team"})
        else:
            inv.status = "REJECTED"
            preferred = db.get(Team, preferred_team_id) if preferred_team_id else None
            if preferred and preferred.project_id == project.id:
                inv.preferred_team_id = preferred.id
            body = (f"They'd rather join {preferred.name}." if inv.preferred_team_id else "") + \
                   (f" “{inv.response_note}”" if inv.response_note else "")
            self.notify(db, inv.invited_by, "INVITE_REJECTED",
                        f"{invitee.name} declined the invite to {team.name} in {project.name}",
                        body=body.strip(), project_id=project.id,
                        data={"invitation_id": inv.id, "preferred_team_id": inv.preferred_team_id,
                              "preferred_team_name": preferred.name if inv.preferred_team_id else None,
                              "invitee_id": user_id, "tab": "team"})
            # Tasks planned for them before they declined go back to the pool, unless they're in the project anyway.
            if not db.query(ProjectMember).filter(ProjectMember.project_id == project.id,
                                                  ProjectMember.user_id == user_id).first():
                db.query(Task).filter(Task.project_id == project.id, Task.assigned_to == user_id,
                                      Task.status != "DONE").update({Task.assigned_to: None},
                                                                    synchronize_session=False)
        db.query(Notification).filter(Notification.user_id == user_id, Notification.kind == "INVITE",
                                      Notification.data.like(f'%"{inv.id}"%')).update(
            {Notification.resolved: True, Notification.read_at: _now()}, synchronize_session=False)
        db.commit()
        return inv

    def cancel(self, db: Session, invitation_id: str) -> Invitation:
        inv = db.get(Invitation, invitation_id)
        if not inv:
            raise LookupError("Invitation not found")
        if inv.status == "PENDING":
            inv.status = "CANCELLED"
            db.query(Notification).filter(Notification.user_id == inv.invitee_id, Notification.kind == "INVITE",
                                          Notification.data.like(f'%"{inv.id}"%')).update(
                {Notification.resolved: True}, synchronize_session=False)
            db.commit()
        return inv

    def invitation_dict(self, db: Session, inv: Invitation, invitee: Optional[User] = None) -> Dict[str, Any]:
        team = db.get(Team, inv.team_id)
        preferred = db.get(Team, inv.preferred_team_id) if inv.preferred_team_id else None
        invitee = invitee or (db.get(User, inv.invitee_id) if inv.invitee_id else None)
        return {"id": inv.id, "project_id": inv.project_id, "team_id": inv.team_id, "team_name": team.name if team else "",
                "invitee_id": inv.invitee_id,
                "invitee_name": invitee.name if invitee else (inv.invitee_email or ""),
                "invitee_email": invitee.email if invitee else (inv.invitee_email or ""),
                "awaiting_signup": inv.invitee_id is None,
                "status": inv.status, "message": inv.message,
                "preferred_team_id": inv.preferred_team_id, "preferred_team_name": preferred.name if preferred else None,
                "response_note": inv.response_note, "created_at": iso(inv.created_at), "responded_at": iso(inv.responded_at)}

    # ================================================================== project hooks
    def setup_new_project(self, db: Session, project: Project, owner_id: str) -> Dict[str, Team]:
        """Called when a project is created: owner, PM/PO team with the owner in it."""
        project.owner_id = owner_id
        teams = self.ensure_default_teams(db, project, [])
        self.add_to_team(db, teams["PM"], owner_id, added_by=owner_id)
        return teams


collab_service = CollabService()
