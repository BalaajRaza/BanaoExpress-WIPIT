import json
import pytest
from unittest.mock import MagicMock
from app.core.prd_parser import (
    PRDParser,
    extract_text_from_file_bytes,
    sanitize_prd_text,
    smart_assign_tasks_to_users
)


def test_extract_text_from_markdown_bytes():
    raw_md = b"# Project Spec\n\n## Core Feature\n- Implement user signup"
    extracted = extract_text_from_file_bytes(raw_md, "spec.md")
    assert "Implement user signup" in extracted
    assert "# Project Spec" in extracted


def test_sanitize_prd_text():
    raw = "Header\r\n\r\n\r\n\r\nParagraph 1\r\n\r\nParagraph 2"
    cleaned = sanitize_prd_text(raw, max_chars=100)
    assert "\r\n" not in cleaned
    assert "\n\n\n" not in cleaned
    assert "Paragraph 1" in cleaned


def test_smart_assign_tasks_to_users():
    users = [
        {"id": "u-1", "name": "David", "role": "BACKEND"},
        {"id": "u-2", "name": "Sarah", "role": "FRONTEND"},
        {"id": "u-3", "name": "Alex", "role": "DEVOPS"}
    ]
    tasks = [
        {"temp_id": "t-1", "title": "Setup PostgreSQL Database", "target_role": "BACKEND"},
        {"temp_id": "t-2", "title": "Build Navbar Component", "target_role": "FRONTEND"},
        {"temp_id": "t-3", "title": "Configure Docker Container", "target_role": "DEVOPS"}
    ]

    assigned = smart_assign_tasks_to_users(tasks, users)
    assert assigned[0]["assigned_to"] == "u-1"
    assert assigned[0]["assigned_user_name"] == "David"

    assert assigned[1]["assigned_to"] == "u-2"
    assert assigned[1]["assigned_user_name"] == "Sarah"

    assert assigned[2]["assigned_to"] == "u-3"
    assert assigned[2]["assigned_user_name"] == "Alex"


def test_prd_parser_heuristic():
    sample_spec = """
    # Project Nexus

    ## Module: Authentication
    - Implement JWT token authorization endpoint
    - Build login page with responsive CSS

    ## Module: Infrastructure
    - Configure Dockerfile and deployment hook
    """
    parser = PRDParser(llm_client=None)
    # Call heuristic parse directly or with mock
    result = parser._heuristic_parse(sample_spec, "Project Nexus")

    assert result["project_name"] == "Project Nexus"
    assert len(result["tasks"]) >= 2
    titles = [t["title"] for t in result["tasks"]]
    assert any("JWT" in title for title in titles)
    assert any("login page" in title.lower() for title in titles)


def test_prd_parser_llm_success():
    mock_llm = MagicMock()
    mock_response = json.dumps({
        "project_name": "TaskFlow Pro",
        "project_summary": "Autonomous workflow management system",
        "detected_modules": ["Auth", "Dashboard"],
        "tasks": [
            {
                "title": "Create User Authentication Service",
                "description": "Handle signup, login, and token generation.",
                "priority": "HIGH",
                "target_role": "BACKEND",
                "acceptance_criteria": [
                    "Bcrypt password hashing implemented",
                    "JWT signed with HMAC-SHA256"
                ]
            }
        ]
    })
    mock_llm.generate.return_value = mock_response

    parser = PRDParser(llm_client=mock_llm)
    result = parser.parse_prd("Some raw PRD text here", "TaskFlow")

    assert result["project_name"] == "TaskFlow Pro"
    assert len(result["tasks"]) == 1
    assert result["tasks"][0]["title"] == "Create User Authentication Service"
    assert result["tasks"][0]["priority"] == "HIGH"
    assert result["tasks"][0]["target_role"] == "BACKEND"
    assert len(result["tasks"][0]["acceptance_criteria"]) == 2

