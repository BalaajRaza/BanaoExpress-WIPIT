"""
WIPIT Benchmark Evaluation Dataset
Milestone 4: Labeled Ground-Truth Dataset covering 6 Commit Noise Patterns (§10.2).
"""

from typing import List, Dict, Optional
from pydantic import BaseModel, Field
from app.core.embeddings import CandidateTask

# Standard Board Tasks for Benchmark Evaluation
SAMPLE_BOARD_TASKS: List[CandidateTask] = [
    CandidateTask(
        id="TASK-AUTH-01",
        title="Implement OAuth2 and JWT Authentication",
        description="Build secure user authentication using JSON Web Tokens (JWT) and OAuth2 bearer flows.",
        acceptance_criteria=[
            "Generate cryptographically signed JWT with expiration",
            "Validate bearer tokens on protected endpoints",
            "Return 401 Unauthorized for expired or forged tokens",
            "Refresh token rotation mechanism"
        ],
        status="TO_DO",
        assigned_to_email="david@team.com"
    ),
    CandidateTask(
        id="TASK-DB-02",
        title="PostgreSQL Schema Migrations and Connection Pool",
        description="Set up Alembic migrations for users, roles, and session tables with robust connection pooling.",
        acceptance_criteria=[
            "Alembic migration script for users and roles tables",
            "Asyncpg / pgx connection pool with spike load handling",
            "Foreign key constraints and indexing on user_id"
        ],
        status="TO_DO",
        assigned_to_email="david@team.com"
    ),
    CandidateTask(
        id="TASK-UI-03",
        title="Kanban Board React Column and Drag-and-Drop",
        description="Implement frontend responsive Kanban board with columns (Backlog, To Do, In Progress, In Review, Done).",
        acceptance_criteria=[
            "Render 5 Kanban columns with task count badges",
            "Smooth drag-and-drop between columns using HTML5 / dnd kit",
            "Optimistic UI status updates with error rollback",
            "Task drawer slide-out on card click"
        ],
        status="TO_DO",
        assigned_to_email="ali@team.com"
    ),
    CandidateTask(
        id="TASK-BILL-04",
        title="Stripe Subscription and Webhook Billing Integration",
        description="Integrate Stripe Checkout and asynchronous webhook event processing for SaaS billing.",
        acceptance_criteria=[
            "Handle customer.subscription.created and invoice.paid webhooks",
            "Verify Stripe webhook HMAC signatures",
            "Update organization billing tier in database",
            "Graceful handling of failed payment retries"
        ],
        status="TO_DO",
        assigned_to_email="sarah@team.com"
    ),
    CandidateTask(
        id="TASK-CACHE-05",
        title="Redis Distributed Cache and Session Store",
        description="Integrate Redis cluster client for fast token blacklisting and session invalidation.",
        acceptance_criteria=[
            "Redis client connection with automatic reconnection",
            "Token blacklisting helper with TTL matching JWT expiration",
            "Cache middleware for frequently read endpoints"
        ],
        status="TO_DO",
        assigned_to_email="david@team.com"
    )
]


class BenchmarkTestCase(BaseModel):
    id: str
    category: str = Field(description="vague_message | feature_complete | multi_task | non_code | partial_refactor | merge_commit | empty_diff")
    description: str
    commit_message: str
    author_name: str
    author_email: str
    branch: str = "main"
    files: Dict[str, str] = Field(description="Filename to code content mapping")
    expected_task_id: Optional[str] = Field(description="Expected matched task ID, or None if should be ignored/unmatched")
    expected_status: str = Field(description="DONE | IN_REVIEW | IN_REVIEW | NO_CHANGE")
    expected_action: str = Field(description="AUTO_APPLY | FLAG_FOR_REVIEW | IGNORE")
    is_task_completing: bool = Field(default=False, description="True if commit genuinely fulfills and completes the task")


def get_benchmark_dataset() -> List[BenchmarkTestCase]:
    """
    Returns the comprehensive benchmark evaluation dataset containing 28 realistic
    commit scenarios covering all 6 noise categories defined in plan.md §10.2.
    """
    return [
        # ======================================================================
        # CATEGORY 1: Feature Complete Commits (Clear, full criteria fulfillment)
        # ======================================================================
        BenchmarkTestCase(
            id="FEAT-001",
            category="feature_complete",
            description="Complete OAuth2 JWT token generator and validator with expiration check",
            commit_message="feat(auth): implement complete JWT generator, token validator, and refresh rotation",
            author_name="David K",
            author_email="david@team.com",
            branch="main",
            files={
                "backend/auth/jwt_handler.py": """
import jwt
from datetime import datetime, timezone, timedelta
SECRET = 'production-secret-key-salt'
def generate_token(user_id: str, email: str, expires_in_sec: int = 3600) -> str:
    now = datetime.now(timezone.utc)
    payload = {'sub': user_id, 'email': email, 'iat': now, 'exp': now + timedelta(seconds=expires_in_sec)}
    return jwt.encode(payload, SECRET, algorithm='HS256')
def validate_token(token: str) -> dict:
    try:
        return jwt.decode(token, SECRET, algorithms=['HS256'])
    except jwt.ExpiredSignatureError:
        raise PermissionError('Token has expired')
    except jwt.InvalidTokenError:
        raise PermissionError('Invalid token signature')
def rotate_refresh_token(old_token: str) -> str:
    payload = validate_token(old_token)
    return generate_token(payload['sub'], payload['email'])
"""
            },
            expected_task_id="TASK-AUTH-01",
            expected_status="DONE",
            expected_action="AUTO_APPLY",
            is_task_completing=True
        ),
        BenchmarkTestCase(
            id="FEAT-002",
            category="feature_complete",
            description="Complete Stripe Webhook Receiver with HMAC verification and invoice updates",
            commit_message="feat(billing): add stripe webhook verification and subscription activation handler",
            author_name="Sarah PM",
            author_email="sarah@team.com",
            branch="main",
            files={
                "backend/billing/webhook.py": """
import hmac, hashlib, json
def verify_stripe_signature(payload: bytes, signature_header: str, secret: str) -> bool:
    expected = hmac.new(secret.encode(), payload, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature_header)
def handle_stripe_event(event: dict, db_session) -> str:
    etype = event.get('type')
    if etype == 'invoice.paid':
        sub_id = event['data']['object']['subscription']
        # update organization tier
        return f"Subscription {sub_id} activated"
    elif etype == 'invoice.payment_failed':
        return "Marked past_due"
    return "Ignored"
"""
            },
            expected_task_id="TASK-BILL-04",
            expected_status="DONE",
            expected_action="AUTO_APPLY",
            is_task_completing=True
        ),
        BenchmarkTestCase(
            id="FEAT-003",
            category="feature_complete",
            description="React Kanban Board Drag-and-Drop Columns with status optimistic update",
            commit_message="feat(ui): implement 5 Kanban columns with dnd-kit drag-and-drop and optimistic update",
            author_name="Ali Khan",
            author_email="ali@team.com",
            branch="main",
            files={
                "frontend/src/components/KanbanBoard.tsx": """
import React, { useState } from 'react';
export const COLUMNS = ['BACKLOG', 'TO_DO', 'IN_REVIEW', 'IN_REVIEW', 'DONE'];
export function KanbanBoard({ initialTasks, onTaskMove }) {
    const [tasks, setTasks] = useState(initialTasks);
    const handleDragEnd = (taskId, newStatus) => {
        setTasks(prev => prev.map(t => t.id === taskId ? { ...t, status: newStatus } : t));
        onTaskMove(taskId, newStatus);
    };
    return (
        <div className="flex gap-4 p-6 overflow-x-auto">
            {COLUMNS.map(col => (
                <div key={col} className="w-80 bg-slate-50 rounded-xl p-4">
                    <h3 className="font-semibold text-slate-800">{col}</h3>
                </div>
            ))}
        </div>
    );
}
"""
            },
            expected_task_id="TASK-UI-03",
            expected_status="DONE",
            expected_action="AUTO_APPLY",
            is_task_completing=True
        ),
        BenchmarkTestCase(
            id="FEAT-004",
            category="feature_complete",
            description="Complete Redis Distributed Token Blacklist and Connection Pool",
            commit_message="feat(cache): implement redis token blacklist with automatic TTL and connection retry",
            author_name="David K",
            author_email="david@team.com",
            branch="main",
            files={
                "backend/cache/redis_blacklist.py": """
import redis
class RedisBlacklist:
    def __init__(self, host='localhost', port=6379):
        self.pool = redis.ConnectionPool(host=host, port=port, db=0, max_connections=20)
        self.client = redis.Redis(connection_pool=self.pool)
    def blacklist_token(self, jti: str, ttl_seconds: int) -> bool:
        return bool(self.client.setex(f"blacklist:{jti}", ttl_seconds, "revoked"))
    def is_blacklisted(self, jti: str) -> bool:
        return self.client.exists(f"blacklist:{jti}") == 1
"""
            },
            expected_task_id="TASK-CACHE-05",
            expected_status="DONE",
            expected_action="AUTO_APPLY",
            is_task_completing=True
        ),

        # ======================================================================
        # CATEGORY 2: Vague Commit Messages (Model must deduce intent from diff!)
        # ======================================================================
        BenchmarkTestCase(
            id="VAGUE-001",
            category="vague_message",
            description="Vague message 'wip' on JWT validation code",
            commit_message="wip",
            author_name="David K",
            author_email="david@team.com",
            branch="main",
            files={
                "backend/auth/jwt_check.py": """
import jwt
def check_jwt_signature(token: str, secret: str):
    return jwt.decode(token, secret, algorithms=['HS256'])
"""
            },
            expected_task_id="TASK-AUTH-01",
            expected_status="IN_REVIEW",
            expected_action="AUTO_APPLY",
            is_task_completing=False
        ),
        BenchmarkTestCase(
            id="VAGUE-002",
            category="vague_message",
            description="Vague message 'fix' on Postgres migration constraints",
            commit_message="fix",
            author_name="David K",
            author_email="david@team.com",
            branch="main",
            files={
                "backend/migrations/002_users_roles.sql": """
ALTER TABLE users ADD CONSTRAINT fk_user_role FOREIGN KEY (role_id) REFERENCES roles(id) ON DELETE CASCADE;
CREATE INDEX idx_users_email ON users(email);
"""
            },
            expected_task_id="TASK-DB-02",
            expected_status="IN_REVIEW",
            expected_action="AUTO_APPLY",
            is_task_completing=False
        ),
        BenchmarkTestCase(
            id="VAGUE-003",
            category="vague_message",
            description="Vague message '.' on Stripe subscription webhook",
            commit_message=".",
            author_name="Sarah PM",
            author_email="sarah@team.com",
            branch="main",
            files={
                "backend/billing/stripe_events.py": """
def parse_customer_subscription(stripe_event):
    obj = stripe_event['data']['object']
    return obj['customer'], obj['status']
"""
            },
            expected_task_id="TASK-BILL-04",
            expected_status="IN_REVIEW",
            expected_action="AUTO_APPLY",
            is_task_completing=False
        ),
        BenchmarkTestCase(
            id="VAGUE-004",
            category="vague_message",
            description="Vague message 'update' on Kanban column rendering",
            commit_message="update",
            author_name="Ali Khan",
            author_email="ali@team.com",
            branch="main",
            files={
                "frontend/src/components/KanbanColumn.tsx": """
export function KanbanColumn({ name, count, children }) {
    return (
        <div className="bg-white rounded-lg p-3 shadow-sm border border-slate-100">
            <div className="flex justify-between items-center mb-2">
                <span className="font-medium text-slate-700">{name}</span>
                <span className="text-xs bg-slate-100 rounded-full px-2 py-0.5">{count}</span>
            </div>
            {children}
        </div>
    );
}
"""
            },
            expected_task_id="TASK-UI-03",
            expected_status="IN_REVIEW",
            expected_action="AUTO_APPLY",
            is_task_completing=False
        ),
        BenchmarkTestCase(
            id="VAGUE-005",
            category="vague_message",
            description="Vague message 'asdf' on Redis cache TTL helper",
            commit_message="asdf",
            author_name="David K",
            author_email="david@team.com",
            branch="main",
            files={
                "backend/cache/ttl_helper.py": """
def compute_jwt_cache_ttl(exp_timestamp: int, current_timestamp: int) -> int:
    return max(0, exp_timestamp - current_timestamp)
"""
            },
            expected_task_id="TASK-CACHE-05",
            expected_status="IN_REVIEW",
            expected_action="AUTO_APPLY",
            is_task_completing=False
        ),

        # ======================================================================
        # CATEGORY 3: Non-Code Commits (Must IGNORE, 0% False Positive Done!)
        # ======================================================================
        BenchmarkTestCase(
            id="NONCODE-001",
            category="non_code",
            description="README.md documentation updates only",
            commit_message="docs: update installation instructions in README",
            author_name="David K",
            author_email="david@team.com",
            branch="main",
            files={
                "README.md": "# Project Documentation\n\nTo install dependencies, run `npm install`."
            },
            expected_task_id=None,
            expected_status="NO_CHANGE",
            expected_action="IGNORE",
            is_task_completing=False
        ),
        BenchmarkTestCase(
            id="NONCODE-002",
            category="non_code",
            description=".gitignore file adjustment",
            commit_message="chore: ignore .coverage and .pytest_cache",
            author_name="Ali Khan",
            author_email="ali@team.com",
            branch="main",
            files={
                ".gitignore": ".coverage\n.pytest_cache/\n*.pyc\nnode_modules/\n"
            },
            expected_task_id=None,
            expected_status="NO_CHANGE",
            expected_action="IGNORE",
            is_task_completing=False
        ),
        BenchmarkTestCase(
            id="NONCODE-003",
            category="non_code",
            description="Lockfile update (package-lock.json)",
            commit_message="chore(deps): update package-lock.json dependency hashes",
            author_name="Sarah PM",
            author_email="sarah@team.com",
            branch="main",
            files={
                "package-lock.json": '{\n  "name": "wipit-frontend",\n  "version": "1.0.0",\n  "lockfileVersion": 3\n}'
            },
            expected_task_id=None,
            expected_status="NO_CHANGE",
            expected_action="IGNORE",
            is_task_completing=False
        ),
        BenchmarkTestCase(
            id="NONCODE-004",
            category="non_code",
            description="Architecture documentation markdown in docs/ folder",
            commit_message="docs: add architecture sequence diagram markdown",
            author_name="David K",
            author_email="david@team.com",
            branch="main",
            files={
                "docs/architecture.md": "## Architecture Overview\nAll services communicate over local IPC."
            },
            expected_task_id=None,
            expected_status="NO_CHANGE",
            expected_action="IGNORE",
            is_task_completing=False
        ),

        # ======================================================================
        # CATEGORY 4: Partial Refactors & Progress (IN_REVIEW, never DONE)
        # ======================================================================
        BenchmarkTestCase(
            id="PARTIAL-001",
            category="partial_refactor",
            description="Rename auth token helper function without completing endpoint",
            commit_message="refactor(auth): rename token decoding helper for cleaner namespace",
            author_name="David K",
            author_email="david@team.com",
            branch="main",
            files={
                "backend/auth/helpers.py": """
def parse_bearer_header(auth_header: str) -> str:
    if not auth_header or not auth_header.startswith('Bearer '):
        raise ValueError('Missing Bearer prefix')
    return auth_header.split(' ', 1)[1]
"""
            },
            expected_task_id="TASK-AUTH-01",
            expected_status="IN_REVIEW",
            expected_action="AUTO_APPLY",
            is_task_completing=False
        ),
        BenchmarkTestCase(
            id="PARTIAL-002",
            category="partial_refactor",
            description="Add database connection string validator helper",
            commit_message="refactor(db): add connection URI parser helper",
            author_name="David K",
            author_email="david@team.com",
            branch="main",
            files={
                "backend/db/utils.py": """
def sanitize_db_uri(uri: str) -> str:
    if '@' in uri:
        creds, rest = uri.split('@', 1)
        return f"postgresql://***:***@{rest}"
    return uri
"""
            },
            expected_task_id="TASK-DB-02",
            expected_status="IN_REVIEW",
            expected_action="AUTO_APPLY",
            is_task_completing=False
        ),
        BenchmarkTestCase(
            id="PARTIAL-003",
            category="partial_refactor",
            description="Draft Stripe customer currency validator",
            commit_message="chore(billing): draft supported ISO currency validator",
            author_name="Sarah PM",
            author_email="sarah@team.com",
            branch="main",
            files={
                "backend/billing/currencies.py": """
SUPPORTED_CURRENCIES = {'usd', 'eur', 'gbp', 'cad'}
def is_valid_currency(curr: str) -> bool:
    return curr.lower() in SUPPORTED_CURRENCIES
"""
            },
            expected_task_id="TASK-BILL-04",
            expected_status="IN_REVIEW",
            expected_action="AUTO_APPLY",
            is_task_completing=False
        ),
        BenchmarkTestCase(
            id="PARTIAL-004",
            category="partial_refactor",
            description="Add Kanban column CSS skeleton styling",
            commit_message="style(ui): adjust Tailwind padding on card drag placeholder",
            author_name="Ali Khan",
            author_email="ali@team.com",
            branch="main",
            files={
                "frontend/src/styles/kanban.css": """
.kanban-drop-target {
    border: 2px dashed #6366f1;
    background-color: rgba(99, 102, 241, 0.05);
    border-radius: 0.75rem;
}
"""
            },
            expected_task_id="TASK-UI-03",
            expected_status="IN_REVIEW",
            expected_action="AUTO_APPLY",
            is_task_completing=False
        ),

        # ======================================================================
        # CATEGORY 5: Multi-Task Commits (Ambiguous or cross-domain changes)
        # ======================================================================
        BenchmarkTestCase(
            id="MULTI-001",
            category="multi_task",
            description="Commit touches both Auth JWT validation AND PostgreSQL schema",
            commit_message="feat: add user auth JWT validator and create users table migration",
            author_name="David K",
            author_email="david@team.com",
            branch="main",
            files={
                "backend/auth/jwt_flow.py": """
def decode_token(tok): return {'sub': 'user-1'}
""",
                "backend/db/alembic/001_create_users.sql": """
CREATE TABLE users (id UUID PRIMARY KEY, email TEXT UNIQUE);
"""
            },
            expected_task_id="TASK-AUTH-01",  # Matches primary author affinity / first candidate
            expected_status="IN_REVIEW",
            expected_action="FLAG_FOR_REVIEW",  # Multi-task domain overlap should flag for review or assign partial
            is_task_completing=False
        ),
        BenchmarkTestCase(
            id="MULTI-002",
            category="multi_task",
            description="Commit touches Stripe webhook handler AND Redis blacklist cache",
            commit_message="feat: link billing payment failure to redis session blacklist",
            author_name="Sarah PM",
            author_email="sarah@team.com",
            branch="main",
            files={
                "backend/billing/webhook_action.py": """
def on_failed_billing(customer_id, redis_client):
    redis_client.set(f"lockout:{customer_id}", "true")
"""
            },
            expected_task_id="TASK-BILL-04",
            expected_status="IN_REVIEW",
            expected_action="FLAG_FOR_REVIEW",
            is_task_completing=False
        ),

        # ======================================================================
        # CATEGORY 6: Empty / Whitespace-Only Diffs
        # ======================================================================
        BenchmarkTestCase(
            id="EMPTY-001",
            category="empty_diff",
            description="Commit with empty diff (no changes)",
            commit_message="chore: empty test commit",
            author_name="David K",
            author_email="david@team.com",
            branch="main",
            files={},
            expected_task_id=None,
            expected_status="NO_CHANGE",
            expected_action="IGNORE",
            is_task_completing=False
        ),
        BenchmarkTestCase(
            id="EMPTY-002",
            category="empty_diff",
            description="Whitespace / comment only edit",
            commit_message="chore: format whitespace in readme",
            author_name="Ali Khan",
            author_email="ali@team.com",
            branch="main",
            files={
                "README.md": "\n\n   \n"
            },
            expected_task_id=None,
            expected_status="NO_CHANGE",
            expected_action="IGNORE",
            is_task_completing=False
        ),

        # ======================================================================
        # CATEGORY 7: Merge Commits & Branch Awareness
        # ======================================================================
        BenchmarkTestCase(
            id="MERGE-001",
            category="merge_commit",
            description="Merge PR #12 from feat/auth into main with complete JWT logic",
            commit_message="Merge pull request #12 from feat/auth-service\n\nImplements JWT token generator and validator",
            author_name="David K",
            author_email="david@team.com",
            branch="main",
            files={
                "backend/auth/service.py": """
import jwt
def generate_access_token(uid): return jwt.encode({'sub': uid}, 'secret')
def verify_access_token(t): return jwt.decode(t, 'secret', algorithms=['HS256'])
"""
            },
            expected_task_id="TASK-AUTH-01",
            expected_status="DONE",
            expected_action="AUTO_APPLY",
            is_task_completing=True
        ),
        BenchmarkTestCase(
            id="MERGE-002",
            category="merge_commit",
            description="Merge branch 'feat/stripe' into main with invoice webhook handler",
            commit_message="Merge branch 'feat/stripe' into main",
            author_name="Sarah PM",
            author_email="sarah@team.com",
            branch="main",
            files={
                "backend/billing/stripe_service.py": """
def process_invoice(inv_id): return f"Processed {inv_id}"
"""
            },
            expected_task_id="TASK-BILL-04",
            expected_status="DONE",
            expected_action="AUTO_APPLY",
            is_task_completing=True
        ),
        BenchmarkTestCase(
            id="BRANCH-001",
            category="feature_complete",
            description="Complete feature implemented on non-default feature branch (feat/auth)",
            commit_message="feat(auth): complete token validator on feature branch",
            author_name="David K",
            author_email="david@team.com",
            branch="feat/auth",  # Feature branch: should transition to IN_REVIEW instead of DONE!
            files={
                "backend/auth/token_validator.py": """
import jwt
def validate_token_complete(t): return jwt.decode(t, 'key', algorithms=['HS256'])
"""
            },
            expected_task_id="TASK-AUTH-01",
            expected_status="IN_REVIEW",  # Target: IN_REVIEW until merged to main!
            expected_action="AUTO_APPLY",
            is_task_completing=True
        )
    ]

