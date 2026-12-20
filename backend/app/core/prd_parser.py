import io
import json
import logging
import re
import uuid
from typing import Dict, Any, List, Optional
from app.core.llm_client import OllamaClient, OllamaClientError
from app.core.archetypes import ARCHETYPE_SYSTEM_PROMPTS, ARCHETYPE_DOMAIN_KEYWORDS

logger = logging.getLogger("wipit.prd_parser")


def extract_text_from_file_bytes(file_bytes: bytes, filename: str) -> str:
    """Extract text from uploaded file bytes (PDF, Markdown, or Plaintext)."""
    lower_name = filename.lower()

    if lower_name.endswith(".pdf"):
        try:
            import pypdf
            reader = pypdf.PdfReader(io.BytesIO(file_bytes))
            pages_text = []
            for i, page in enumerate(reader.pages):
                text = page.extract_text()
                if text:
                    pages_text.append(text)
            return "\n\n".join(pages_text)
        except Exception as e:
            logger.error(f"Failed to parse PDF {filename}: {e}")
            raise ValueError(f"Could not read PDF file: {e}")

    # Plain text / Markdown / UTF-8
    try:
        return file_bytes.decode("utf-8")
    except UnicodeDecodeError:
        return file_bytes.decode("latin-1", errors="replace")


def sanitize_prd_text(text: str, max_chars: int = 14000) -> str:
    """Clean and clamp PRD text to avoid overloading 8GB laptop RAM/context."""
    cleaned = re.sub(r"\r\n", "\n", text)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    cleaned = cleaned.strip()

    if len(cleaned) <= max_chars:
        return cleaned

    # Prioritize sections containing core requirements if text is large
    keywords = ["requirement", "feature", "scope", "architecture", "api", "user story", "deliverable"]
    lines = cleaned.split("\n")
    prioritized_lines = []
    current_char_count = 0

    for line in lines:
        if current_char_count + len(line) + 1 > max_chars:
            break
        prioritized_lines.append(line)
        current_char_count += len(line) + 1

    return "\n".join(prioritized_lines)


PRD_EXTRACTION_PROMPT = """You are a Principal Software Architect.
Analyze the following Product Requirements Document (PRD) or project specification.
Deconstruct it into clear, action-oriented engineering tasks for a software team.

Output ONLY a JSON object matching this schema:
{
  "project_name": "Project title",
  "project_summary": "1-2 sentence overview of what is being built",
  "detected_modules": ["Module A", "Module B"],
  "tasks": [
    {
      "title": "Action-oriented task title (e.g. Implement JWT Token Authentication Endpoint)",
      "description": "Specific context, requirements, and technical expectations from the PRD",
      "priority": "HIGH",
      "target_role": "BACKEND",
      "acceptance_criteria": [
        "First verifiable criterion",
        "Second verifiable criterion",
        "Third verifiable criterion"
      ]
    }
  ]
}

Strict Rules:
1. "priority" must be one of: "LOW", "MEDIUM", "HIGH", "CRITICAL".
2. "target_role" must be one of: "FRONTEND", "BACKEND", "FULLSTACK", "DEVOPS", "PM".
3. Each task MUST have between 2 and 5 clear, testable acceptance criteria.
4. Tasks should be atomic and suitable for a Kanban board (not monolithic epics).
5. Output valid JSON only, without markdown fences or conversational prelude.

Document to analyze:
---
{document_text}
---
"""


class PRDParser:
    def __init__(self, llm_client: Optional[OllamaClient] = None):
        self.llm_client = llm_client or OllamaClient()

    def parse_prd(
        self,
        text: str,
        fallback_title: str = "Software Project",
        archetype: Optional[str] = None,
        intent: Optional[str] = None
    ) -> Dict[str, Any]:
        """Parse PRD text using local LLM into structured tasks with archetype context and fallback."""
        sanitized = sanitize_prd_text(text)
        if not sanitized and not intent:
            return {
                "project_name": fallback_title,
                "project_summary": "No readable requirements text found in document.",
                "detected_modules": [],
                "tasks": []
            }

        arch = (archetype or "CUSTOM").upper()
        system_context = ARCHETYPE_SYSTEM_PROMPTS.get(arch, ARCHETYPE_SYSTEM_PROMPTS["CUSTOM"])

        analysis_body = sanitized
        if intent:
            analysis_body = f"High-Level Project Goal & Intent:\n{intent.strip()}\n\nDetailed Specification Document:\n{sanitized}"

        prompt = f"{system_context}\n\n{PRD_EXTRACTION_PROMPT.replace('{document_text}', analysis_body)}"

        try:
            raw_response = self.llm_client.generate(
                prompt=prompt,
                system=system_context,
                format_json=True,
                temperature=0.1
            )
            parsed = self._extract_json(raw_response)
            if parsed and isinstance(parsed.get("tasks"), list) and len(parsed["tasks"]) > 0:
                return self._normalize_parsed_data(parsed, fallback_title)
        except Exception as e:
            logger.warning(f"Local LLM extraction failed or timed out: {e}. Falling back to heuristic parser.")

        # Heuristic fallback if LLM offline or invalid output
        return self._heuristic_parse(sanitized, fallback_title)

    def _extract_json(self, text: str) -> Optional[Dict[str, Any]]:
        """Extract and parse JSON object from text."""
        cleaned = text.strip()
        cleaned = re.sub(r"^```json\s*", "", cleaned)
        cleaned = re.sub(r"^```\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)

        try:
            return json.loads(cleaned)
        except json.JSONDecodeError:
            pass

        match = re.search(r"\{[\s\S]*\}", cleaned)
        if match:
            try:
                return json.loads(match.group(0))
            except json.JSONDecodeError:
                pass

        return None

    def _normalize_parsed_data(self, data: Dict[str, Any], fallback_title: str) -> Dict[str, Any]:
        """Ensure all fields conform to WIPIT types."""
        project_name = data.get("project_name") or fallback_title
        project_summary = data.get("project_summary") or f"Autonomous work breakdown for {project_name}"
        detected_modules = data.get("detected_modules") or []

        tasks = []
        for i, item in enumerate(data.get("tasks", [])):
            if not isinstance(item, dict) or not item.get("title"):
                continue

            priority = item.get("priority", "MEDIUM").upper()
            if priority not in ("LOW", "MEDIUM", "HIGH", "CRITICAL"):
                priority = "MEDIUM"

            role = item.get("target_role", "FULLSTACK").upper()
            if role not in ("PM", "FRONTEND", "BACKEND", "FULLSTACK", "DEVOPS"):
                role = "FULLSTACK"

            criteria = item.get("acceptance_criteria") or []
            if not isinstance(criteria, list):
                criteria = [str(criteria)]
            criteria = [str(c).strip() for c in criteria if str(c).strip()]
            if not criteria:
                criteria = [f"Complete implementation for {item.get('title')}"]

            tasks.append({
                "temp_id": str(uuid.uuid4())[:8],
                "title": str(item.get("title")).strip(),
                "description": item.get("description") or "",
                "priority": priority,
                "target_role": role,
                "acceptance_criteria": criteria,
                "is_selected": True,
                "module": item.get("module") or "General"
            })

        return {
            "project_name": project_name,
            "project_summary": project_summary,
            "detected_modules": detected_modules,
            "tasks": tasks
        }

    def _heuristic_parse(self, text: str, fallback_title: str) -> Dict[str, Any]:
        """Rule-based heuristic fallback if local LLM is offline or timed out."""
        lines = text.split("\n")
        tasks = []
        modules = set()
        current_module = "General"
        current_task_title = None
        current_criteria = []

        for line in lines:
            line_str = line.strip()
            if not line_str:
                continue

            # Heading detection (# Module or Feature)
            if line_str.startswith("#"):
                clean_heading = re.sub(r"^#+\s*", "", line_str)
                if any(kw in clean_heading.lower() for kw in ["requirement", "feature", "module", "api"]):
                    current_module = clean_heading
                    modules.add(clean_heading)
                continue

            # Bullet points as tasks or criteria
            if line_str.startswith(("-", "*", "•", "1.", "2.", "3.", "4.", "5.")):
                clean_item = re.sub(r"^[-*•\d.]+\s*", "", line_str).strip()
                if len(clean_item) > 12:
                    # Determine target role from keywords
                    item_lower = clean_item.lower()
                    role = "FULLSTACK"
                    if any(k in item_lower for k in ["ui", "frontend", "react", "css", "page", "modal", "view"]):
                        role = "FRONTEND"
                    elif any(k in item_lower for k in ["api", "backend", "db", "database", "sql", "endpoint", "auth", "token"]):
                        role = "BACKEND"
                    elif any(k in item_lower for k in ["docker", "deploy", "ci/cd", "kubernetes", "aws", "server", "hook"]):
                        role = "DEVOPS"

                    tasks.append({
                        "temp_id": str(uuid.uuid4())[:8],
                        "title": clean_item,
                        "description": f"Extracted from section: {current_module}",
                        "priority": "HIGH" if any(w in item_lower for w in ["auth", "security", "core", "database"]) else "MEDIUM",
                        "target_role": role,
                        "acceptance_criteria": [
                            f"Verified implementation of {clean_item}",
                            "Unit tests passing for feature functionality"
                        ],
                        "is_selected": True,
                        "module": current_module
                    })

        if not tasks:
            tasks.append({
                "temp_id": str(uuid.uuid4())[:8],
                "title": f"Initial Development Setup for {fallback_title}",
                "description": "Establish core codebase architecture and repository foundation.",
                "priority": "HIGH",
                "target_role": "FULLSTACK",
                "acceptance_criteria": [
                    "Repository initialized with working dev environment",
                    "Core architecture documentation drafted"
                ],
                "is_selected": True
            })

        return {
            "project_name": fallback_title,
            "project_summary": f"Specification breakdown with {len(tasks)} extracted tasks across {len(modules) or 1} functional modules.",
            "detected_modules": list(modules) or ["Core Application"],
            "tasks": tasks[:15]
        }


def smart_assign_tasks_to_users(
    tasks: List[Dict[str, Any]], 
    users: List[Dict[str, Any]],
    settings: Optional[Dict[str, Any]] = None
) -> List[Dict[str, Any]]:
    """
    Smart Assignment v2: Scored multi-factor ranker with transparent receipts.
    Evaluates:
      1. Role affinity (target_role vs project_role)
      2. Skill match (task tokens vs confirmed skills)
      3. Module ownership (past code churn share)
      4. Capacity headroom (open points vs capacity)
      5. Priority vs Seniority (CRITICAL/HIGH lean towards Senior/Lead)
    """
    if not users:
        return tasks

    # Initialize tracking for member load during this batch
    user_loads = {}
    for u in users:
        u_id = str(u.get("id") or u.get("email") or u.get("name"))
        cap = u.get("capacity_pts_per_week")
        alloc = u.get("allocation_pct", 100) / 100.0
        eff_cap = (cap * alloc) if cap is not None else 10.0
        user_loads[u_id] = {
            "current_points": float(u.get("assigned_points", 0)),
            "effective_capacity": eff_cap,
            "has_explicit_capacity": cap is not None
        }

    PRIORITY_POINTS = {"CRITICAL": 5, "HIGH": 3, "MEDIUM": 2, "LOW": 1}
    assigned_tasks = []

    for task in tasks:
        target_role = (task.get("target_role") or "FULLSTACK").upper()
        priority = (task.get("priority") or "MEDIUM").upper()
        task_pts = PRIORITY_POINTS.get(priority, 2)
        task_text = f"{task.get('title', '')} {task.get('description', '')} {' '.join(task.get('acceptance_criteria', []))}".lower()
        task_module = (task.get("module") or "").lower()

        candidates_scores = []

        for user in users:
            u_id = str(user.get("id") or user.get("email") or user.get("name"))
            user_role = (user.get("role") or user.get("project_role") or "FULLSTACK").upper()
            seniority = (user.get("seniority") or "MID").upper()
            skills = [s.lower() for s in (user.get("skills") or [])]
            module_ownership = user.get("module_ownership") or {}

            # 1. Role Affinity (Weight: 0.35)
            if user_role == target_role:
                role_score = 1.0
                role_reason = f"{user_role} role"
            elif user_role == "FULLSTACK" or target_role == "FULLSTACK":
                role_score = 0.85
                role_reason = "Fullstack affinity"
            else:
                role_score = 0.20
                role_reason = f"{user_role} (cross-role)"

            # 2. Skill Match (Weight: 0.25)
            matched_skills = [s for s in skills if s in task_text]
            if matched_skills:
                skill_score = min(1.0, 0.6 + 0.2 * len(matched_skills))
                skill_reason = f"matched {','.join(matched_skills[:2])}"
            else:
                skill_score = 0.50 if not skills else 0.40
                # Neutral score when no data: say so instead of implying an assessment.
                skill_reason = "skills not recorded" if not skills else "no matching skill"

            # 3. Module Ownership (Weight: 0.20)
            ownership_share = 0.0
            for prefix, share in module_ownership.items():
                if prefix.lower() in task_text or (task_module and prefix.lower() in task_module):
                    ownership_share = max(ownership_share, float(share))
            if ownership_share > 0:
                mod_score = min(1.0, 0.4 + ownership_share * 0.8)
                mod_reason = f"owns {int(ownership_share * 100)}% of module"
            else:
                mod_score = 0.50
                mod_reason = "no code-ownership data" if not module_ownership else "no ownership in this area"

            # 4. Capacity Headroom (Weight: 0.15)
            load_data = user_loads[u_id]
            curr_pts = load_data["current_points"]
            eff_cap = load_data["effective_capacity"]
            headroom = eff_cap - curr_pts

            if load_data["has_explicit_capacity"]:
                if curr_pts >= eff_cap:
                    cap_score = 0.05  # Heavily penalize overloaded members
                    cap_reason = "at capacity"
                elif curr_pts + task_pts > eff_cap:
                    cap_score = 0.30
                    cap_reason = f"{int(headroom)} pts free (tight)"
                else:
                    cap_score = 1.0
                    cap_reason = f"{int(headroom)}/{int(eff_cap)} pts free"
            else:
                # No capacity set -> count as neutral with mild balancing
                cap_score = max(0.4, 1.0 - (curr_pts * 0.08))
                cap_reason = f"{int(curr_pts)} pts queued"

            # 5. Priority vs Seniority (Weight: 0.05)
            if priority in ("CRITICAL", "HIGH"):
                sen_score = 1.0 if seniority in ("SENIOR", "LEAD") else (0.75 if seniority == "MID" else 0.5)
            else:
                sen_score = 1.0 if seniority in ("MID", "JUNIOR") else (0.8 if seniority == "SENIOR" else 0.6)

            # Combined Score
            total_score = (
                role_score * 0.35 +
                skill_score * 0.25 +
                mod_score * 0.20 +
                cap_score * 0.15 +
                sen_score * 0.05
            )

            score_pct = int(round(total_score * 100))
            receipt = (
                f"Suggested {user.get('name')} ({score_pct}%): role {role_reason}; "
                f"skills {skill_reason}; ownership {mod_reason}; workload {cap_reason}"
            )
            candidates_scores.append((total_score, user, receipt, u_id, task_pts))

        # Select highest-scoring candidate
        candidates_scores.sort(key=lambda x: x[0], reverse=True)
        winner_score, winner_user, winner_receipt, winner_uid, pts = candidates_scores[0]

        # Update winner load
        user_loads[winner_uid]["current_points"] += pts

        runner_ups = [
            f"{c[1].get('name')} {int(round(c[0] * 100))}%" for c in candidates_scores[1:3]
        ]
        if runner_ups:
            winner_receipt += f". Alternatives: {', '.join(runner_ups)}"
        updated_task = {
            **task,
            "assigned_to": winner_user.get("id") or winner_user.get("email"),
            "assigned_user_name": winner_user.get("name"),
            "assignment_receipt": winner_receipt,
            "assignment_score": round(winner_score, 3),
        }
        assigned_tasks.append(updated_task)

    return assigned_tasks
