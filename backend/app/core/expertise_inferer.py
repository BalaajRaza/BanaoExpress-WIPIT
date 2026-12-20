import os
import re
import subprocess
import logging
from collections import defaultdict
from typing import Dict, List, Any, Optional, Tuple
from sqlalchemy.orm import Session

from app.models import (
    User, 
    Repository, 
    Project, 
    ProjectRepository, 
    ProjectMember, 
    Skill, 
    UserSkill, 
    MemberModuleOwnership
)
from app.services.identity_resolver import IdentityResolver

logger = logging.getLogger("wipit.core.expertise")

EXTENSION_SKILL_MAP = {
    ".py": ("Python", "LANGUAGE"),
    ".ts": ("TypeScript", "LANGUAGE"),
    ".tsx": ("React", "FRAMEWORK"),
    ".js": ("JavaScript", "LANGUAGE"),
    ".jsx": ("React", "FRAMEWORK"),
    ".go": ("Go", "LANGUAGE"),
    ".rs": ("Rust", "LANGUAGE"),
    ".java": ("Java", "LANGUAGE"),
    ".rb": ("Ruby", "LANGUAGE"),
    ".php": ("PHP", "LANGUAGE"),
    ".sql": ("SQL", "DATABASE"),
    ".tf": ("Terraform", "DEVOPS"),
    ".dockerfile": ("Docker", "DEVOPS"),
    "dockerfile": ("Docker", "DEVOPS"),
    ".html": ("HTML", "LANGUAGE"),
    ".css": ("CSS", "LANGUAGE"),
    ".scss": ("CSS", "LANGUAGE"),
    ".sh": ("Bash/Shell", "DEVOPS"),
    ".ps1": ("PowerShell", "DEVOPS"),
}


def run_git_numstat(repo_path: str, max_commits: int = 500) -> List[Dict[str, Any]]:
    """
    Execute git log --numstat to extract file churn per commit author.
    """
    if not os.path.exists(repo_path) or not os.path.exists(os.path.join(repo_path, ".git")):
        return []

    cmd = [
        "git", "-C", repo_path, "log", f"-n{max_commits}",
        "--pretty=format:COMMIT_METADATA|%ae|%an|%h",
        "--numstat"
    ]
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=30)
        if res.returncode != 0:
            return []
    except Exception as e:
        logger.warning(f"Failed to run git log --numstat: {e}")
        return []

    commits_data = []
    current_commit: Optional[Dict[str, Any]] = None

    for line in res.stdout.splitlines():
        line = line.strip()
        if not line:
            continue

        if line.startswith("COMMIT_METADATA|"):
            parts = line.split("|")
            author_email = parts[1].strip() if len(parts) > 1 else ""
            author_name = parts[2].strip() if len(parts) > 2 else ""
            sha = parts[3].strip() if len(parts) > 3 else ""

            current_commit = {
                "author_email": author_email,
                "author_name": author_name,
                "sha": sha,
                "files": []
            }
            commits_data.append(current_commit)
        elif current_commit is not None:
            # numstat line: added \t deleted \t filename
            parts = line.split("\t")
            if len(parts) >= 3:
                added = int(parts[0]) if parts[0].isdigit() else 0
                deleted = int(parts[1]) if parts[1].isdigit() else 0
                file_path = parts[2].strip()
                current_commit["files"].append({
                    "path": file_path,
                    "added": added,
                    "deleted": deleted,
                    "total": added + deleted
                })

    return commits_data


class ExpertiseInferer:
    def __init__(self, db: Session):
        self.db = db
        self.identity_resolver = IdentityResolver(db)

    def infer_and_persist(self, project_id: str) -> Dict[str, Any]:
        """
        Analyze git history of all repositories connected to the project,
        infer member skill proficiency, calculate module ownership, and persist.
        """
        # Find project repositories
        project_repos = (
            self.db.query(Repository)
            .join(ProjectRepository, Repository.id == ProjectRepository.repo_id)
            .filter(ProjectRepository.project_id == project_id)
            .all()
        )

        if not project_repos:
            # Check legacy repo_id
            proj = self.db.query(Project).filter(Project.id == project_id).first()
            if proj and proj.repo_id:
                repo = self.db.query(Repository).filter(Repository.id == proj.repo_id).first()
                if repo:
                    project_repos = [repo]

        if not project_repos:
            return {"status": "NO_REPOSITORIES", "skills_inferred": 0, "ownership_records": 0}

        # Data structures for aggregation:
        # user_id -> skill_name -> {category, lines_churn}
        user_skills_agg = defaultdict(lambda: defaultdict(lambda: {"category": "LANGUAGE", "lines": 0}))
        # path_prefix -> user_id -> {lines, commits}
        module_user_agg = defaultdict(lambda: defaultdict(lambda: {"lines": 0, "commits": set()}))
        # path_prefix -> total_lines
        module_total_lines = defaultdict(int)

        for repo in project_repos:
            if not repo.local_path or not os.path.exists(repo.local_path):
                continue

            commits = run_git_numstat(repo.local_path, max_commits=500)

            for c in commits:
                author_email = c["author_email"]
                author_name = c["author_name"]

                user = IdentityResolver.resolve_user(self.db, author_email=author_email, author_name=author_name, repo_id=repo.id)
                if not user:
                    continue

                user_id = user.id

                for f in c["files"]:
                    file_path = f["path"]
                    churn = f["total"]
                    if churn <= 0:
                        continue

                    # 1. Identify Skill from extension or filename
                    _, ext = os.path.splitext(file_path.lower())
                    basename = os.path.basename(file_path.lower())

                    skill_tuple = EXTENSION_SKILL_MAP.get(ext) or EXTENSION_SKILL_MAP.get(basename)
                    if skill_tuple:
                        skill_name, category = skill_tuple
                        user_skills_agg[user_id][skill_name]["category"] = category
                        user_skills_agg[user_id][skill_name]["lines"] += churn

                    # 2. Identify Module from top-level directory prefix
                    # e.g., "backend/app/api/endpoints.py" -> "backend/app" or "backend"
                    path_parts = file_path.replace("\\", "/").split("/")
                    if len(path_parts) > 1:
                        prefix = path_parts[0]
                        if len(path_parts) > 2:
                            prefix = f"{path_parts[0]}/{path_parts[1]}"
                    else:
                        prefix = "root"

                    module_user_agg[prefix][user_id]["lines"] += churn
                    module_user_agg[prefix][user_id]["commits"].add(c["sha"])
                    module_total_lines[prefix] += churn

        # Persist Skills
        skills_created_or_updated = 0
        for user_id, skills_dict in user_skills_agg.items():
            for skill_name, data in skills_dict.items():
                lines = data["lines"]
                # Determine proficiency based on churn
                if lines > 2000:
                    proficiency = 4  # Expert
                elif lines > 800:
                    proficiency = 3  # Proficient
                elif lines > 200:
                    proficiency = 2  # Competent
                else:
                    proficiency = 1  # Beginner

                # Ensure Skill row exists
                skill = self.db.query(Skill).filter(Skill.name == skill_name).first()
                if not skill:
                    skill = Skill(name=skill_name, category=data["category"])
                    self.db.add(skill)
                    self.db.flush()

                # Check existing UserSkill
                existing_user_skill = (
                    self.db.query(UserSkill)
                    .filter(UserSkill.user_id == user_id, UserSkill.skill_id == skill.id)
                    .first()
                )

                if existing_user_skill:
                    # Do NOT overwrite manual or already confirmed skills
                    if existing_user_skill.source == "INFERRED" and not existing_user_skill.confirmed:
                        existing_user_skill.proficiency = max(existing_user_skill.proficiency, proficiency)
                else:
                    new_user_skill = UserSkill(
                        user_id=user_id,
                        skill_id=skill.id,
                        proficiency=proficiency,
                        source="INFERRED",
                        confirmed=False
                    )
                    self.db.add(new_user_skill)
                    skills_created_or_updated += 1

        # Persist Module Ownership
        ownership_records = 0
        for prefix, users_map in module_user_agg.items():
            tot = module_total_lines[prefix]
            if tot <= 0:
                continue

            for user_id, stats in users_map.items():
                share = round(stats["lines"] / tot, 4)
                commits_count = len(stats["commits"])
                lines_changed = stats["lines"]

                existing_ownership = (
                    self.db.query(MemberModuleOwnership)
                    .filter(
                        MemberModuleOwnership.project_id == project_id,
                        MemberModuleOwnership.user_id == user_id,
                        MemberModuleOwnership.path_prefix == prefix
                    )
                    .first()
                )

                if existing_ownership:
                    existing_ownership.share = share
                    existing_ownership.commits_count = commits_count
                    existing_ownership.lines_changed = lines_changed
                else:
                    new_ownership = MemberModuleOwnership(
                        project_id=project_id,
                        user_id=user_id,
                        path_prefix=prefix,
                        share=share,
                        commits_count=commits_count,
                        lines_changed=lines_changed
                    )
                    self.db.add(new_ownership)
                    ownership_records += 1

        self.db.commit()

        return {
            "status": "SUCCESS",
            "project_id": project_id,
            "skills_inferred": skills_created_or_updated,
            "ownership_records": ownership_records
        }
