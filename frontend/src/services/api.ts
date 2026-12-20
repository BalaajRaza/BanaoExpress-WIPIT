import {
  Project,
  Repository,
  User,
  Task,
  TaskDetail,
  TaskStatus,
  Commit,
  Reconciliation,
  SystemHealth,
  PRDParseResponse,
  PRDCommitTaskItem,
  PRDCommitResponse,
  ProjectPulse,
  TaskRiskItem,
  Job,
  ActivityLogEntry,
  SystemReadiness,
  OnboardingDraft,
  OnboardingLaunchRequest,
  OnboardingLaunchResponse,
  AIDecision,
  DecisionAction,
  WorkScope,
  PlanSnapshot,
  PlanReadiness,
  PlanTaskItem,
  PlanFeatureItem,
  PlanPhaseItem,
  PlanSchedule,
  ProjectPlanInfo,
  ProjectTeams,
  InvitationInfo,
  PersonResult,
  NotificationItem,
  MyTaskItem,
  MyProgress,
  TeamRole,
  AuthProviders,
  GithubLookup,
  VerificationPending,
  ContributorsResponse,
  UnmappedAuthor,
  GitIdentityInfo,
  DocumentSummary,
  DocumentReport,
  RequirementItem,
  OpenQuestionItem,
  TaskProposalItem,
  CoverageReport,
  AuthResponse,
  LoginRequest,
  SignupRequest,
  SocialMockRequest,
  OnboardingRequest
} from '../types';
import { session } from './session';

/**
 * Where the API lives. Locally the Vite dev server proxies `/api` to :8765, so the relative default works.
 * The hosted web app is built with VITE_API_URL=https://api.wipit.dev/api/v1 (no trailing slash).
 */
export const API_BASE = (import.meta.env.VITE_API_URL || '/api/v1').replace(/\/+$/, '');

/** Which model reads documents for a scope (from /understanding/status). */
export interface DocumentAIStatus {
  cloud_provider: { name: string; model: string | null } | null;
  local_provider: { name: string; model: string | null } | null;
  cloud_documents_allowed: boolean;
}

let sessionToken: string | null = null;
let sessionPromise: Promise<string | null> | null = null;

export async function getSessionToken(): Promise<string | null> {
  if (sessionToken) return sessionToken;
  if (sessionPromise) return sessionPromise;

  sessionPromise = (async () => {
    try {
      const res = await fetch(`${API_BASE}/session`);
      if (res.ok) {
        const data = await res.json();
        sessionToken = data.token;
        return sessionToken;
      }
    } catch {
      // Fallback if session endpoint is not available or blocked
    } finally {
      sessionPromise = null;
    }
    return null;
  })();

  return sessionPromise;
}

/**
 * Forget the cached installation token so the next request fetches the current one from /session. The server's token
 * can change under an open tab (a restart or redeploy of a hosted server, or a secret rotation).
 */
export function resetSessionToken(): void {
  sessionToken = null;
}

/** The server's reply when the installation token (not the sign-in) is missing or out of date. */
const INSTALL_TOKEN_INVALID = 'INSTALL_TOKEN_INVALID';

/** Error thrown for non-2xx responses; keeps the HTTP status and structured `detail` (e.g. {state: 'NOT_A_REPO'}). */
/** Fired (on window) when the server refuses the signed-in session. App.tsx listens and returns to sign-in. */
export const SESSION_ENDED_EVENT = 'wipit:session-ended';

export class ApiError extends Error {
  status: number;
  detail: any;
  constructor(message: string, status: number, detail?: any) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.detail = detail;
  }
}

async function request<T>(endpoint: string, options: RequestInit = {}, retried = false): Promise<T> {
  const url = `${API_BASE}${endpoint}`;
  const isFormData = typeof FormData !== 'undefined' && options.body instanceof FormData;
  const token = await getSessionToken();
  const authToken = session.token();
  const headers = {
    ...(isFormData ? {} : { 'Content-Type': 'application/json' }),
    ...(token ? { 'X-WIPIT-Token': token } : {}),
    ...(authToken ? { 'Authorization': `Bearer ${authToken}` } : {}),
    ...(options.headers || {}),
  };

  const response = await fetch(url, { ...options, headers });
  if (!response.ok) {
    const errorText = await response.text();
    let message = errorText;
    let errorDetail: any = undefined;
    let errorCode: string | undefined;
    try {
      const parsed = JSON.parse(errorText);
      errorDetail = parsed.detail;
      if (typeof parsed.code === 'string') errorCode = parsed.code;
      if (typeof parsed.detail === 'string') {
        message = parsed.detail;
      } else if (Array.isArray(parsed.detail)) {
        message = parsed.detail
          .map((item: any) => item.msg || (item.loc ? `${item.loc.join('.')}: ${item.msg}` : JSON.stringify(item)))
          .join(', ');
      } else if (parsed.detail && typeof parsed.detail === 'object') {
        message = parsed.detail.message || JSON.stringify(parsed.detail);
      } else if (typeof parsed.message === 'string') {
        message = parsed.message;
      }
    } catch {
      // Keep raw message
    }
    // The installation token changed under this tab (the server restarted or was redeployed): fetch the current one
    // and try once more. This is not an ended sign-in, so the person stays signed in. The request was refused before
    // it reached any route, so repeating it can't apply a change twice.
    if (response.status === 401 && errorCode === INSTALL_TOKEN_INVALID) {
      // Several requests can fail together on the same old token; only the first clears it, so the others reuse the
      // fresh one instead of fetching /session again.
      if (sessionToken === token) resetSessionToken();
      if (!retried) return request<T>(endpoint, options, true);
      throw new ApiError(message || `HTTP ${response.status}`, response.status, errorDetail);
    }
    // A signed-in request refused with 401 means the session ended (tokens last 7 days, and a tab can stay open
    // longer): clear it and tell the app, which returns to sign-in. Sign-in attempts themselves are not sessions.
    if (response.status === 401 && authToken && !endpoint.startsWith('/auth/login') && !endpoint.startsWith('/auth/register')) {
      session.clear();
      window.dispatchEvent(new CustomEvent(SESSION_ENDED_EVENT));
    }
    throw new ApiError(message || `HTTP ${response.status}`, response.status, errorDetail);
  }

  if (response.status === 204) {
    return {} as T;
  }

  return response.json();
}

/**
 * Poll a background job until it finishes and return its parsed `result`.
 * Rejects with the job's error message if it fails, or after `timeoutMs`.
 */
function scopeQuery(scope: WorkScope): string {
  const q = new URLSearchParams();
  if (scope.project_id) q.append('project_id', scope.project_id);
  if (scope.draft_id) q.append('draft_id', scope.draft_id);
  return q.toString();
}

export async function waitForJobResult<T>(
  jobId: string,
  onProgress?: (job: Job) => void,
  { intervalMs = 1000, timeoutMs = 10 * 60 * 1000 }: { intervalMs?: number; timeoutMs?: number } = {}
): Promise<T> {
  const started = Date.now();
  for (;;) {
    const job = await request<Job>(`/jobs/${jobId}`);
    onProgress?.(job);
    if (job.status === 'SUCCEEDED') {
      const raw = job.result;
      return (typeof raw === 'string' ? JSON.parse(raw) : raw) as T;
    }
    if (job.status === 'CANCELLED' || job.status === 'PAUSED') {
      throw new Error('PAUSED');
    }
    if (job.status === 'FAILED') {
      throw new Error(job.error || 'Background job failed.');
    }
    if (Date.now() - started > timeoutMs) {
      throw new Error('Timed out waiting for the background job to finish.');
    }
    await new Promise((resolve) => setTimeout(resolve, intervalMs));
  }
}

export const api = {
  // Health
  getHealth: () => request<SystemHealth>('/health'),

  // Projects (Multi-Project Workspaces)
  getProjects: () => request<Project[]>('/projects'),
  getProject: (id: string) => request<Project>(`/projects/${id}`),
  scaffoldProject: (data: { archetype: string; intent: string; project_name?: string }) =>
    request<PRDParseResponse>('/projects/scaffold', {
      method: 'POST',
      body: JSON.stringify(data)
    }),
  createProject: (data: {
    name: string;
    description?: string;
    archetype?: string;
    repo_id?: string | null;
    default_branch?: string;
    settings?: Record<string, any>;
  }) => request<Project>('/projects', { method: 'POST', body: JSON.stringify(data) }),
  updateProject: (id: string, data: Partial<Project>) =>
    request<Project>(`/projects/${id}`, { method: 'PUT', body: JSON.stringify(data) }),
  deleteProject: (id: string) => request<void>(`/projects/${id}`, { method: 'DELETE' }),
  getProjectSettings: (id: string) => request<any>(`/projects/${id}/settings`),
  updateProjectSettings: (id: string, data: Record<string, any>) =>
    request<any>(`/projects/${id}/settings`, { method: 'PUT', body: JSON.stringify(data) }),
  getProjectPulse: (projectId: string) => request<ProjectPulse>(`/projects/${projectId}/pulse`),
  getProjectRisks: (projectId: string) => request<TaskRiskItem[]>(`/projects/${projectId}/risks`),

  // Repositories
  getRepositories: () => request<Repository[]>('/repositories'),
  validateRepoPath: (pathOrUrl: string, accessToken?: string) =>
    request<import('../types').RepoValidationResult>('/repositories/validate', {
      method: 'POST',
      body: JSON.stringify({ path_or_url: pathOrUrl, access_token: accessToken || undefined })
    }),
  browseFileSystem: (path?: string) =>
    request<import('../types').FileSystemBrowseResult>(`/repositories/fs${path ? `?path=${encodeURIComponent(path)}` : ''}`),
  browseNativeFolder: () =>
    request<{ selected_path?: string | null }>('/repositories/browse-native', { method: 'POST' }),
  createRepository: (data: { name?: string; local_path?: string; default_branch?: string; remote_url?: string; init_if_missing?: boolean }) =>
    request<Repository>('/repositories', { method: 'POST', body: JSON.stringify(data) }),
  deleteRepository: (id: string) => request<void>(`/repositories/${id}`, { method: 'DELETE' }),
  installHook: (repoId: string) =>
    request<{ status: string; message: string; hook_path: string }>(`/repositories/${repoId}/init-hook`, {
      method: 'POST'
    }),
  scanRepository: (repoId: string) =>
    request<{ status: string; message: string }>(`/repositories/${repoId}/scan`, { method: 'POST' }),

  // Users
  getUsers: () => request<User[]>('/users'),
  createUser: (data: { name: string; email: string; role: string; git_usernames?: string[] }) =>
    request<User>('/users', { method: 'POST', body: JSON.stringify(data) }),
  createUsersBatch: (users: Array<{ name: string; email: string; role: string; git_usernames?: string[] }>) =>
    request<User[]>('/users/batch', { method: 'POST', body: JSON.stringify(users) }),
  deleteUser: (id: string) => request<void>(`/users/${id}`, { method: 'DELETE' }),
  // The server expects { identity_type, identity_value }; callers keep passing { identity, identity_type }.
  addUserIdentity: (userId: string, data: { identity: string; identity_type?: string }) =>
    request<any>(`/users/${userId}/identities`, {
      method: 'POST',
      body: JSON.stringify({ identity_type: data.identity_type || 'USERNAME', identity_value: data.identity }),
    }),
  getProjectMembers: (projectId: string) =>
    request<any[]>(`/projects/${projectId}/members`),
  addProjectMember: (projectId: string, data: { user_id?: string; email?: string; name?: string; project_role?: string; allocation_pct?: number }) =>
    request<any>(`/projects/${projectId}/members`, { method: 'POST', body: JSON.stringify(data) }),

  // User Profile Enrichment & Skills (Phase 4)
  getUserProfile: (userId: string) => request<any>(`/users/${userId}/profile`),
  updateUserProfile: (userId: string, data: any) =>
    request<any>(`/users/${userId}/profile`, { method: 'PUT', body: JSON.stringify(data) }),
  addUserSkill: (userId: string, data: any) =>
    request<any>(`/users/${userId}/skills`, { method: 'POST', body: JSON.stringify(data) }),
  deleteUserSkill: (userId: string, skillId: string) =>
    request<void>(`/users/${userId}/skills/${skillId}`, { method: 'DELETE' }),
  confirmUserSkill: (userId: string, skillId: string) =>
    request<any>(`/users/${userId}/skills/${skillId}/confirm`, { method: 'POST' }),
  addUserDomain: (userId: string, domain: string) =>
    request<any>(`/users/${userId}/domains`, { method: 'POST', body: JSON.stringify({ domain }) }),
  deleteUserDomain: (userId: string, domain: string) =>
    request<void>(`/users/${userId}/domains/${encodeURIComponent(domain)}`, { method: 'DELETE' }),

  // Project Workload & Expertise Inference (Phase 4)
  getProjectWorkload: (projectId: string) => request<any>(`/projects/${projectId}/workload`),
  triggerInferExpertise: (projectId: string) =>
    request<any>(`/projects/${projectId}/infer-expertise`, { method: 'POST' }),

  // Tasks
  getTasks: (params?: { repo_id?: string; project_id?: string; status?: TaskStatus; assigned_to?: string }) => {
    const query = new URLSearchParams();
    if (params?.repo_id) query.append('repo_id', params.repo_id);
    if (params?.project_id) query.append('project_id', params.project_id);
    if (params?.status) query.append('status', params.status);
    if (params?.assigned_to) query.append('assigned_to', params.assigned_to);
    const qs = query.toString();
    return request<Task[]>(`/tasks${qs ? `?${qs}` : ''}`);
  },
  getTaskDetail: (id: string) => request<TaskDetail>(`/tasks/${id}`),
  createTask: (data: {
    repo_id: string;
    project_id?: string | null;
    title: string;
    description?: string;
    acceptance_criteria?: string[];
    priority?: string;
    assigned_to?: string;
  }) => request<Task>('/tasks', { method: 'POST', body: JSON.stringify(data) }),
  updateTask: (id: string, data: Partial<Task>) =>
    request<Task>(`/tasks/${id}`, { method: 'PUT', body: JSON.stringify(data) }),
  updateTaskStatus: (id: string, status: TaskStatus, reason: string = 'Manual drag-and-drop') =>
    request<Task>(`/tasks/${id}/status`, {
      method: 'PATCH',
      body: JSON.stringify({ status, reason })
    }),
  undoTaskTransition: (id: string) =>
    request<{ status: string; task_id: string; reverted_to: TaskStatus }>(`/tasks/${id}/undo`, {
      method: 'POST'
    }),
  deleteTask: (id: string) => request<void>(`/tasks/${id}`, { method: 'DELETE' }),

  // Commits
  getCommits: (repoId?: string) => {
    const qs = repoId ? `?repo_id=${encodeURIComponent(repoId)}` : '';
    return request<Commit[]>(`/commits${qs}`);
  },
  getCommitDetail: (sha: string) => request<any>(`/commits/${sha}`),

  // Reconciliations & Reviews
  getReconciliations: (params?: { taskId?: string; projectId?: string }) => {
    const query = new URLSearchParams();
    if (params?.taskId) query.append('task_id', params.taskId);
    if (params?.projectId) query.append('project_id', params.projectId);
    const qs = query.toString();
    return request<Reconciliation[]>(`/reconciliations${qs ? `?${qs}` : ''}`);
  },
  getPendingReviews: (projectId?: string) => {
    const qs = projectId ? `?project_id=${encodeURIComponent(projectId)}` : '';
    return request<Reconciliation[]>(`/reconciliations/pending${qs}`);
  },
  reviewReconciliation: (
    id: string,
    action: 'APPROVE' | 'REJECT' | 'OVERRIDE',
    data?: { comment?: string; new_task_id?: string }
  ) =>
    request<Reconciliation>(`/reconciliations/${id}/review`, {
      method: 'POST',
      body: JSON.stringify({ action, ...data })
    }),
  undoReconciliation: (id: string) =>
    request<{ status: string; task_id: string; reverted_to: TaskStatus }>(`/reconciliations/${id}/undo`, {
      method: 'POST'
    }),

  // PRD & Spec Ingestion Pipeline
  // Parsing runs as a background PARSE_PRD job (202 + job_id); we wait for its result so callers
  // keep a simple Promise<PRDParseResponse> while long documents never hit an HTTP timeout.
  parsePRD: async (repoId: string, formData: FormData, onProgress?: (job: Job) => void) => {
    const accepted = await request<{ job_id: string }>(`/repositories/${repoId}/prd/parse?mode=async`, {
      method: 'POST',
      body: formData,
    });
    return waitForJobResult<PRDParseResponse>(accepted.job_id, onProgress);
  },
  commitPRDTasks: (repoId: string, data: { repo_id: string; project_id?: string; tasks: PRDCommitTaskItem[] }) =>
    request<PRDCommitResponse>(`/repositories/${repoId}/prd/commit`, {
      method: 'POST',
      body: JSON.stringify(data),
    }),

  // AI Decisions (explainability records, improve02 §4.1)
  getDecisions: (params: { project_id?: string; draft_id?: string; kind?: string[]; status?: string[]; subject_id?: string; limit?: number } = {}) => {
    const query = new URLSearchParams();
    if (params.project_id) query.append('project_id', params.project_id);
    if (params.draft_id) query.append('draft_id', params.draft_id);
    (params.kind || []).forEach((k) => query.append('kind', k));
    (params.status || []).forEach((st) => query.append('status', st));
    if (params.subject_id) query.append('subject_id', params.subject_id);
    if (params.limit) query.append('limit', String(params.limit));
    const qs = query.toString();
    return request<AIDecision[]>(`/decisions${qs ? `?${qs}` : ''}`);
  },
  getDecision: (id: string) => request<AIDecision>(`/decisions/${id}`),
  /** Egress audit (improve02 §4.1.3): decisions whose content was sent to a cloud provider. */
  getEgressLog: (projectId: string) => request<AIDecision[]>(`/decisions?project_id=${projectId}&data_egress=true&limit=10`),
  resolveDecision: (id: string, body: { action: DecisionAction; note?: string; edited_output?: Record<string, any> }) =>
    request<AIDecision>(`/decisions/${id}/resolve`, { method: 'POST', body: JSON.stringify(body) }),

  // AI providers (improve02 §4.2): status only, never keys
  getAIProviders: () => request<Array<{ name: string; type: string; is_local: boolean; model?: string | null; configured: boolean; available: boolean; used_for: string[] }>>('/ai/providers'),
  testAIProvider: (name: string) => request<{ name: string; ok: boolean; error?: string; latency_ms?: number }>(`/ai/providers/${name}/test`, { method: 'POST' }),

  // Documents (improve02 §5): deterministic guardrails return 422 {code, message, actions}
  uploadDocument: (scope: WorkScope, input: { file?: File; text?: string }) => {
    const form = new FormData();
    if (scope.project_id) form.append('project_id', scope.project_id);
    if (scope.draft_id) form.append('draft_id', scope.draft_id);
    if (input.file) form.append('file', input.file);
    if (input.text) form.append('text', input.text);
    return request<DocumentSummary>('/documents', { method: 'POST', body: form });
  },
  listDocuments: (scope: WorkScope) => request<DocumentSummary[]>(`/documents?${scopeQuery(scope)}`),
  getDocument: (id: string) => request<DocumentReport>(`/documents/${id}`),
  setDocumentSection: (docId: string, sectionId: string, included: boolean) =>
    request<{ id: string; included: boolean }>(`/documents/${docId}/sections/${sectionId}`, { method: 'PATCH', body: JSON.stringify({ included }) }),
  confirmDocument: (id: string, useAs: 'REQUIREMENTS' | 'CONTEXT') =>
    request<DocumentSummary>(`/documents/${id}/confirm`, { method: 'POST', body: JSON.stringify({ use_as: useAs }) }),
  deleteDocument: (id: string) => request<void>(`/documents/${id}`, { method: 'DELETE' }),

  // GitHub sign-in, contributors, commit authors
  getAuthProviders: () => request<AuthProviders>('/auth/providers'),
  /** The public contact form; the message is emailed to the team and replies go to `email`. */
  sendContact: (body: { name: string; email: string; company?: string; message: string; turnstile_token?: string | null }) =>
    request<{ status: string }>('/contact', { method: 'POST', body: JSON.stringify(body) }),
  /** Is there a GitHub account that uses the email you signed in with? A suggestion; connecting still needs GitHub sign-in. */
  githubLookup: () => request<GithubLookup>('/auth/github/lookup'),
  githubStart: (redirectUri: string, connect: boolean) =>
    request<{ url: string; state: string }>('/auth/github/start', { method: 'POST', body: JSON.stringify({ redirect_uri: redirectUri, connect }) }),
  githubCallback: (body: { code: string; state: string; redirect_uri: string }) =>
    request<AuthResponse & { created: boolean; summary: { login?: string; emails_added?: string[]; emails_taken?: string[]; commits_credited?: number } }>(
      '/auth/github/callback', { method: 'POST', body: JSON.stringify(body) }),
  supabaseStart: (body: { provider: 'github' | 'google'; redirect_uri: string; code_challenge: string; connect: boolean }) =>
    request<{ url: string }>('/auth/supabase/start', { method: 'POST', body: JSON.stringify(body) }),
  supabaseCallback: (body: { provider: 'github' | 'google'; code: string; code_verifier: string; redirect_uri: string; connect: boolean }) =>
    request<AuthResponse & { created: boolean; summary: { login?: string; email?: string; commits_credited?: number } }>(
      '/auth/supabase/callback', { method: 'POST', body: JSON.stringify(body) }),
  githubLinkWithPassword: (linkToken: string, password: string) =>
    request<AuthResponse & { created: boolean; summary: { login?: string; commits_credited?: number } }>(
      '/auth/github/link', { method: 'POST', body: JSON.stringify({ link_token: linkToken, password }) }),
  githubDisconnect: () => request<void>('/auth/github', { method: 'DELETE' }),
  getContributorsOfFolder: (localPath: string) =>
    request<ContributorsResponse>('/repositories/contributors', { method: 'POST', body: JSON.stringify({ local_path: localPath }) }),
  getContributors: (projectId: string) => request<ContributorsResponse>(`/projects/${projectId}/contributors`),
  inviteMany: (projectId: string, items: Array<{ user_id?: string; email?: string; team_id: string }>, message?: string) =>
    request<{ sent: number; results: Array<{ user_id?: string; email?: string; ok: boolean; error?: string; emailed?: boolean; email_error?: string | null }> }>(
      `/projects/${projectId}/invitations/bulk`, { method: 'POST', body: JSON.stringify({ items, message }) }),
  getUnmappedAuthors: (projectId: string) => request<UnmappedAuthor[]>(`/projects/${projectId}/unmapped-authors`),
  mapAuthor: (projectId: string, email: string, userId: string) =>
    request<{ mapped: boolean; commits_credited: number }>(`/projects/${projectId}/unmapped-authors/map`,
      { method: 'POST', body: JSON.stringify({ email, user_id: userId }) }),
  ignoreAuthor: (projectId: string, email: string) =>
    request<{ ignored: boolean }>(`/projects/${projectId}/unmapped-authors/ignore`, { method: 'POST', body: JSON.stringify({ email }) }),
  getMyIdentities: (userId: string) => request<GitIdentityInfo[]>(`/users/${userId}/identities`),
  claimEmail: (userId: string, email: string) =>
    request<GitIdentityInfo>(`/users/${userId}/identities`, { method: 'POST', body: JSON.stringify({ identity_type: 'EMAIL', identity_value: email }) }),
  removeIdentity: (userId: string, identityId: string) => request<void>(`/users/${userId}/identities/${identityId}`, { method: 'DELETE' }),

  // Teams, invitations, notifications, my work
  getTeams: (projectId: string) => request<ProjectTeams>(`/projects/${projectId}/teams`),
  createTeam: (projectId: string, role: TeamRole, name?: string) =>
    request<ProjectTeams>(`/projects/${projectId}/teams`, { method: 'POST', body: JSON.stringify({ role, name }) }),
  renameTeam: (teamId: string, name: string) =>
    request<{ id: string; name: string }>(`/teams/${teamId}`, { method: 'PATCH', body: JSON.stringify({ name }) }),
  deleteTeam: (teamId: string) => request<void>(`/teams/${teamId}`, { method: 'DELETE' }),
  removeTeamMember: (teamId: string, userId: string) => request<void>(`/teams/${teamId}/members/${userId}`, { method: 'DELETE' }),
  searchPeople: (q: string) => request<PersonResult[]>(`/people/search?q=${encodeURIComponent(q)}`),
  getKnownPeople: () => request<import('../types').KnownPerson[]>('/people/known'),
  /** Invite someone with an account (user_id) or anyone by email (email). */
  invite: (projectId: string, body: { user_id?: string; email?: string; team_id: string; message?: string }) =>
    request<InvitationInfo & { emailed?: boolean; email_error?: string | null }>(`/projects/${projectId}/invitations`, { method: 'POST', body: JSON.stringify(body) }),
  cancelInvite: (projectId: string, invitationId: string) =>
    request<InvitationInfo>(`/projects/${projectId}/invitations/${invitationId}`, { method: 'DELETE' }),
  acceptInvite: (invitationId: string, note?: string) =>
    request<InvitationInfo>(`/invitations/${invitationId}/accept`, { method: 'POST', body: JSON.stringify({ note }) }),
  rejectInvite: (invitationId: string, body: { preferred_team_id?: string | null; note?: string }) =>
    request<InvitationInfo>(`/invitations/${invitationId}/reject`, { method: 'POST', body: JSON.stringify(body) }),
  getNotifications: () => request<{ unread: number; items: NotificationItem[] }>('/notifications'),
  /** One-time ticket for opening the live-updates stream (the sign-in token never goes in a URL). */
  getStreamTicket: () => request<{ ticket: string; expires_in: number }>('/events/ticket', { method: 'POST' }),
  getUnreadCount: () => request<{ unread: number }>('/notifications/unread-count'),
  markNotificationRead: (id: string) => request<{ updated: number }>(`/notifications/${id}/read`, { method: 'POST' }),
  markAllNotificationsRead: () => request<{ updated: number }>('/notifications/read-all', { method: 'POST' }),
  getMyTasks: () => request<{ projects: Array<{ id: string; name: string; key?: string }>; tasks: MyTaskItem[] }>('/me/tasks'),
  getMyProgress: (projectId: string) => request<MyProgress>(`/projects/${projectId}/my-progress`),

  // Planning v2: understand -> timeline -> phases & features -> tasks -> schedule
  getPlan: (scope: WorkScope) => request<PlanSnapshot>(`/planning?${scopeQuery(scope)}`),
  getPlanReadiness: (scope: WorkScope) => request<PlanReadiness>(`/planning/readiness?${scopeQuery(scope)}`),
  startUnderstand: (scope: WorkScope) =>
    request<{ job_id: string; status: string }>('/planning/understand', { method: 'POST', body: JSON.stringify(scope) }),
  pausePlan: (scope: WorkScope) =>
    request<{ status: string; cancelled_jobs: string[] }>('/planning/pause', { method: 'POST', body: JSON.stringify(scope) }),
  updateBrief: (scope: WorkScope, brief: Record<string, unknown>, confirm = false) =>
    request<ProjectPlanInfo>('/planning/brief', { method: 'PUT', body: JSON.stringify({ ...scope, brief, confirm }) }),
  setPlanCloud: (scope: WorkScope, allowed: boolean) =>
    request<ProjectPlanInfo>('/planning/cloud', { method: 'PUT', body: JSON.stringify({ ...scope, allowed }) }),
  updateTimeline: (scope: WorkScope, body: {
    start_date?: string | null; deadline?: string | null; working_days?: string; hours_per_day?: number;
    holidays?: string[]; phases?: Array<{ id?: string; name: string; goal?: string | null; duration_days?: number | null }>;
    confirm?: boolean;
  }) => request<PlanSnapshot>('/planning/timeline', { method: 'PUT', body: JSON.stringify({ ...scope, ...body }) }),
  updatePhase: (id: string, changes: { name?: string; goal?: string; duration_days?: number | null }) =>
    request<PlanPhaseItem>(`/planning/phases/${id}`, { method: 'PATCH', body: JSON.stringify(changes) }),
  startGenerateFeatures: (scope: WorkScope, guidance?: string) =>
    request<{ job_id: string; status: string }>('/planning/features/generate', { method: 'POST', body: JSON.stringify({ ...scope, guidance: guidance || undefined }) }),
  answerPlanQuestions: (scope: WorkScope, answers: Array<{ question: string; answer: string }>) =>
    request<import('../types').AnswerQuestionsResult>('/planning/brief/answers', { method: 'POST', body: JSON.stringify({ ...scope, answers }) }),
  getPhaseAdvice: (scope: WorkScope, availableDays: number, phases: Array<{ name: string; goal?: string | null }>) =>
    request<import('../types').PhaseAdvice>('/planning/phases/advice', { method: 'POST', body: JSON.stringify({ ...scope, available_days: availableDays, phases }) }),
  getPlanHistory: (scope: WorkScope) => request<import('../types').PlanHistoryItem[]>(`/planning/history?${scopeQuery(scope)}`),
  addFeature: (scope: WorkScope, body: { name: string; description?: string; phase_id?: string; priority?: string }) =>
    request<PlanFeatureItem>('/planning/features', { method: 'POST', body: JSON.stringify({ ...scope, ...body }) }),
  updateFeature: (id: string, changes: Partial<Pick<PlanFeatureItem, 'name' | 'description' | 'user_value' | 'priority' | 'quality_notes' | 'phase_id' | 'status'>>) =>
    request<PlanFeatureItem>(`/planning/features/${id}`, { method: 'PATCH', body: JSON.stringify(changes) }),
  startGenerateTasks: (scope: WorkScope, featureIds?: string[], guidance?: string) =>
    request<{ job_id: string; status: string }>('/planning/tasks/generate', { method: 'POST', body: JSON.stringify({ ...scope, feature_ids: featureIds, guidance: guidance || undefined }) }),
  listPlanTasks: (scope: WorkScope) => request<PlanTaskItem[]>(`/planning/tasks?${scopeQuery(scope)}`),
  addPlanTask: (scope: WorkScope, body: { feature_id: string; title: string; description?: string; estimate_days?: number }) =>
    request<PlanTaskItem>('/planning/tasks', { method: 'POST', body: JSON.stringify({ ...scope, ...body }) }),
  runSchedule: (scope: WorkScope) =>
    request<PlanSchedule>('/planning/schedule', { method: 'POST', body: JSON.stringify(scope) }),
  replanProject: (projectId: string) =>
    request<{ replanned: boolean; schedule: PlanSchedule | null }>('/planning/replan', { method: 'POST', body: JSON.stringify({ project_id: projectId }) }),
  commitPlan: (projectId: string) =>
    request<{ created_tasks: number; task_ids: string[] }>('/planning/commit', { method: 'POST', body: JSON.stringify({ project_id: projectId }) }),

  // Two-pass understanding (improve02 §6)
  getUnderstandingStatus: (scope: WorkScope) => request<{
    documents: number; documents_ready: number; requirements: number; confirmed_requirements: number; proposals: number;
    active_jobs: { extract: string | null; decompose: string | null };
    ai?: DocumentAIStatus;
  }>(`/understanding/status?${scopeQuery(scope)}`),
  /** Start (or re-attach to an already running) extraction; returns the job id. */
  startExtractRequirements: (scope: WorkScope) =>
    request<{ job_id: string; status: string }>('/requirements/extract', { method: 'POST', body: JSON.stringify(scope) }),
  /** People owners are suggested from (project members, or the onboarding roster). */
  getBacklogMembers: (scope: WorkScope) =>
    request<Array<{ ref: string; name: string; role: string }>>(`/backlog/members?${scopeQuery(scope)}`),
  /** Re-suggest owners after the team changed; planned tasks and owners a person chose are kept. */
  suggestOwners: (scope: WorkScope) =>
    request<{ updated: number; kept: number; unassigned: number; members: number }>(
      '/backlog/proposals/suggest-owners', { method: 'POST', body: JSON.stringify(scope) }),
  startDecompose: (scope: WorkScope, requirementKeys?: string[]) =>
    request<{ job_id: string; status: string }>('/backlog/decompose', { method: 'POST', body: JSON.stringify({ ...scope, requirement_keys: requirementKeys }) }),
  extractRequirements: async (scope: WorkScope, onProgress?: (job: Job) => void) => {
    const accepted = await request<{ job_id: string }>('/requirements/extract', { method: 'POST', body: JSON.stringify(scope) });
    return waitForJobResult<{ requirements: number; verified: number; verified_fuzzy: number; unverified: number; open_questions: number; engine: string }>(accepted.job_id, onProgress);
  },
  listRequirements: (scope: WorkScope) =>
    request<{ requirements: RequirementItem[]; verification_counts: Record<string, number> }>(`/requirements?${scopeQuery(scope)}`),
  updateRequirement: (id: string, changes: Partial<Pick<RequirementItem, 'status' | 'statement' | 'module' | 'kind' | 'priority_hint'>>) =>
    request<RequirementItem>(`/requirements/${id}`, { method: 'PATCH', body: JSON.stringify(changes) }),
  confirmVerifiedRequirements: (scope: WorkScope) =>
    request<{ confirmed: number }>('/requirements/confirm-verified', { method: 'POST', body: JSON.stringify(scope) }),
  unmergeRequirement: (id: string) => request<RequirementItem>(`/requirements/${id}/unmerge`, { method: 'POST' }),
  listOpenQuestions: (scope: WorkScope) => request<OpenQuestionItem[]>(`/open-questions?${scopeQuery(scope)}`),
  updateOpenQuestion: (id: string, status: 'OPEN' | 'ANSWERED' | 'DISMISSED', answer?: string) =>
    request<OpenQuestionItem>(`/open-questions/${id}`, { method: 'PATCH', body: JSON.stringify({ status, answer }) }),
  decomposeBacklog: async (scope: WorkScope, requirementKeys?: string[], onProgress?: (job: Job) => void) => {
    const accepted = await request<{ job_id: string }>('/backlog/decompose', { method: 'POST', body: JSON.stringify({ ...scope, requirement_keys: requirementKeys }) });
    return waitForJobResult<{ proposals: number; engine: string; coverage: CoverageReport }>(accepted.job_id, onProgress);
  },
  listProposals: (scope: WorkScope) => request<TaskProposalItem[]>(`/backlog/proposals?${scopeQuery(scope)}`),
  createProposal: (scope: WorkScope, body: { title: string; description?: string; acceptance_criteria?: string[]; requirement_keys?: string[]; priority?: string }) =>
    request<TaskProposalItem>('/backlog/proposals', { method: 'POST', body: JSON.stringify({ ...scope, ...body }) }),
  updateProposal: (id: string, changes: Record<string, any>) =>
    request<TaskProposalItem>(`/backlog/proposals/${id}`, { method: 'PATCH', body: JSON.stringify(changes) }),
  acceptAssignments: (scope: WorkScope) =>
    request<{ accepted: number }>('/backlog/proposals/accept-assignments', { method: 'POST', body: JSON.stringify(scope) }),
  getCoverage: (scope: WorkScope) => request<CoverageReport>(`/coverage?${scopeQuery(scope)}`),
  commitBacklog: (projectId: string) =>
    request<{ created_tasks: number; task_ids: string[] }>('/backlog/commit', { method: 'POST', body: JSON.stringify({ project_id: projectId }) }),

  // Calibration & trust (improve02 §4.3, §8.4); fetching also refreshes trust proposals
  getCalibration: (projectId: string) => request<{
    buckets: Array<{ bucket: string; lo: number; hi: number; resolved: number; agreed: number; agreement_rate: number | null; calibrated: boolean }>;
    min_sample: number;
    trust: { level: string; suggestion: 'UP' | 'DOWN' | null; evidence: Record<string, any> };
    trust_proposal_decision_id?: string | null;
  }>(`/projects/${projectId}/calibration/buckets`),

  // Background Jobs
  getJobs: (params?: { project_id?: string; status?: string }) => {
    const query = new URLSearchParams();
    if (params?.project_id) query.append('project_id', params.project_id);
    if (params?.status) query.append('status', params.status);
    const qs = query.toString();
    return request<Job[]>(`/jobs${qs ? `?${qs}` : ''}`);
  },
  getJob: (jobId: string) => request<Job>(`/jobs/${jobId}`),
  cancelJob: (jobId: string) =>
    request<Job>(`/jobs/${jobId}/cancel`, {
      method: 'POST',
    }),
  retryJob: (jobId: string) =>
    request<Job>(`/jobs/${jobId}/retry`, {
      method: 'POST',
    }),

  // Activity Log
  getActivity: (params?: { project_id?: string; before_event_id?: number }) => {
    const query = new URLSearchParams();
    if (params?.project_id) query.append('project_id', params.project_id);
    if (params?.before_event_id) query.append('before_event_id', String(params.before_event_id));
    const qs = query.toString();
    return request<ActivityLogEntry[]>(`/activity${qs ? `?${qs}` : ''}`);
  },

  // System Readiness
  getReadiness: () => request<SystemReadiness>('/system/readiness'),

  // Standalone PRD / Spec Ingestion (Pre-launch & Onboarding)
  parseStandalonePRD: async (formData: FormData, onProgress?: (job: Job) => void) => {
    const accepted = await request<{ job_id: string }>('/prd/parse?mode=async', {
      method: 'POST',
      body: formData,
    });
    return waitForJobResult<PRDParseResponse>(accepted.job_id, onProgress);
  },

  // Project Drafts & Transactional Onboarding
  getDrafts: () => request<OnboardingDraft[]>('/projects/drafts'),
  getDraft: (id: string) => request<OnboardingDraft>(`/projects/drafts/${id}`),
  createDraft: (data: { current_step?: number; data?: Record<string, any> }) =>
    request<OnboardingDraft>('/projects/drafts', {
      method: 'POST',
      body: JSON.stringify(data),
    }),
  updateDraft: (id: string, data: { current_step?: number; data?: Record<string, any> }) =>
    request<OnboardingDraft>(`/projects/drafts/${id}`, {
      method: 'PUT',
      body: JSON.stringify(data),
    }),
  deleteDraft: (id: string) => request<void>(`/projects/drafts/${id}`, { method: 'DELETE' }),
  launchOnboarding: (data: OnboardingLaunchRequest) =>
    request<OnboardingLaunchResponse>('/projects/onboard', {
      method: 'POST',
      body: JSON.stringify(data),
    }),

  // Authentication & Session
  login: (data: LoginRequest) =>
    request<AuthResponse>('/auth/login', {
      method: 'POST',
      body: JSON.stringify(data),
    }),
  /** 201 with a session, or 202 when the email must be confirmed with a code first. */
  signup: (data: SignupRequest) =>
    request<AuthResponse | VerificationPending>('/auth/signup', {
      method: 'POST',
      body: JSON.stringify(data),
    }),
  /** The password typed on this device becomes the account's password together with the code. */
  verifyEmail: (email: string, code: string, password: string) =>
    request<AuthResponse>('/auth/verify-email', { method: 'POST', body: JSON.stringify({ email, code, password }) }),
  resendCode: (email: string) =>
    request<{ sent: boolean; message: string }>('/auth/resend-code', { method: 'POST', body: JSON.stringify({ email }) }),
  socialLogin: (
    providerOrData: SocialMockRequest | ('google' | 'apple' | 'github'),
    mock_email?: string,
    mock_name?: string
  ) => {
    const payload: SocialMockRequest =
      typeof providerOrData === 'string'
        ? { provider: providerOrData, mock_email, mock_name }
        : providerOrData;
    return request<AuthResponse>('/auth/social-mock', {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },
  getMe: () => request<User>('/auth/me'),
  updateMe: (data: { name?: string; company_name?: string | null; role?: string }) =>
    request<User>('/auth/me', { method: 'PATCH', body: JSON.stringify(data) }),
  changePassword: (data: { current_password?: string; new_password: string }) =>
    request<void>('/auth/me/password', { method: 'POST', body: JSON.stringify(data) }),
  completeOnboarding: (data: OnboardingRequest) =>
    request<User>('/auth/onboarding', {
      method: 'POST',
      body: JSON.stringify(data),
    }),
};
