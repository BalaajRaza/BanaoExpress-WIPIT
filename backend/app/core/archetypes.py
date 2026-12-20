import re
import json
import uuid
import logging
from typing import Dict, Any, List, Optional
from app.core.llm_client import OllamaClient

logger = logging.getLogger("wipit.archetypes")

ARCHETYPE_SYSTEM_PROMPTS: Dict[str, str] = {
    "FINTECH": (
        "You are a Principal Financial Systems Architect. "
        "You design mission-critical, double-entry ledgers, transactional outboxes, and compliance systems. "
        "Strict rules: Emphasize idempotency keys, ACID transaction isolation, HMAC/RSA cryptographic signatures, "
        "audit logs, and strict financial precision. Security and ledger reconciliation tasks MUST be priority CRITICAL or HIGH."
    ),
    "SAAS": (
        "You are a Principal B2B SaaS Architect. "
        "You design multi-tenant web platforms and enterprise workflows. "
        "Strict rules: Emphasize organization/tenant data isolation, JWT/OAuth2 session tokens, RBAC permissions, "
        "REST/GraphQL API endpoints, database migrations, Stripe billing hooks, and usage telemetry dashboards."
    ),
    "MOBILE": (
        "You are a Principal Mobile & Real-Time Sync Architect. "
        "You design responsive, offline-first mobile applications. "
        "Strict rules: Emphasize local SQLite caching, WebSocket delta synchronization, background push notifications, "
        "network reconnection retry policies, and touch gesture UI workflows."
    ),
    "API": (
        "You are a Principal Distributed Systems & Cloud Architect. "
        "You design high-throughput microservices and API meshes. "
        "Strict rules: Emphasize gRPC/REST contracts, Docker multi-stage builds, Kafka event streams, "
        "Kubernetes manifests, health probes, circuit breakers, and rate limiting."
    ),
    "CUSTOM": (
        "You are a Lead Software Architect. "
        "You design modular, test-driven software architectures. "
        "Strict rules: Produce atomic, testable engineering tasks with concrete acceptance criteria and clean domain separation."
    )
}

ARCHETYPE_DOMAIN_KEYWORDS: Dict[str, List[str]] = {
    "FINTECH": ["ledger", "double-entry", "idempotency", "reconciliation", "audit", "stripe", "webhook", "transaction", "balance"],
    "SAAS": ["tenant", "auth", "jwt", "oauth", "organization", "dashboard", "billing", "api", "rbac", "role"],
    "MOBILE": ["sync", "offline", "cache", "websocket", "notification", "push", "touch", "reactive", "local"],
    "API": ["grpc", "docker", "service", "kafka", "event", "circuit", "rate", "limit", "endpoint", "k8s"],
    "CUSTOM": ["module", "component", "service", "data", "ui", "logic", "test"]
}

DEFAULT_ARCHETYPE_SKELETONS: Dict[str, Dict[str, Any]] = {
    "FINTECH": {
        "modules": ["Ledger Core", "Authentication & Idempotency", "Event Outbox & Webhooks", "Compliance & Audit"],
        "tasks": [
            {
                "title": "Implement Double-Entry Journal Entry Engine",
                "description": "Atomic debit/credit ledger validation ensuring zero-sum balance per currency.",
                "priority": "CRITICAL",
                "target_role": "BACKEND",
                "acceptance_criteria": [
                    "Debits strictly equal credits across accounts",
                    "Database transaction rollback on unbalance",
                    "Immutable ledger audit record written"
                ]
            },
            {
                "title": "Idempotency Key Middleware & Request Deduplication",
                "description": "Cache incoming Idempotency-Key headers in Redis to prevent double-charging or duplicate entries.",
                "priority": "HIGH",
                "target_role": "BACKEND",
                "acceptance_criteria": [
                    "Duplicate request returns cached response",
                    "Idempotency keys expire after 24 hours",
                    "Atomic lock acquired during in-flight processing"
                ]
            },
            {
                "title": "Transactional Outbox Pattern for Payment Events",
                "description": "Persist outgoing payment events in the same database transaction as ledger mutation.",
                "priority": "HIGH",
                "target_role": "DEVOPS",
                "acceptance_criteria": [
                    "Outbox table populated atomically with ledger transaction",
                    "Background worker polls and publishes events to message bus",
                    "At-least-once delivery guarantee verified"
                ]
            },
            {
                "title": "Financial Audit Log & Reconciliation Explorer",
                "description": "Responsive UI displaying ledger journals, balance verifications, and compliance logs.",
                "priority": "MEDIUM",
                "target_role": "FRONTEND",
                "acceptance_criteria": [
                    "Search transactions by reference ID, account, and timestamp",
                    "Real-time balance mismatch warning banner",
                    "Export ledger audit trail to CSV/JSON"
                ]
            }
        ]
    },
    "SAAS": {
        "modules": ["Auth & Organization Tenancy", "API Gateway & Resources", "Dashboard & Metrics", "Billing & Subscriptions"],
        "tasks": [
            {
                "title": "Multi-Tenant JWT Authentication & RBAC Middleware",
                "description": "Validate Bearer JWTs and enforce organization boundaries on all resource queries.",
                "priority": "HIGH",
                "target_role": "BACKEND",
                "acceptance_criteria": [
                    "Tenant ID claims extracted and validated from JWT",
                    "Cross-tenant data queries return 403 Forbidden",
                    "Role permissions (Admin, Member, Viewer) verified per route"
                ]
            },
            {
                "title": "Responsive Management Dashboard & Metric Charts",
                "description": "Build high-density React dashboard visualizing active workspace members and usage metrics.",
                "priority": "MEDIUM",
                "target_role": "FRONTEND",
                "acceptance_criteria": [
                    "Live usage metric cards with trend indicators",
                    "Tenant selector and workspace switcher dropdown",
                    "Responsive grid layout across desktop and mobile"
                ]
            },
            {
                "title": "REST API CRUD Endpoints with Schema Validation",
                "description": "Expose standard REST endpoints with Pydantic request/response validation and pagination.",
                "priority": "HIGH",
                "target_role": "BACKEND",
                "acceptance_criteria": [
                    "Paginated list endpoints with cursor or offset support",
                    "Invalid input payloads return HTTP 422 with field errors",
                    "Standardized JSON error envelope structure"
                ]
            },
            {
                "title": "Automated Docker & CI/CD Deployment Pipeline",
                "description": "Multi-stage Dockerfile and GitHub Actions workflow for linting, testing, and container deployment.",
                "priority": "MEDIUM",
                "target_role": "DEVOPS",
                "acceptance_criteria": [
                    "Production container image size under 100MB",
                    "Automated pytest test suite running on PR branch",
                    "Zero-downtime rolling deployment configuration"
                ]
            }
        ]
    },
    "MOBILE": {
        "modules": ["Offline Storage", "WebSocket Sync Engine", "Mobile UI Views", "Push Notifications"],
        "tasks": [
            {
                "title": "Offline-First SQLite Cache Layer",
                "description": "Local on-device persistence layer caching API responses and queuing offline mutations.",
                "priority": "HIGH",
                "target_role": "BACKEND",
                "acceptance_criteria": [
                    "Full read access to cached records without active network",
                    "Offline mutations queued in local transaction log",
                    "Automatic conflict resolution on reconnection"
                ]
            },
            {
                "title": "Real-Time WebSocket State Synchronization",
                "description": "Bi-directional WebSocket connection streaming incremental state deltas to the client.",
                "priority": "HIGH",
                "target_role": "FULLSTACK",
                "acceptance_criteria": [
                    "Automatic reconnection with exponential backoff",
                    "Heartbeat ping/pong maintaining connection health",
                    "State delta patches applied atomically to local state"
                ]
            },
            {
                "title": "Touch-Optimized Mobile View Components",
                "description": "Responsive mobile UI with pull-to-refresh, swipe-to-delete, and fluid transitions.",
                "priority": "MEDIUM",
                "target_role": "FRONTEND",
                "acceptance_criteria": [
                    "Pull-to-refresh triggers sync cycle",
                    "Smooth 60fps gesture interactions",
                    "Haptic feedback on critical state mutations"
                ]
            }
        ]
    },
    "API": {
        "modules": ["Service Mesh Contracts", "Event Streaming", "Containerization & K8s", "Telemetry & Probes"],
        "tasks": [
            {
                "title": "Define Protocol Buffer / gRPC Service Definitions",
                "description": "Author proto3 specifications for inter-service RPC communications with strong typing.",
                "priority": "HIGH",
                "target_role": "BACKEND",
                "acceptance_criteria": [
                    "Proto files compiled to language-specific stubs",
                    "Client interceptors for tracing context propagation",
                    "Backwards compatibility checks in CI"
                ]
            },
            {
                "title": "Kafka Event Consumer with Dead-Letter Queue",
                "description": "High-throughput asynchronous consumer with error handling and poison-pill routing.",
                "priority": "HIGH",
                "target_role": "DEVOPS",
                "acceptance_criteria": [
                    "Failed message retries with exponential backoff",
                    "Poison messages routed to Dead-Letter Queue after 3 attempts",
                    "Consumer group lag metric exposed for Prometheus"
                ]
            },
            {
                "title": "Kubernetes Helm Chart & Health Probes",
                "description": "Production Kubernetes deployment manifests with liveness/readiness probes and horizontal scaling.",
                "priority": "MEDIUM",
                "target_role": "DEVOPS",
                "acceptance_criteria": [
                    "Liveness probe verifying process responsiveness",
                    "Readiness probe verifying DB and queue connectivity",
                    "Resource requests and limits configured"
                ]
            }
        ]
    },
    "CUSTOM": {
        "modules": ["Core Architecture", "Data Layer", "User Interface", "Infrastructure"],
        "tasks": [
            {
                "title": "Core Domain Architecture & Entities",
                "description": "Define primary domain entities, data models, and business logic interfaces.",
                "priority": "HIGH",
                "target_role": "BACKEND",
                "acceptance_criteria": [
                    "Data models validated against business requirements",
                    "Unit test coverage for core business logic",
                    "Clean separation between storage and application logic"
                ]
            },
            {
                "title": "User Interface & Experience Workflows",
                "description": "Design and build user-facing screens with responsive layout and state management.",
                "priority": "MEDIUM",
                "target_role": "FRONTEND",
                "acceptance_criteria": [
                    "Primary user flow accessible and functional",
                    "Loading, error, and empty states rendered properly",
                    "Component unit tests passing"
                ]
            },
            {
                "title": "Testing, Tooling & Continuous Integration",
                "description": "Establish test suites, linting rules, and automated build verification.",
                "priority": "MEDIUM",
                "target_role": "DEVOPS",
                "acceptance_criteria": [
                    "Automated test runner configured in repository",
                    "Code formatting and lint enforcement rules established"
                ]
            }
        ]
    }
}


def scaffold_project_intent(
    archetype: str,
    intent: str,
    project_name: Optional[str] = None,
    llm_client: Optional[OllamaClient] = None
) -> Dict[str, Any]:
    """
    Synthesize an initial architectural skeleton and atomic task backlog
    using archetype system prompt context and natural language intent.
    """
    arch = (archetype or "CUSTOM").upper()
    if arch not in ARCHETYPE_SYSTEM_PROMPTS:
        arch = "CUSTOM"

    title = project_name or (
        intent.split(".")[0].strip()[:60] if intent else f"{arch.capitalize()} Workspace"
    )

    client = llm_client or OllamaClient()

    # Prompt combining system context + natural language intent
    system_prompt = ARCHETYPE_SYSTEM_PROMPTS[arch]
    prompt = f"""{system_prompt}

The software team wants to build the following project:
"{intent.strip()}"

Project Working Title: "{title}"

Generate an architectural task backlog for a Kanban board.
Respond with ONLY this JSON schema (no extra text):
{{
  "project_name": "{title}",
  "project_summary": "1-2 sentence technical overview",
  "detected_modules": ["Module 1", "Module 2", "Module 3"],
  "tasks": [
    {{
      "title": "Action-oriented task title",
      "description": "Technical details and implementation expectations",
      "priority": "CRITICAL|HIGH|MEDIUM|LOW",
      "target_role": "BACKEND|FRONTEND|FULLSTACK|DEVOPS|PM",
      "acceptance_criteria": [
        "First verifiable criteria",
        "Second verifiable criteria",
        "Third verifiable criteria"
      ]
    }}
  ]
}}
"""

    if client.is_alive(auto_start=False):
        try:
            raw = client.generate(prompt=prompt, system=system_prompt, format_json=True, temperature=0.1)
            # Parse json
            cleaned = re.sub(r"^```json\s*", "", raw.strip())
            cleaned = re.sub(r"\s*```$", "", cleaned)
            data = json.loads(cleaned)
            if data and isinstance(data.get("tasks"), list) and len(data["tasks"]) > 0:
                tasks = []
                for item in data["tasks"]:
                    tasks.append({
                        "temp_id": str(uuid.uuid4())[:8],
                        "title": item.get("title", "Task"),
                        "description": item.get("description", ""),
                        "priority": item.get("priority", "MEDIUM"),
                        "target_role": item.get("target_role", "FULLSTACK"),
                        "acceptance_criteria": item.get("acceptance_criteria") or ["Implementation verified"],
                        "is_selected": True,
                        "module": item.get("module") or "Core Architecture"
                    })
                return {
                    "project_name": data.get("project_name", title),
                    "project_summary": data.get("project_summary", f"{arch} architecture for {title}"),
                    "detected_modules": data.get("detected_modules") or ["Core Architecture"],
                    "tasks": tasks
                }
        except Exception as e:
            logger.warning(f"LLM scaffold generation failed: {e}. Falling back to archetype template.")

    # Heuristic fallback using archetype skeleton tailored to intent
    template = DEFAULT_ARCHETYPE_SKELETONS.get(arch, DEFAULT_ARCHETYPE_SKELETONS["CUSTOM"])
    tasks = []
    for item in template["tasks"]:
        tasks.append({
            "temp_id": str(uuid.uuid4())[:8],
            "title": item["title"],
            "description": f"{item['description']} Tailored for: {intent.strip()}" if intent else item["description"],
            "priority": item["priority"],
            "target_role": item["target_role"],
            "acceptance_criteria": list(item["acceptance_criteria"]),
            "is_selected": True,
            "module": item.get("module") or (template["modules"][0] if template.get("modules") else "General")
        })

    return {
        "project_name": title,
        "project_summary": f"Autonomous {arch} architecture plan synthesized for '{intent.strip() or title}'.",
        "detected_modules": list(template["modules"]),
        "tasks": tasks
    }
