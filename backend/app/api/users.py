import json
from typing import List
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.models import User, Task, Reconciliation
from app.schemas.user import UserCreate, UserResponse, UserUpdate

router = APIRouter(prefix="/users", tags=["Users"])


import json
from typing import List
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.models import (
    User,
    Project,
    Task, 
    Reconciliation, 
    GitIdentity, 
    ProjectMember, 
    Commit,
    Skill,
    UserSkill,
    UserDomain
)
from app.core.roles import normalize_role
from app.schemas.user import (
    UserCreate,
    UserResponse,
    UserUpdate,
    GitIdentityCreate,
    GitIdentityResponse,
    UserMergeRequest
)
from app.schemas.team import (
    UserProfileUpdate,
    UserProfileResponse,
    SkillItem,
    SkillCreate
)

router = APIRouter(prefix="/users", tags=["Users"])


def to_user_response(u: User) -> UserResponse:
    parsed_git = json.loads(u.git_usernames) if u.git_usernames else []
    idents = [GitIdentityResponse.model_validate(i) for i in u.identities] if u.identities else []
    return UserResponse(
        id=u.id,
        name=u.name,
        email=u.email,
        role=normalize_role(u.role),   # older rows may hold free-text roles; never fail the whole listing
        git_usernames=parsed_git,
        is_active=u.is_active,
        created_at=u.created_at,
        company_name=getattr(u, "company_name", None),
        onboarding_completed=bool(getattr(u, "onboarding_completed", False)),
        github_login=getattr(getattr(u, "github_account", None), "login", None),
        github_avatar=getattr(getattr(u, "github_account", None), "avatar_url", None),
        identities=idents
    )


def _sync_git_identities(user: User, db: Session, extra_usernames: List[str] = None):
    """Ensure email and git usernames are mapped to git_identities."""
    clean_email = user.email.strip().lower()
    existing_email_ident = db.query(GitIdentity).filter(
        GitIdentity.identity_type == "EMAIL",
        GitIdentity.identity_value == clean_email
    ).first()
    if not existing_email_ident:
        db.add(GitIdentity(
            user_id=user.id,
            identity_type="EMAIL",
            identity_value=clean_email,
            is_primary=True
        ))

    clean_name = user.name.strip().lower()
    existing_name_ident = db.query(GitIdentity).filter(
        GitIdentity.identity_type == "NAME",
        GitIdentity.identity_value == clean_name
    ).first()
    if not existing_name_ident:
        db.add(GitIdentity(
            user_id=user.id,
            identity_type="NAME",
            identity_value=clean_name,
            is_primary=False
        ))

    usernames = extra_usernames or []
    if user.git_usernames:
        try:
            parsed = json.loads(user.git_usernames)
            if isinstance(parsed, list):
                usernames.extend(parsed)
        except Exception:
            pass

    for uname in usernames:
        clean_uname = uname.strip().lower()
        if not clean_uname:
            continue
        exists = db.query(GitIdentity).filter(
            GitIdentity.identity_type == "USERNAME",
            GitIdentity.identity_value == clean_uname
        ).first()
        if not exists:
            db.add(GitIdentity(
                user_id=user.id,
                identity_type="USERNAME",
                identity_value=clean_uname,
                is_primary=False
            ))
    db.commit()


@router.post("", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def create_user(user_in: UserCreate, db: Session = Depends(get_db)):
    """Create a new team member."""
    existing = db.query(User).filter(User.email == user_in.email).first()
    if existing:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"User with email '{user_in.email}' already exists."
        )

    user = User(
        name=user_in.name,
        email=user_in.email,
        role=user_in.role,
        git_usernames=json.dumps(user_in.git_usernames)
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    _sync_git_identities(user, db, extra_usernames=user_in.git_usernames)
    db.refresh(user)
    return to_user_response(user)


@router.post("/batch", response_model=List[UserResponse], status_code=status.HTTP_201_CREATED)
def create_users_batch(users_in: List[UserCreate], db: Session = Depends(get_db)):
    """Create multiple team members at once."""
    results: List[UserResponse] = []
    for user_in in users_in:
        existing = db.query(User).filter(User.email == user_in.email).first()
        if existing:
            existing.name = user_in.name
            existing.role = user_in.role
            if user_in.git_usernames:
                existing.git_usernames = json.dumps(user_in.git_usernames)
            db.commit()
            _sync_git_identities(existing, db, extra_usernames=user_in.git_usernames)
            db.refresh(existing)
            results.append(to_user_response(existing))
        else:
            user = User(
                name=user_in.name,
                email=user_in.email,
                role=user_in.role,
                git_usernames=json.dumps(user_in.git_usernames)
            )
            db.add(user)
            db.commit()
            db.refresh(user)
            _sync_git_identities(user, db, extra_usernames=user_in.git_usernames)
            db.refresh(user)
            results.append(to_user_response(user))
    return results


def _colleagues(db: Session, user_id: str):
    """You plus everyone who shares a project with you."""
    from app.core.access import accessible_project_ids
    from app.models import ProjectMember
    projects = list(accessible_project_ids(db, user_id)) or ["__none__"]
    ids = {uid for (uid,) in db.query(ProjectMember.user_id).filter(ProjectMember.project_id.in_(projects)).all()}
    ids |= {uid for (uid,) in db.query(Project.owner_id).filter(Project.id.in_(projects)).all() if uid}
    return list(ids | {user_id})


@router.get("", response_model=List[UserResponse])
def list_users(db: Session = Depends(get_db)):
    """People in your projects (including you)."""
    from app.core.access import current_user_id
    users = db.query(User).filter(User.id.in_(_colleagues(db, current_user_id()))).order_by(User.name.asc()).all()         if current_user_id() else db.query(User).order_by(User.name.asc()).all()
    return [to_user_response(u) for u in users]


@router.get("/{user_id}", response_model=UserResponse)
def get_user(user_id: str, db: Session = Depends(get_db)):
    """Get team member details by ID."""
    u = db.query(User).filter(User.id == user_id).first()
    if not u:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    return to_user_response(u)


@router.put("/{user_id}", response_model=UserResponse)
def update_user(user_id: str, user_in: UserUpdate, db: Session = Depends(get_db)):
    """Update team member details."""
    u = db.query(User).filter(User.id == user_id).first()
    if not u:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

    if user_in.name is not None:
        u.name = user_in.name
    if user_in.role is not None:
        u.role = user_in.role
    if user_in.git_usernames is not None:
        u.git_usernames = json.dumps(user_in.git_usernames)
    if user_in.is_active is not None:
        u.is_active = user_in.is_active

    db.commit()
    db.refresh(u)
    if user_in.git_usernames:
        _sync_git_identities(u, db, extra_usernames=user_in.git_usernames)
        db.refresh(u)
    return to_user_response(u)


@router.delete("/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_user(user_id: str, db: Session = Depends(get_db)):
    """Remove a team member."""
    u = db.query(User).filter(User.id == user_id).first()
    if not u:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    
    # Nullify any task assignments and review references
    db.query(Task).filter(Task.assigned_to == user_id).update({Task.assigned_to: None})
    db.query(Reconciliation).filter(Reconciliation.reviewed_by == user_id).update({Reconciliation.reviewed_by: None})
    
    db.delete(u)
    db.commit()
    return None


# ==============================================================================
# Git Identities Endpoints (Multi-Alias Matching)
# ==============================================================================

@router.get("/{user_id}/identities", response_model=List[GitIdentityResponse])
def list_user_identities(user_id: str, db: Session = Depends(get_db)):
    """List all Git aliases mapped to this team member."""
    u = db.query(User).filter(User.id == user_id).first()
    if not u:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    return [GitIdentityResponse.model_validate(i) for i in u.identities]


@router.post("/{user_id}/identities", response_model=GitIdentityResponse, status_code=status.HTTP_201_CREATED)
def add_user_identity(user_id: str, ident_in: GitIdentityCreate, db: Session = Depends(get_db)):
    """Add a verified Git identity (email, username, or name) for a team member."""
    u = db.query(User).filter(User.id == user_id).first()
    if not u:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

    clean_val = ident_in.identity_value.strip().lower()
    clean_type = ident_in.identity_type.upper()

    from app.core.access import current_user_id
    from app.services.identity_resolver import IdentityResolver, noreply_login
    me = current_user_id()
    source = "USER_CLAIMED" if (not me or me == user_id) else "PM_MAPPED"
    if source == "PM_MAPPED" and clean_type == "EMAIL":
        # Emails are matched to people from the Reviews page, which only offers addresses that really committed
        # to the project. Allowing any address here would let a PM claim anyone's email.
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN,
                            detail="Match commit emails to teammates from the Reviews page.")
    if source == "USER_CLAIMED" and noreply_login(clean_val):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                            detail="GitHub's private addresses can only be added by connecting your GitHub account.")

    existing = db.query(GitIdentity).filter(
        GitIdentity.identity_type == clean_type,
        GitIdentity.identity_value == clean_val
    ).first()

    if existing:
        if existing.user_id == user_id:
            if source == "USER_CLAIMED" and (existing.source or "AUTO") == "AUTO":
                existing.source = "USER_CLAIMED"   # the person has now confirmed they commit with it
                db.commit()
            return GitIdentityResponse.model_validate(existing)
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"'{clean_val}' already belongs to {existing.user.name}."
        )

    if ident_in.is_primary:
        # Demote existing primary of same type
        db.query(GitIdentity).filter(
            GitIdentity.user_id == user_id,
            GitIdentity.identity_type == clean_type
        ).update({"is_primary": False})

    IdentityResolver.add_identity(db, user_id, clean_type, clean_val, source, primary=ident_in.is_primary)
    IdentityResolver.backfill(db, user_id)   # earlier commits by this address now count for this person
    db.commit()
    ident = db.query(GitIdentity).filter(GitIdentity.identity_type == clean_type,
                                         GitIdentity.identity_value == clean_val).first()
    return GitIdentityResponse.model_validate(ident)


@router.delete("/{user_id}/identities/{identity_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_user_identity(user_id: str, identity_id: str, db: Session = Depends(get_db)):
    """Remove a Git identity from a team member."""
    ident = db.query(GitIdentity).filter(
        GitIdentity.id == identity_id,
        GitIdentity.user_id == user_id
    ).first()
    if not ident:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Identity not found")

    db.delete(ident)
    db.commit()
    return None


@router.post("/merge", response_model=UserResponse)
def merge_users(merge_in: UserMergeRequest, db: Session = Depends(get_db)):
    """Merge source_user into target_user, consolidating tasks, commits, identities and memberships."""
    if merge_in.source_user_id == merge_in.target_user_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cannot merge a user into themselves.")

    source = db.query(User).filter(User.id == merge_in.source_user_id).first()
    target = db.query(User).filter(User.id == merge_in.target_user_id).first()
    if not source or not target:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Source or target user not found.")

    # 1. Reassign tasks
    db.query(Task).filter(Task.assigned_to == source.id).update({Task.assigned_to: target.id})

    # 2. Reassign commits
    db.query(Commit).filter(Commit.author_user_id == source.id).update({Commit.author_user_id: target.id})

    # 3. Reassign reconciliations
    db.query(Reconciliation).filter(Reconciliation.reviewed_by == source.id).update({Reconciliation.reviewed_by: target.id})

    # 4. Consolidate project memberships
    source_memberships = db.query(ProjectMember).filter(ProjectMember.user_id == source.id).all()
    for sm in source_memberships:
        target_membership = db.query(ProjectMember).filter(
            ProjectMember.project_id == sm.project_id,
            ProjectMember.user_id == target.id
        ).first()
        if not target_membership:
            sm.user_id = target.id
        else:
            db.delete(sm)

    # 5. Consolidate GitIdentities
    source_idents = db.query(GitIdentity).filter(GitIdentity.user_id == source.id).all()
    for si in source_idents:
        existing = db.query(GitIdentity).filter(
            GitIdentity.user_id == target.id,
            GitIdentity.identity_type == si.identity_type,
            GitIdentity.identity_value == si.identity_value
        ).first()
        if not existing:
            si.user_id = target.id
            si.is_primary = False
        else:
            db.delete(si)

    # Transfer source email as an alias identity on target if not already present
    if source.email:
        clean_source_email = source.email.strip().lower()
        existing_email_ident = db.query(GitIdentity).filter(
            GitIdentity.identity_type == "EMAIL",
            GitIdentity.identity_value == clean_source_email
        ).first()
        if not existing_email_ident:
            db.add(GitIdentity(
                user_id=target.id,
                identity_type="EMAIL",
                identity_value=clean_source_email,
                is_primary=False
            ))
        elif existing_email_ident.user_id == source.id:
            existing_email_ident.user_id = target.id
            existing_email_ident.is_primary = False

    db.commit()
    db.delete(source)
    db.commit()
    db.refresh(target)
    return to_user_response(target)


# ==============================================================================
# Profile Enrichment & Skills Endpoints (Phase 4)
# ==============================================================================

def to_user_profile_response(u: User, db: Session) -> UserProfileResponse:
    identities_list = [i.identity_value for i in u.identities] if u.identities else []

    # Query skills with their Skill entity
    user_skills_rows = (
        db.query(Skill, UserSkill)
        .join(UserSkill, Skill.id == UserSkill.skill_id)
        .filter(UserSkill.user_id == u.id)
        .all()
    )
    skill_items = [
        SkillItem(
            id=s.id,
            name=s.name,
            category=s.category,
            proficiency=us.proficiency,
            source=us.source,
            confirmed=us.confirmed
        )
        for s, us in user_skills_rows
    ]

    domains_list = [d.domain for d in u.domains] if u.domains else []

    return UserProfileResponse(
        id=u.id,
        name=u.name,
        email=u.email,
        role=u.role,
        title=u.title,
        seniority=u.seniority,
        years_experience=u.years_experience,
        timezone=u.timezone,
        notes=u.notes,
        is_active=u.is_active,
        identities=identities_list,
        skills=skill_items,
        domains=domains_list,
        created_at=u.created_at
    )


@router.get("/{user_id}/profile", response_model=UserProfileResponse)
def get_user_profile(user_id: str, db: Session = Depends(get_db)):
    """Fetch enriched team member profile with skills, domains, and Git identities."""
    u = db.query(User).filter(User.id == user_id).first()
    if not u:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    return to_user_profile_response(u, db)


@router.put("/{user_id}/profile", response_model=UserProfileResponse)
def update_user_profile(user_id: str, profile_in: UserProfileUpdate, db: Session = Depends(get_db)):
    """Update profile attributes (seniority, title, timezone, notes, role)."""
    u = db.query(User).filter(User.id == user_id).first()
    if not u:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

    if profile_in.name is not None:
        u.name = profile_in.name
    if profile_in.role is not None:
        u.role = profile_in.role
    if profile_in.title is not None:
        u.title = profile_in.title
    if profile_in.seniority is not None:
        u.seniority = profile_in.seniority.upper()
    if profile_in.years_experience is not None:
        u.years_experience = profile_in.years_experience
    if profile_in.timezone is not None:
        u.timezone = profile_in.timezone
    if profile_in.notes is not None:
        u.notes = profile_in.notes

    db.commit()
    db.refresh(u)
    return to_user_profile_response(u, db)


@router.post("/{user_id}/skills", response_model=SkillItem, status_code=status.HTTP_201_CREATED)
def add_user_skill(user_id: str, skill_in: SkillCreate, db: Session = Depends(get_db)):
    """Add or update a skill on a member's profile."""
    u = db.query(User).filter(User.id == user_id).first()
    if not u:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

    clean_name = skill_in.name.strip()
    skill = db.query(Skill).filter(Skill.name.ilike(clean_name)).first()
    if not skill:
        skill = Skill(name=clean_name, category=skill_in.category.upper())
        db.add(skill)
        db.flush()

    user_skill = db.query(UserSkill).filter(
        UserSkill.user_id == user_id,
        UserSkill.skill_id == skill.id
    ).first()

    if user_skill:
        user_skill.proficiency = skill_in.proficiency
        user_skill.source = skill_in.source
        user_skill.confirmed = skill_in.confirmed
    else:
        user_skill = UserSkill(
            user_id=user_id,
            skill_id=skill.id,
            proficiency=skill_in.proficiency,
            source=skill_in.source,
            confirmed=skill_in.confirmed
        )
        db.add(user_skill)

    db.commit()
    return SkillItem(
        id=skill.id,
        name=skill.name,
        category=skill.category,
        proficiency=user_skill.proficiency,
        source=user_skill.source,
        confirmed=user_skill.confirmed
    )


@router.delete("/{user_id}/skills/{skill_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_user_skill(user_id: str, skill_id: str, db: Session = Depends(get_db)):
    """Remove a skill from a member's profile."""
    user_skill = db.query(UserSkill).filter(
        UserSkill.user_id == user_id,
        UserSkill.skill_id == skill_id
    ).first()
    if not user_skill:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Skill not found on profile")

    db.delete(user_skill)
    db.commit()
    return None


@router.post("/{user_id}/skills/{skill_id}/confirm", response_model=SkillItem)
def confirm_user_skill(user_id: str, skill_id: str, db: Session = Depends(get_db)):
    """Confirm a Git-inferred skill proposal."""
    user_skill = db.query(UserSkill).filter(
        UserSkill.user_id == user_id,
        UserSkill.skill_id == skill_id
    ).first()
    if not user_skill:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Skill not found on profile")

    user_skill.confirmed = True
    db.commit()

    skill = db.query(Skill).filter(Skill.id == skill_id).first()
    return SkillItem(
        id=skill.id,
        name=skill.name,
        category=skill.category,
        proficiency=user_skill.proficiency,
        source=user_skill.source,
        confirmed=user_skill.confirmed
    )


@router.post("/{user_id}/domains", status_code=status.HTTP_201_CREATED)
def add_user_domain(user_id: str, domain_payload: dict, db: Session = Depends(get_db)):
    """Add a past domain experience tag (e.g. Fintech, Auth, Mobile)."""
    domain = domain_payload.get("domain", "").strip()
    if not domain:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="domain is required")

    u = db.query(User).filter(User.id == user_id).first()
    if not u:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

    existing = db.query(UserDomain).filter(
        UserDomain.user_id == user_id,
        UserDomain.domain == domain
    ).first()

    if not existing:
        db.add(UserDomain(user_id=user_id, domain=domain))
        db.commit()

    return {"status": "SUCCESS", "domain": domain}


@router.delete("/{user_id}/domains/{domain}", status_code=status.HTTP_204_NO_CONTENT)
def delete_user_domain(user_id: str, domain: str, db: Session = Depends(get_db)):
    """Remove a past domain tag."""
    ud = db.query(UserDomain).filter(
        UserDomain.user_id == user_id,
        UserDomain.domain == domain
    ).first()
    if not ud:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Domain not found on profile")

    db.delete(ud)
    db.commit()
    return None

