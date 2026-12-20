/** The board's three columns (backend app/core/task_status.py). */
export type TaskStatus = 'TO_DO' | 'IN_REVIEW' | 'DONE';
export type TaskPriority = 'LOW' | 'MEDIUM' | 'HIGH' | 'CRITICAL';
// Same list as backend/app/core/roles.py.
export type UserRole = 'PM' | 'FRONTEND' | 'BACKEND' | 'FULLSTACK' | 'DEVOPS' | 'QA' | 'DESIGN';
export type ProjectArchetype = 'FINTECH' | 'SAAS' | 'MOBILE' | 'API' | 'CUSTOM';

export interface ProjectSettings {
  auto_transition_threshold?: number;
  review_flag_threshold?: number;
  author_affinity_boost?: number;
  auto_transition_enabled?: boolean;
  tracked_branches?: string[];
  observer_mode?: 'hook' | 'poll' | 'watch' | 'both';
  archetype?: ProjectArchetype;
  [key: string]: any;
}

export interface Project {
  id: string;
  name: string;
  description?: string;
  archetype: ProjectArchetype;
  repo_id?: string | null;
  default_branch: string;
  settings?: ProjectSettings;
  repo_name?: string | null;
  repo_path?: string | null;
  tasks_count?: number;
  tasks_done_count?: number;
  tasks_in_progress_count?: number;
  /** The creator; can't be removed from the PM/PO team. */
  owner_id?: string | null;
  owner_name?: string | null;
  /** The signed-in user's authority in this project. */
  access?: ProjectAccess | null;
  my_open_tasks?: number;
  created_at: string;
  updated_at: string;
}

export type ProjectAccess = 'OWNER' | 'MANAGER' | 'MEMBER';
/**
 * Whether the signed-in user may change things in this project (its owner, or a member of its PM/PO team).
 * Fails closed: no project, or no access level from the server, means read-only. The server enforces the same
 * rule on every request (backend api/authz.py); this only keeps the screen from offering what it would refuse.
 */
export const canManage = (p?: { access?: ProjectAccess | null } | null): boolean =>
  p?.access === 'OWNER' || p?.access === 'MANAGER';

/** Manages at least one project: the project hub's workspace-wide lists (already filtered by the server). */
export const managesAnyProject = (projects: { access?: ProjectAccess | null }[]): boolean => projects.some(canManage);

export interface RepoAuthor {
  name: string;
  email: string;
}

export interface RepoValidationResult {
  state?: 'OK' | 'EMPTY' | 'NOT_A_REPO' | 'NOT_FOUND' | 'CLONE_FAILED' | 'REMOTE_UNREACHABLE' | 'AUTH_REQUIRED'
    | 'LOCAL_PATHS_DISABLED' | 'GIT_ERROR';
  valid: boolean;
  is_remote: boolean;
  resolved_path?: string;
  name?: string;
  default_branch?: string;
  branches?: string[];
  commit_count?: number;
  authors?: RepoAuthor[];
  detected_stack?: string[];
  message?: string;
  /** The URL without the token it contained (https://<token>@host/...): keep the token in its own field. */
  clean_url?: string | null;
}

export interface SystemReadiness {
  ready: boolean;
  git_installed: boolean;
  git_version?: string | null;
  ollama_connected: boolean;
  chat_model: string;
  chat_model_present: boolean;
  embed_model: string;
  embed_model_present: boolean;
  installed_models: string[];
  database_revision: string;
  issues: string[];
}

export interface OnboardingRosterMember {
  name: string;
  email: string;
  role: string;
  git_alias?: string | null;
  /** Other commit emails grouped as this same person. */
  extra_emails?: string[];
  allocation_pct: number;
}

export interface OnboardingTaskItem {
  title: string;
  description?: string;
  priority: TaskPriority;
  target_role?: string;
  assigned_to_email?: string;
  /** Explainability receipt for the suggested assignee; cleared when the PM reassigns manually. */
  assignment_receipt?: string;
  acceptance_criteria: string[];
}

export interface OnboardingDraft {
  id: string;
  current_step: number;
  data: Record<string, any>;
  created_at: string;
  updated_at: string;
}

export interface OnboardingLaunchRequest {
  draft_id?: string;
  basics: {
    name: string;
    description?: string;
    archetype: ProjectArchetype;
  };
  codebase?: {
    path_or_url: string;
    is_remote: boolean;
    tracked_branches: string[];
    init_if_missing: boolean;
    install_hook: boolean;
    history_baseline?: 'NONE' | 'LAST_20' | 'LAST_50';
    /** Read-only token for a private repository: sent at launch only, never saved in the draft. */
    access_token?: string;
  };
  roster: OnboardingRosterMember[];
  backlog: OnboardingTaskItem[];
  automation?: {
    preset: 'MANUAL' | 'CONSERVATIVE' | 'BALANCED' | 'AUTONOMOUS';
    trust_level?: 'SHADOW' | 'ASSISTED' | 'AUTONOMOUS';
    overrides?: Record<string, any>;
    cloud_documents_allowed?: boolean;
    cloud_commits_allowed?: boolean;
  };
}

export interface OnboardingLaunchResponse {
  project_id: string;
  name: string;
  warnings: string[];
  job_ids: string[];
  message: string;
}

export interface DirectoryItem {
  name: string;
  path: string;
  is_git_repo: boolean;
}

export interface QuickAccessItem {
  name: string;
  path: string;
}

export interface FileSystemBrowseResult {
  current_path: string;
  parent_path?: string | null;
  quick_access: QuickAccessItem[];
  drives: string[];
  directories: DirectoryItem[];
}

export interface Repository {
  id: string;
  name: string;
  local_path: string;
  default_branch: string;
  last_processed_sha?: string;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface User {
  id: string;
  name: string;
  email: string;
  role: UserRole;
  git_usernames: string[];
  is_active: boolean;
  company_name?: string | null;
  onboarding_completed?: boolean;
  /** Set once the person has connected their GitHub account. */
  github_login?: string | null;
  github_avatar?: string | null;
  identities?: GitIdentityInfo[];
  created_at: string;
}

export interface GitIdentityInfo {
  id: string;
  identity_type: 'EMAIL' | 'USERNAME' | 'NAME';
  identity_value: string;
  source?: 'GITHUB_VERIFIED' | 'USER_CLAIMED' | 'PM_MAPPED' | 'AUTO' | string;
}

export interface AuthResponse {
  access_token: string;
  token_type: string;
  user: User;
}

export interface LoginRequest {
  email: string;
  password: string;
  /** Cloudflare Turnstile token, when the server asks for the human check. */
  turnstile_token?: string;
}

export interface SignupRequest {
  email: string;
  password: string;
  name?: string;
  /** Cloudflare Turnstile response token (required when the server has Turnstile on). */
  turnstile_token?: string;
}

export interface SocialMockRequest {
  provider: 'google' | 'apple' | 'github';
  mock_email?: string;
  mock_name?: string;
}

export interface OnboardingRequest {
  name?: string;
  company_name?: string;
  role?: string;
}

export interface Task {
  id: string;
  /** Human key such as "PAY-12" (mention it in commits/branches to link work explicitly). */
  key?: string | null;
  project_id?: string | null;
  repo_id: string;
  title: string;
  description?: string;
  acceptance_criteria: string[];
  status: TaskStatus;
  assigned_to?: string;
  priority: TaskPriority;
  sort_order: number;
  blocked_by?: string[];
  blocks?: string[];
  phase_id?: string | null;
  feature_id?: string | null;
  estimate_days?: number | null;
  steps?: string[];
  planned_start?: string | null;
  planned_end?: string | null;
  created_at: string;
  updated_at: string;
}

export interface AuditTrailEvidence {
  stage1_vector_score?: number;
  stage2_judge_score?: number;
  touched_files?: string[];
  matched_criteria?: string[];
  diff_summary?: string;
  action?: string;
  reverted_from?: string;
  [key: string]: any;
}

export interface AuditTrailItem {
  reconciliation_id: string;
  decision_id?: string | null;
  commit_sha: string;
  commit_message?: string;
  commit_author?: string;
  previous_status: TaskStatus;
  new_status: TaskStatus;
  confidence_score: number;
  stage1_score?: number;
  reasoning: string;
  is_auto_applied: boolean;
  is_approved?: boolean | null;
  evidence?: AuditTrailEvidence;
  timestamp: string;
}

export interface CriterionEvidence {
  index: number;
  criterion: string;
  state: 'ADDRESSED' | 'PARTIAL' | 'NO_EVIDENCE';
  evidence: Array<{ commit_sha: string; verdict: string; file?: string | null; hunk_header?: string | null; decision_id?: string | null; discounted: boolean }>;
}

export interface TaskDetail extends Task {
  audit_trail: AuditTrailItem[];
  /** Per-criterion evidence accumulated across commits (improve02 §8.3). */
  criteria_evidence?: CriterionEvidence[];
}

export interface Commit {
  sha: string;
  repo_id: string;
  author_name: string;
  author_email: string;
  message: string;
  branch: string;
  committed_at: string;
  diff_summary?: string;
  technical_tags: string[];
  scope?: string;
  progress_indicator?: string;
  processing_status: 'PENDING' | 'PROCESSED' | 'FAILED';
  error_message?: string;
  processed_at?: string;
}

export interface Reconciliation {
  id: string;
  task_id: string;
  commit_sha: string;
  previous_status: TaskStatus;
  new_status: TaskStatus;
  confidence_score: number;
  stage1_score?: number;
  reasoning: string;
  is_auto_applied: boolean;
  is_approved?: boolean | null;
  reviewed_by?: string;
  review_comment?: string;
  evidence?: AuditTrailEvidence;
  /** Explainability record behind this reconciliation (open with the Why panel). */
  decision_id?: string | null;
  created_at: string;
  reviewed_at?: string;
  task_title?: string;
  commit_message?: string;
  commit_author?: string;
}

export interface TaskRiskItem {
  task_id: string;
  task_title: string;
  status: TaskStatus;
  priority: TaskPriority;
  assigned_to?: string | null;
  assignee_name?: string;
  risk_level: 'AMBER' | 'RED';
  signal: 'STALE_TASK' | 'ORPHANED_BLOCKER' | 'UNSTARTED_CRITICAL' | 'DEEP_DEPENDENCY' | 'GHOST_DEVELOPER';
  badge: string;
  details: string;
}

export interface ProjectPulse {
  project_id?: string | null;
  project_name: string;
  total_tasks: number;
  done_tasks: number;
  in_progress_tasks: number;
  in_review_tasks: number;
  to_do_tasks: number;
  completion_percentage: number;
  weekly_transitions: {
    auto_applied_done: number;
    pm_approved_done: number;
    reviews_flagged: number;
    total_events: number;
  };
  risks: TaskRiskItem[];
  standup_summary: string;
  /** Fact-built sentences, each citing its sources (improve02 §9.1). */
  summary_sentences?: Array<{ text: string; sources: DecisionSource[] }>;
  summary_method?: string;
  dependency_radar?: Array<{
    decision_id: string;
    signal: 'STALLED_BLOCKER' | 'BLOCKER_REOPENED' | 'WORKAROUND';
    summary: string;
    task_id: string;
    task_key?: string | null;
    blocker_id: string;
    blocker_key?: string | null;
    sources: DecisionSource[];
  }>;
  updated_at: string;
}

export interface SystemHealth {
  status: string;
  database: string;
  /** The AI serving this server: a cloud provider (hosted) or local Ollama (laptop). */
  ai?: {
    mode: 'cloud' | 'local';
    provider: string;
    model: string | null;
    connected: boolean;
    /** True on a cloud-only server: new projects get cloud AI unless the PM turns it off. */
    cloud_by_default?: boolean;
  };
  ollama: {
    connected: boolean;
    enabled?: boolean;
    base_url: string | null;
    chat_model: string | null;
    embed_model: string | null;
  };
}

export interface PRDTaskProposal {
  temp_id: string;
  title: string;
  description?: string;
  priority: TaskPriority;
  target_role: UserRole;
  assigned_to?: string;
  assigned_user_name?: string;
  /** Why this assignee was suggested (factor breakdown + alternatives). */
  assignment_receipt?: string;
  assignment_score?: number;
  acceptance_criteria: string[];
  is_selected: boolean;
  module?: string;
}

export interface PRDParseResponse {
  project_name: string;
  project_summary: string;
  detected_modules: string[];
  tasks: PRDTaskProposal[];
}

export interface PRDCommitTaskItem {
  title: string;
  description?: string;
  priority: TaskPriority;
  assigned_to?: string;
  acceptance_criteria: string[];
  status?: TaskStatus;
  project_id?: string;
}

export interface PRDCommitResponse {
  created_tasks_count: number;
  task_ids: string[];
  message: string;
}

export interface Job {
  id: string;
  job_type: string;
  project_id?: string | null;
  dedupe_key?: string | null;
  status: 'QUEUED' | 'RUNNING' | 'SUCCEEDED' | 'FAILED' | 'CANCELLED' | 'PAUSED';
  progress: number;
  progress_message?: string | null;
  result?: string | null;
  error?: string | null;
  attempts: number;
  created_at: string;
  started_at?: string | null;
  finished_at?: string | null;
}

export interface ActivityLogEntry {
  event_id: number;
  project_id?: string | null;
  event_type: string;
  entity_type: string;
  entity_id: string;
  actor: string;
  data: Record<string, any>;
  created_at: string;
}


// ---------------------------------------------------------------------------
// Explainability (improve02 §4.1)
// ---------------------------------------------------------------------------
export type TrustLevel = 'SHADOW' | 'ASSISTED' | 'AUTONOMOUS';
export type DecisionStatus = 'PROPOSED' | 'APPLIED' | 'ACCEPTED' | 'EDITED' | 'REJECTED' | 'UNDONE' | 'SUPERSEDED';
export type DecisionEngine = 'LLM' | 'HEURISTIC' | 'DETERMINISTIC' | 'HYBRID';

/** One scored factor. `value === null` means "not available" and must be shown as such. */
export interface DecisionSignal {
  name: string;
  value: number | null;
  weight?: number | null;
  contribution?: number | null;
  display?: string | null;
  explanation: string;
}

export interface DecisionSource {
  type: 'doc' | 'diff' | 'task' | 'commit' | 'member' | 'requirement' | string;
  id?: string;
  label?: string;
  file?: string;
  commit_sha?: string;
  hunk_header?: string;
  excerpt?: string;
  lines?: number[];
  quote?: string;
  page?: number;
  section_id?: string;
  document_id?: string;
  verification?: 'VERIFIED' | 'VERIFIED_FUZZY' | 'UNVERIFIED';
}

export interface AIDecision {
  id: string;
  project_id?: string | null;
  draft_id?: string | null;
  kind: string;
  subject_type?: string | null;
  subject_id?: string | null;
  subject_label?: string | null;
  inputs: Record<string, any>;
  sources: DecisionSource[];
  signals: DecisionSignal[];
  output: Record<string, any>;
  alternatives: Array<Record<string, any>>;
  confidence?: number | null;
  confidence_method?: string | null;
  calibration?: { bucket?: string; agreement_rate?: number; sample_size?: number } | null;
  engine?: DecisionEngine | null;
  provider?: string | null;
  model?: string | null;
  prompt_id?: string | null;
  prompt_version?: string | null;
  data_egress: boolean;
  status: DecisionStatus;
  human_actor?: string | null;
  human_note?: string | null;
  created_at?: string;
  resolved_at?: string | null;
  reconciliation_id?: string | null;
}

export type DecisionAction = 'ACCEPT' | 'EDIT' | 'REJECT' | 'UNDO';


// ---------------------------------------------------------------------------
// Ingestion & two-pass understanding (improve02 §5, §6)
// ---------------------------------------------------------------------------
export interface WorkScope { project_id?: string; draft_id?: string }

export interface DocumentSummary {
  id: string;
  filename?: string | null;
  source_kind: 'UPLOAD' | 'PASTE';
  detected_label?: string | null;
  status: 'RECEIVED' | 'REJECTED' | 'PROCESSING' | 'NEEDS_CONFIRMATION' | 'ACCEPTED' | 'FAILED';
  classification?: 'REQUIREMENTS' | 'PARTIAL' | 'NOT_A_SPEC' | 'UNKNOWN' | null;
  category?: string | null;
  use_as?: 'REQUIREMENTS' | 'CONTEXT';
  rejection_code?: string | null;
  rejection_message?: string | null;
  stats: Record<string, any>;
  coverage: { sections_total: number; sections_used: number; sections_skipped: string[] };
  injection_flags: Array<{ section_ordinal: number; pattern: string; excerpt: string }>;
  decision_id?: string | null;
  job_id?: string | null;
  duplicate?: boolean;
}

export interface DocumentSectionView {
  id: string;
  ordinal: number;
  heading?: string | null;
  page_start?: number | null;
  role: 'REQUIREMENTS' | 'CONTEXT' | 'NON_REQUIREMENT';
  included: boolean;
  char_count: number;
  text: string;
}

export interface DocumentReport extends DocumentSummary { sections: DocumentSectionView[] }

export interface IngestionRejection { code: string; message: string; actions: string[]; document_id?: string }

export interface RequirementItem {
  id: string;
  key: string;
  statement: string;
  kind: string;
  priority_hint: string;
  module?: string | null;
  status: 'PROPOSED' | 'CONFIRMED' | 'REJECTED' | 'MERGED';
  merged_into_id?: string | null;
  document_id?: string | null;
  section_id?: string | null;
  quote?: string | null;
  verification: 'VERIFIED' | 'VERIFIED_FUZZY' | 'UNVERIFIED';
  matched_span?: string | null;
  source_role: 'REQUIREMENTS' | 'CONTEXT';
  extra_citations: Array<Record<string, any>>;
  decision_id?: string | null;
}

export interface OpenQuestionItem {
  id: string;
  text: string;
  why_it_matters?: string | null;
  severity: 'BLOCKING' | 'IMPORTANT' | 'MINOR';
  status: 'OPEN' | 'ANSWERED' | 'DISMISSED';
  answer?: string | null;
  decision_id?: string | null;
}

export interface TaskProposalItem {
  id: string;
  title: string;
  description?: string | null;
  module?: string | null;
  requirement_keys: string[];
  acceptance_criteria: string[];
  skill_tags: string[];
  expected_paths: string[];
  size: 'S' | 'M' | 'L';
  priority: TaskPriority;
  target_role: string;
  depends_on: string[];
  split_rationale?: string | null;
  issues: string[];
  pm_added: boolean;
  source: string;
  assignee_ref?: string | null;
  assignee_name?: string | null;
  assignment_decision_id?: string | null;
  decision_id?: string | null;
  status: 'PROPOSED' | 'REJECTED' | 'COMMITTED';
}

export interface CoverageReport {
  confirmed_requirements: number;
  covered: number;
  percent: number | null;
  uncovered: Array<{ id: string; key: string; statement: string }>;
  untraced_proposals: Array<{ id: string; title: string }>;
  blocking_questions_open: number;
  ready_to_commit: boolean;
}

// ----------------------------------------------------------------------------- planning v2
export interface PlanBriefPart { name: string; description: string; section_ids?: string[] }
export interface PlanTimelinePhaseFact {
  name: string; goal: string; duration_weeks?: number | null; duration_days?: number | null;
  start_date?: string | null; end_date?: string | null; deliverables: string[]; quote: string;
}
export interface PlanBrief {
  product_name: string;
  summary: string;
  audience: string[];
  platforms: string[];
  components: PlanBriefPart[];
  capabilities: PlanBriefPart[];
  constraints: string[];
  out_of_scope: string[];
  timeline: {
    start_date?: string | null; deadline?: string | null; total_duration_weeks?: number | null;
    total_duration_days?: number | null; phases: PlanTimelinePhaseFact[]; quote: string;
  };
  open_questions: string[];
  /** Questions the PM answered on the Understand step; later steps plan with these answers. */
  answered_questions?: Array<{ question: string; answer: string }>;
}
export interface PlanEngine { engine?: string; provider?: string; model?: string | null; local?: boolean; small_model?: boolean }
export interface ScheduleWarning {
  kind: 'PHASE_OVERLOAD' | 'PAST_DEADLINE';
  phase_id?: string; phase?: string; overflow_days: number; effort_days?: number; capacity_days?: number; message: string;
  /** CAPACITY: not enough person-days. SEQUENCING: enough people, but dependencies or roles stop tasks running in parallel. */
  cause?: 'CAPACITY' | 'SEQUENCING';
}
export interface PlanSchedule {
  scheduled_at?: string; start?: string; finish?: string | null; deadline?: string | null; fits?: boolean;
  warnings?: ScheduleWarning[];
  phases?: Array<{ id: string; name: string; start: string; end: string; duration_days: number; effort_days: number; needed_days: number; overflow_days: number }>;
  tasks?: number;
}
export interface ProjectPlanInfo {
  id: string;
  project_id?: string | null;
  draft_id?: string | null;
  brief: PlanBrief | Record<string, never>;
  brief_status: 'EMPTY' | 'PROPOSED' | 'CONFIRMED';
  brief_engine: PlanEngine;
  start_date: string | null;
  deadline: string | null;
  working_days: string;
  hours_per_day: number;
  holidays: string[];
  timeline_source: 'NONE' | 'DOCUMENT' | 'PM';
  timeline_confirmed: boolean;
  cloud_allowed: boolean;
  features_engine: PlanEngine;
  coverage_notes: Array<{ section_id: string; heading: string; document?: string }>;
  /** Board tasks that came from this plan, and when the first were added (null while nothing is on the board). */
  tasks_on_board?: number;
  added_to_board_at?: string | null;
  schedule: PlanSchedule;
}
export interface PlanPhaseItem {
  id: string; ordinal: number; name: string; goal?: string | null; duration_days?: number | null;
  start_date?: string | null; end_date?: string | null; fixed_dates: boolean;
  source?: { quote?: string; deliverables?: string[] };
}
export interface PlanFeatureItem {
  id: string; key: string; name: string; description?: string | null; user_value?: string | null;
  phase_id?: string | null; priority: 'MUST' | 'SHOULD' | 'COULD'; quality_notes: string[];
  sources: Array<{ section_id: string; heading?: string; page?: number | null; quote?: string; verification?: string }>;
  depends_on: string[]; status: 'PROPOSED' | 'REMOVED'; task_status: 'NONE' | 'READY' | 'FAILED';
  task_error?: string | null; ordinal: number; task_count: number; effort_days: number;
}
export interface PlanSnapshot {
  plan: ProjectPlanInfo | null;
  phases: PlanPhaseItem[];
  features: PlanFeatureItem[];
  active_jobs?: { understand: string | null; features: string | null; tasks: string | null };
}
export interface PhaseAdvice {
  available_days: number;
  buffer_days: number;
  proposed_new_phases: boolean;
  advice: string;
  engine: PlanEngine;
  phases: Array<{ name: string; goal: string; duration_days: number; reason: string }>;
}
export interface PlanHistoryItem {
  id: number;
  type: 'plan_understood' | 'plan_questions_answered' | 'plan_timeline_confirmed' | 'plan_features_generated'
    | 'plan_tasks_generated' | 'plan_committed' | string;
  at: string | null;
  data: Record<string, any>;
}
export interface AnswerQuestionsResult {
  plan: ProjectPlanInfo;
  changed: string[];
  engine: PlanEngine;
  note: string | null;
}
export interface PlanReadiness {
  has_plan: boolean; ready: boolean; reasons: string[]; features: number; tasks: number;
  features_without_tasks?: Array<{ id: string; key: string; name: string }>;
  fits?: boolean | null; finish?: string | null; deadline?: string | null;
}
export interface PlanTaskItem extends TaskProposalItem {
  feature_id: string | null;
  phase_id: string | null;
  estimate_days: number | null;
  steps: string[];
  planned_start: string | null;
  planned_end: string | null;
  /** The board card this planned task became (once added to the board). */
  task_id?: string | null;
}

// ----------------------------------------------------------------------------- teams, invites, notifications
export type TeamRole = 'PM' | 'BACKEND' | 'FRONTEND' | 'FULLSTACK' | 'DEVOPS' | 'QA' | 'DESIGN';
export interface TeamMemberInfo { user_id: string; name: string; email: string; is_owner: boolean; joined_at?: string }
export interface TeamInfo { id: string; name: string; role: TeamRole; members: TeamMemberInfo[] }
export interface InvitationInfo {
  id: string; project_id: string; project_name?: string; team_id: string; team_name: string;
  invitee_id: string | null; invitee_name: string; invitee_email: string;
  /** Invited by email and hasn't signed up yet. */
  awaiting_signup?: boolean;
  status: 'PENDING' | 'ACCEPTED' | 'REJECTED' | 'CANCELLED';
  message?: string | null; preferred_team_id?: string | null; preferred_team_name?: string | null;
  response_note?: string | null; created_at: string; responded_at?: string | null;
}
export interface ProjectTeams {
  project_id: string; owner_id?: string | null; access: ProjectAccess | null;
  teams: TeamInfo[]; invitations: InvitationInfo[];
}
export interface PersonResult { id: string; name: string; email: string }
/** Someone you already work with, and their roles in the projects you share with them. */
export interface KnownPerson extends PersonResult {
  usual_role: string;
  projects: Array<{ project_id: string; project_name: string; roles: string[] }>;
}
export interface NotificationItem {
  id: string;
  kind: 'INVITE' | 'INVITE_ACCEPTED' | 'INVITE_REJECTED' | 'REVIEW_NEEDED' | 'TASK_ASSIGNED' | 'TASKS_ASSIGNED' |
    'TASKS_DUE' | 'REMOVED_FROM_TEAM' | string;
  title: string;
  body?: string | null;
  project_id?: string | null;
  data: {
    invitation_id?: string; invitation_status?: string; team_name?: string; project_name?: string;
    teams?: Array<{ id: string; name: string; role: TeamRole }>; task_id?: string; tab?: string;
    preferred_team_name?: string | null; [key: string]: unknown;
  };
  read: boolean;
  resolved: boolean;
  created_at: string;
}
export interface MyTaskItem {
  id: string; key?: string | null; title: string; status: TaskStatus; priority: TaskPriority;
  project_id: string; project_name: string; phase_name?: string | null; feature_name?: string | null;
  estimate_days?: number | null; planned_start?: string | null; planned_end?: string | null;
}
export interface MyProgress {
  project: { id: string; name: string };
  access: ProjectAccess | null;
  overall: { total: number; done: number; percent: number; late: number };
  finish?: string | null;
  deadline?: string | null;
  phases: Array<{ id: string; name: string; start?: string | null; end?: string | null; current: boolean;
    total: number; done: number; percent: number; late: number }>;
  mine: { total: number; done: number; percent: number; late: number; today: number; this_week: number;
    next: Array<{ id: string; title: string; planned_end: string; status: TaskStatus }> };
}

// ----------------------------------------------------------------------------- commit authors
export interface AuthSuggestion { user_id: string; name: string; email: string }
export interface ContributorRow {
  key: string;
  name: string;
  emails: string[];
  other_names: string[];
  commits: number;
  last_commit_at: string;
  is_bot: boolean;
  github_login?: string | null;
  user: { id: string; name: string; email: string } | null;
  how: 'github' | 'email' | 'name' | 'none';
  already_member: boolean;
  invite_pending: boolean;
  ignored: boolean;
  suggestions: AuthSuggestion[];
  note?: string;
}
export interface ContributorsResponse { has_repository: boolean; contributors: ContributorRow[] }
export interface UnmappedAuthor {
  email: string; name: string; commits: number; last_commit_at?: string | null; is_bot: boolean;
  github_login?: string | null; suggestions: AuthSuggestion[];
}
export interface GithubLookup {
  status: 'found' | 'not_found' | 'unavailable' | 'connected';
  email: string;
  account: { login: string; name?: string | null; avatar_url?: string | null; html_url?: string | null } | null;
  detail?: string;
}

export interface AuthProviders {
  github: boolean;
  mock: boolean;
  /** Cloudflare Turnstile site key when the server checks sign-ups for bots. */
  turnstile_site_key?: string | null;
  /** New accounts confirm their email with a one-time code. */
  email_verification?: boolean;
  /** An online server: repositories are connected by URL only. */
  hosted?: boolean;
  /** GitHub / Google sign-in through Supabase Auth, as switched on in the Supabase project. */
  supabase?: { github: boolean; google: boolean };
}

/** Sign-up (or sign-in) that must first confirm the email with the code that was sent. */
export interface VerificationPending {
  verification_required: true;
  email: string;
  code_sent: boolean;
  message: string;
}
