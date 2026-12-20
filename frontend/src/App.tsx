import React, { useState, useEffect, useCallback, useRef } from 'react';
import { 
  Project,
  Repository, 
  User, 
  Task, 
  TaskStatus, 
  Commit, 
  Reconciliation, 
  SystemHealth,
  canManage,
  managesAnyProject,
} from './types';
import { api, SESSION_ENDED_EVENT } from './services/api';
import { useSSE } from './hooks/useSSE';
import { Header } from './components/Layout/Header';
import { Sidebar, ActiveTab } from './components/Layout/Sidebar';
import { ProjectsLandingView } from './components/Views/ProjectsLandingView';
import { RequirementsView } from './components/Views/RequirementsView';
import { KanbanBoard } from './components/Board/KanbanBoard';
import { OverviewView } from './components/Views/OverviewView';
import { CreateTaskModal } from './components/Board/CreateTaskModal';
import { OnboardingWizard } from './components/Onboarding/OnboardingWizard';
import { ProjectSettingsModal } from './components/Project/ProjectSettingsModal';
import { CommandPalette } from './components/Navigation/CommandPalette';
import { TaskDrawer } from './components/TaskDetail/TaskDrawer';
import { ReviewQueue } from './components/HITL/ReviewQueue';
import { CommitsView } from './components/Views/CommitsView';
import { RepoView } from './components/Views/RepoView';
import { TeamsView } from './components/Views/TeamsView';
import { MyTasksView } from './components/Views/MyTasksView';
import { MyProgressView } from './components/Views/MyProgressView';
import { NotificationsBell } from './components/Layout/NotificationsBell';
import { CommitTrackingNudge } from './components/Layout/CommitTrackingNudge';
import { NotFoundPage } from './components/Site/StatusPages';
import { applyPageMeta } from './services/pageMeta';
import { CodeIntelligenceView } from './components/Views/CodeIntelligenceView';
import { ActivityFeedView } from './components/Views/ActivityFeedView';
import { ToastProvider, useToast } from './components/Common/Toast';
import { pendingGithub } from './services/githubAuth';
import { pendingSupabase, providerLabel } from './services/supabaseAuth';
import { AuthPage } from './components/Auth/AuthPage';
import { appOrigin, marketingOrigin } from './services/sites';
import { session } from './services/session';
import { LandingPage } from './components/Landing/LandingPage';
import { useSignedInPerson } from './components/Site/SiteAccountMenu';
import { PlanId, isPlanId, selectedPlan } from './services/plan';
import { Loader2 } from 'lucide-react';

/** Shows a one-off message from the GitHub round trip once the toast system is mounted. */
const Announce: React.FC<{ message: { text: string; type: 'success' | 'error' | 'info' } | null; onDone: () => void }> = ({ message, onDone }) => {
  const { showToast } = useToast();
  useEffect(() => {
    if (!message) return;
    showToast(message.text, message.type);
    onDone();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [message]);
  return null;
};

/**
 * Which top-level view to show lives in the URL hash, so Back/Forward and refresh work:
 *   #/            landing for visitors, the workspace for a signed-in user
 *   #/home        landing, also for a signed-in user
 *   #/signin      sign-in form (a signed-in user goes to the workspace)
 *   #/signup      sign-up form; ?plan=free|team|business|enterprise carries the pricing choice
 *   #/workspace   the workspace (a visitor is asked to sign in first). Inside it the hash says where you are, so
 *                 refresh, Back/Forward and a copied link all land on the same page:
 *                   #/workspace                                  your projects
 *                   #/workspace/my-tasks                         My tasks
 *                   #/workspace/projects/<project id>/<tab>      a project's tab (board, reviews, team...)
 *                   ...?task=<task id>                           with that task open
 *                 The sign-in itself never goes in the URL (URLs end up in logs and history): it stays in this
 *                 tab's sessionStorage (services/session.ts).
 * The hash never holds in-page section anchors; the landing page scrolls to its sections in code.
 * On the hosted pair of sites (services/sites.ts) the marketing site sends sign-in/sign-up/workspace to the app
 * site, and the app site shows sign-in instead of the landing page.
 */
interface HashRoute {
  view: string; section: string; parts: string[];
  plan: string | null; email: string | null; task: string | null; raw: string;
}
function readHash(): HashRoute {
  const raw = window.location.hash.replace(/^#\/?/, '');
  const [view, query = ''] = raw.split('?');
  const params = new URLSearchParams(query);
  const [section = '', ...parts] = view.split('/').map((p) => decodeURIComponent(p));
  return { view, section, parts, plan: params.get('plan'), email: params.get('email'), task: params.get('task'), raw };
}
const AUTH_VIEWS = ['signin', 'signup', 'workspace'];
/** Every top-level hash view; anything else (#/typo) shows the 404 page. */
const KNOWN_SECTIONS = ['', 'home', ...AUTH_VIEWS];

/** The workspace hash for a place in the app (see the route list above). */
function workspacePath(p: { projectId?: string | null; tab: ActiveTab; myTasks: boolean; taskId?: string | null }): string {
  let path = 'workspace';
  if (p.myTasks) path += '/my-tasks';
  else if (p.projectId) path += `/projects/${encodeURIComponent(p.projectId)}/${p.tab}`;
  if (p.taskId) path += `?task=${encodeURIComponent(p.taskId)}`;
  return path;
}
const ALL_TABS: ActiveTab[] = ['init', 'matrix', 'board', 'code', 'reviews', 'activity', 'analytics', 'repos', 'team',
  'overview', 'prd', 'commits', 'audit', 'my-progress'];
const MEMBER_TABS: ActiveTab[] = ['board', 'my-progress', 'team'];
const tabAllowed = (project: Project, tab: string): tab is ActiveTab =>
  (canManage(project) ? ALL_TABS : MEMBER_TABS).includes(tab as ActiveTab);
/** Leave the marketing site for the app site, keeping the path (#/signup?plan=team). */
const goToApp = (path: string) => window.location.assign(`${appOrigin}/#/${path}`);

// StrictMode runs the start-up check twice in development; announce the GitHub result only once.
let githubAnnounced = false;
let supabaseAnnounced = false;

export const App: React.FC = () => {
  // Navigation: Default to 'board' (Autonomous Workspace Kanban Board) when in a project
  const [activeTab, setActiveTab] = useState<ActiveTab>('board');

  // Multi-Project Workspaces: Starts at null for the GitHub-style Projects Hub
  const [projects, setProjects] = useState<Project[]>([]);
  const hubManager = managesAnyProject(projects);
  const [selectedProject, setSelectedProject] = useState<Project | null>(null);

  // Core Data
  const [repositories, setRepositories] = useState<Repository[]>([]);
  const [selectedRepo, setSelectedRepo] = useState<Repository | null>(null);
  const [tasks, setTasks] = useState<Task[]>([]);
  const [users, setUsers] = useState<User[]>([]);
  const [commits, setCommits] = useState<Commit[]>([]);
  const [reconciliations, setReconciliations] = useState<Reconciliation[]>([]);
  const [pendingReviews, setPendingReviews] = useState<Reconciliation[]>([]);
  const [health, setHealth] = useState<SystemHealth | null>(null);

  // Active Draft Plan for Story Matrix

  // Modals & Drawers
  const [selectedTaskId, setSelectedTaskId] = useState<string | null>(null);
  const [showCreateTask, setShowCreateTask] = useState(false);
  const [showCreateProject, setShowCreateProject] = useState(false);
  const [showProjectSettings, setShowProjectSettings] = useState(false);
  const [showCommandPalette, setShowCommandPalette] = useState(false);
  const [railOpen, setRailOpen] = useState(false);
  // Your tasks across every project (shown instead of the projects hub / a project).
  const [showMyTasks, setShowMyTasks] = useState(false);
  const [createInitialStatus, setCreateInitialStatus] = useState<TaskStatus | undefined>();
  const [isScanning, setIsScanning] = useState(false);
  const [loading, setLoading] = useState(true);

  // Auth State & Session Gates
  // The session is shared by wipit.dev and app.wipit.dev and ends when the browser closes (services/session.ts).
  const [authToken, setAuthToken] = useState<string | null>(() => session.token());
  const [currentUser, setCurrentUser] = useState<User | null>(() => session.user());
  const [authChecking, setAuthChecking] = useState<boolean>(true);
  // Who is signed in, as the landing page on wipit.dev sees it (services/session.ts).
  const [sitePerson, refreshSitePerson] = useSignedInPerson();
  const [announcement, setAnnouncement] = useState<{ text: string; type: 'success' | 'error' | 'info' } | null>(null);

  // Top-level view (landing / auth / workspace), read from the URL hash.
  const [route, setRoute] = useState<HashRoute>(readHash);
  useEffect(() => {
    const onHash = () => setRoute(readHash());
    window.addEventListener('hashchange', onHash);
    window.addEventListener('popstate', onHash);
    return () => {
      window.removeEventListener('hashchange', onHash);
      window.removeEventListener('popstate', onHash);
    };
  }, []);
  const navigate = useCallback((path: string, opts: { replace?: boolean } = {}) => {
    const next = `#/${path}`;
    if (window.location.hash !== next) {
      if (opts.replace) window.history.replaceState(window.history.state, '', next);
      else window.history.pushState(window.history.state, '', next);
    }
    setRoute(readHash());
    // The landing page scrolls the window; the workspace and the sign-in page start at the top.
    window.scrollTo(0, 0);
  }, []);
  // A plan picked on the pricing table travels in the hash; keep it for onboarding after sign-in.
  useEffect(() => {
    if (isPlanId(route.plan)) selectedPlan.set(route.plan);
  }, [route.plan]);
  const signUpWithPlan = (plan?: PlanId) => navigate(plan ? `signup?plan=${plan}` : 'signup');
  // Signed in already: the sign-in and sign-up links lead to the workspace instead.
  useEffect(() => {
    if (authToken && currentUser && (route.view === 'signin' || route.view === 'signup')) {
      navigate('workspace', { replace: true });
    }
  }, [authToken, currentUser, route.view, navigate]);

  // Verify auth session on startup
  useEffect(() => {
    let isMounted = true;
    // A GitHub / Google sign-in that came back unfinished (refused, or the email already has a password and the
    // sign-in page must ask for it to link the accounts) returns to the sign-in page, not the landing page. Someone
    // already signed in was connecting an account from the workspace, and stays there.
    const backToSignIn = () => {
      if (isMounted && !session.token()) navigate('signin', { replace: true });
    };
    const verifyAuth = async () => {
      // Coming back from GitHub: finish the sign-in / connection first.
      if (pendingGithub) {
        // Every run waits for the GitHub result (the session isn't saved until it's done); only one announces it.
        const announce = !githubAnnounced;
        githubAnnounced = true;
        try {
          const res = await pendingGithub;
          if (isMounted && announce) {
            const n = res.summary.commits_credited || 0;
            setAnnouncement({
              type: 'success',
              text: res.created ? `Welcome! Signed in as @${res.summary.login}.`
                : `Connected to GitHub as @${res.summary.login}.${n ? ` ${n} earlier commit${n === 1 ? ' was' : 's were'} credited to you.` : ''}`,
            });
          }
        } catch (err) {
          if (isMounted && announce) setAnnouncement({ type: 'error', text: err instanceof Error ? err.message : 'GitHub sign-in failed.' });
          backToSignIn();
        }
      }
      // Coming back from GitHub / Google through Supabase.
      if (pendingSupabase) {
        const announce = !supabaseAnnounced;
        supabaseAnnounced = true;
        try {
          const res = await pendingSupabase;
          if (isMounted && announce) {
            const label = providerLabel(res.provider);
            const who = res.summary.login ? `@${res.summary.login}` : res.summary.email || res.user.email;
            const n = res.summary.commits_credited || 0;
            setAnnouncement({
              type: 'success',
              text: res.connect ? `Connected ${label} (${who}).${n ? ` ${n} earlier commit${n === 1 ? ' was' : 's were'} credited to you.` : ''}`
                : res.created ? `Welcome! Signed up with ${label} as ${who}.` : `Signed in with ${label} as ${who}.`,
            });
          }
        } catch (err) {
          if (isMounted && announce) setAnnouncement({ type: 'error', text: err instanceof Error ? err.message : 'Sign-in failed.' });
          backToSignIn();
        }
      }
      const token = session.token();
      if (!token) {
        if (isMounted) {
          setAuthToken(null);
          setCurrentUser(null);
          setAuthChecking(false);
        }
        return;
      }

      try {
        const me = await api.getMe();
        if (isMounted) {
          setCurrentUser(me);
          setAuthToken(token);
          session.saveUser(me);
        }
      } catch (err) {
        console.warn('Session verification failed, resetting auth:', err);
        session.clear();
        if (isMounted) {
          setAuthToken(null);
          setCurrentUser(null);
        }
      } finally {
        if (isMounted) {
          setAuthChecking(false);
        }
      }
    };

    verifyAuth();
    return () => {
      isMounted = false;
    };
  }, []);

  const handleAuthSuccess = (user: User, token: string) => {
    setAuthToken(token);
    setCurrentUser(user);
    // A link into the workspace (#/workspace/projects/...) opened while signed out lands there after sign-in.
    if (readHash().section !== 'workspace') navigate('workspace', { replace: true });
    loadInitialData();
  };

  // The server refused the session (expired): back to sign-in, saying why.
  useEffect(() => {
    const onEnded = () => {
      if (!session.token() && !authToken) return;
      handleSignOutRef.current(true);
      setAnnouncement({ type: 'info', text: 'Your session ended. Please sign in again.' });
    };
    window.addEventListener(SESSION_ENDED_EVENT, onEnded);
    return () => window.removeEventListener(SESSION_ENDED_EVENT, onEnded);
  }, [authToken]);

  // `keepPlace`: the session ended (not the person's choice), so keep the link and return to it after sign-in.
  const handleSignOut = (keepPlace = false) => {
    session.clear();
    setAuthToken(null);
    setCurrentUser(null);
    setSelectedProject(null);
    setSelectedRepo(null);
    setActiveTab('board');
    setShowMyTasks(false);
    setSelectedTaskId(null);
    setProjects([]);
    setLoading(true);
    routeApplied.current = false;
    if (!keepPlace) navigate('');
  };
  const handleSignOutRef = useRef(handleSignOut);
  handleSignOutRef.current = handleSignOut;

  // Profile edits from the account menu. The signed-in user may also be a team member, so refresh the team list.
  const handleUserUpdated = (user: User) => {
    setCurrentUser(user);
    session.saveUser(user);
    setUsers((prev) => prev.map((u) => (u.id === user.id ? { ...u, ...user } : u)));
  };

  // Fetch initial repositories, projects, users, health, and reconciliations
  const loadInitialData = useCallback(async () => {
    try {
      const [projectsData, reposData, usersData, healthData, reconsData] = await Promise.all([
        api.getProjects().catch(() => []),
        api.getRepositories().catch(() => []),
        api.getUsers().catch(() => []),
        api.getHealth().catch(() => null),
        api.getReconciliations().catch(() => []),
      ]);

      setProjects(projectsData);
      setRepositories(reposData);
      setUsers(usersData);
      setHealth(healthData);
      setReconciliations(reconsData);

      // On startup, user sees the Projects Hub view (selectedProject remains null).
    } catch (err) {
      console.error('Failed to load initial data:', err);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    // The landing page on wipit.dev only needs to know who is signed in, not their projects.
    if (!authChecking && authToken && !appOrigin) {
      loadInitialData();
    }
  }, [authChecking, authToken, loadInitialData]);

  // One sign-in covers both sites and every tab (services/session.ts). When this tab comes back into view, catch up
  // with a sign-in or sign-out that happened elsewhere.
  useEffect(() => {
    const sync = () => {
      if (document.visibilityState === 'hidden') return;
      const token = session.token();
      if (authToken && !token) {
        handleSignOutRef.current();
      } else if (authToken && token && token !== authToken) {
        window.location.reload();   // a different account signed in elsewhere
      } else if (!authToken && token) {
        api.getMe().then((me) => {
          if (session.token() !== token) return;
          session.saveUser(me);
          setCurrentUser(me);
          setAuthToken(token);
          if (!appOrigin && AUTH_VIEWS.includes(readHash().section)) navigate('workspace', { replace: true });
        }).catch(() => { /* a refused token is cleared by the API client */ });
      }
    };
    window.addEventListener('focus', sync);
    document.addEventListener('visibilitychange', sync);
    return () => { window.removeEventListener('focus', sync); document.removeEventListener('visibilitychange', sync); };
  }, [authToken]);

  // Fetch tasks and commits when selected project or repo changes
  const loadProjectData = useCallback(async () => {
    try {
      const taskParams: { repo_id?: string; project_id?: string } = {};
      // Tasks belong to projects. A task planned from documents has no repo until a commit first
      // matches it, so filtering by repo would hide it. Only fall back to repo scope with no project.
      if (selectedProject) taskParams.project_id = selectedProject.id;
      else if (selectedRepo) taskParams.repo_id = selectedRepo.id;

      // Team members only read their own tasks; commits, matches and reviews are for the PM/PO team. With no
      // project open (the hub), the workspace-wide lists are for anyone who manages a project: the server only
      // returns the projects they manage.
      const manager = selectedProject ? canManage(selectedProject) : hubManager;
      const [tasksData, commitsData, reconsData, reviewsData] = await Promise.all([
        api.getTasks(taskParams),
        manager && selectedRepo ? api.getCommits(selectedRepo.id).catch(() => []) : Promise.resolve([]),
        manager ? api.getReconciliations({ projectId: selectedProject?.id }).catch(() => []) : Promise.resolve([]),
        manager ? api.getPendingReviews(selectedProject?.id).catch(() => []) : Promise.resolve([]),
      ]);

      setTasks(tasksData);
      setCommits(commitsData);
      setReconciliations(reconsData);
      setPendingReviews(reviewsData);
    } catch (err) {
      console.error('Failed to load workspace project data:', err);
    }
  }, [selectedProject, selectedRepo, hubManager]);

  useEffect(() => {
    if (authToken) loadProjectData();
  }, [loadProjectData, authToken]);

  // Real-time Server-Sent Events (SSE) listener
  useSSE({
    onTaskUpdated: (updatedTask) => {
      setTasks((prev) =>
        prev.map((t) => (t.id === updatedTask.id ? { ...t, ...updatedTask } : t))
      );
    },
    onTaskCreated: (newTask) => {
      // If task belongs to current project or current project is not set
      if (!selectedProject || !newTask.project_id || newTask.project_id === selectedProject.id) {
        setTasks((prev) => [newTask, ...prev]);
      }
    },
    onCommitProcessed: () => {
      loadProjectData();
    },
    onReconciliation: () => {
      loadProjectData();
    },
    onReviewNeeded: () => {
      api.getPendingReviews(selectedProject?.id).then(setPendingReviews).catch(console.error);
    }
  }, authToken);

  // Global Keyboard Shortcuts (Ctrl+K, Ctrl+N, Ctrl+Shift+P, Escape)
  useEffect(() => {
    const handleGlobalKeyDown = (e: KeyboardEvent) => {
      // Ignore if inside an input or textarea (except for Escape and Ctrl+K)
      const target = e.target as HTMLElement;
      const isInput = target && (target.tagName === 'INPUT' || target.tagName === 'TEXTAREA');

      // Command Palette: Ctrl+K or Cmd+K
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        setShowCommandPalette(prev => !prev);
        return;
      }

      // Create Task: Ctrl+N or Cmd+N
      if ((e.ctrlKey || e.metaKey) && !e.shiftKey && e.key.toLowerCase() === 'n') {
        if (!isInput) {
          e.preventDefault();
          setShowCreateTask(true);
          return;
        }
      }

      // Project Switcher / Settings: Ctrl+Shift+P
      if ((e.ctrlKey || e.metaKey) && e.shiftKey && e.key.toLowerCase() === 'p') {
        e.preventDefault();
        setShowProjectSettings(true);
        return;
      }

      // Escape: Close topmost modal
      if (e.key === 'Escape') {
        if (showCommandPalette) setShowCommandPalette(false);
        else if (showCreateTask) setShowCreateTask(false);
        else if (showCreateProject) setShowCreateProject(false);
        else if (showProjectSettings) setShowProjectSettings(false);
        else if (selectedTaskId) setSelectedTaskId(null);
      }
    };

    window.addEventListener('keydown', handleGlobalKeyDown);
    return () => window.removeEventListener('keydown', handleGlobalKeyDown);
  }, [showCommandPalette, showCreateTask, showCreateProject, showProjectSettings, selectedTaskId]);

  // Project workspace management handlers
  const handleSelectProject = (project: Project) => {
    setSelectedProject(project);
    localStorage.setItem('wipit_active_project_id', project.id);

    // If project has an associated repository, select it automatically
    if (project.repo_id) {
      const linked = repositories.find(r => r.id === project.repo_id);
      if (linked) setSelectedRepo(linked);
    }

    // Smart Hub Routing:
    // If project has tasks, go to 'board' (Autonomous Workspace Kanban)
    // If project has 0 tasks, go to 'init' (PRD Ingestion)
    setShowMyTasks(false);
    const taskCount = project.tasks_count ?? 0;
    if (!canManage(project)) {
      setActiveTab('board');
    } else if (taskCount > 0) {
      setActiveTab('board');
    } else {
      setActiveTab('init');
    }
  };

  // ---- The URL and the page stay in step -------------------------------------------------------------------
  // `routeApplied` turns true once the URL has been read after the project list loaded; until then the page's
  // state is only defaults, and writing it to the URL would throw away the link the user opened.
  const routeApplied = useRef(false);
  const refetchedFor = useRef<string | null>(null);
  const signedIn = Boolean(authToken && currentUser);

  // Page -> URL. Declared before URL -> page so that, when both run in one render, the URL is already current.
  useEffect(() => {
    if (!routeApplied.current || !signedIn || loading) return;
    const here = readHash();
    if (here.section !== 'workspace') return;
    const next = workspacePath({ projectId: selectedProject?.id, tab: activeTab, myTasks: showMyTasks, taskId: selectedTaskId });
    if (here.raw !== next) navigate(next);
  }, [selectedProject?.id, activeTab, showMyTasks, selectedTaskId, loading, signedIn, navigate]);

  // URL -> page: on load, after sign-in, and on Back/Forward or an edited/pasted link.
  useEffect(() => {
    if (!signedIn || loading) return;
    const r = readHash();  // read live: the effect above may just have moved it
    if (r.section !== 'workspace') return;
    const [area, projectId, tab] = r.parts;
    if (area === 'my-tasks') {
      if (selectedProject) setSelectedProject(null);
      if (!showMyTasks) setShowMyTasks(true);
    } else if (area === 'projects' && projectId) {
      const project = projects.find((p) => p.id === projectId);
      if (!project) {
        // The list may be stale or still empty (just signed in, or an invite was just accepted): ask once more.
        if (refetchedFor.current !== projectId) {
          refetchedFor.current = projectId;
          api.getProjects().then((list) => setProjects(list)).catch(() => setProjects((prev) => [...prev]));
          return;
        }
        // Not a project of yours (or it was deleted): go to the project list, and say why, instead of a blank page.
        // The server refuses its data anyway (api/authz.py); this keeps the screen honest about it.
        routeApplied.current = true;
        if (selectedTaskId) setSelectedTaskId(null);
        setAnnouncement({ type: 'error', text: "That project doesn't exist, or you don't have access to it." });
        navigate('workspace', { replace: true });
        return;
      }
      if (selectedProject?.id !== project.id) handleSelectProject(project);
      if (showMyTasks) setShowMyTasks(false);
      if (tab && tabAllowed(project, tab)) {
        setActiveTab(tab);  // always: handleSelectProject above may have queued its own default tab
      } else if (tab) {
        // A page this role can't open (a member editing the URL to /reviews, /code, /settings...): the board.
        setActiveTab('board');
        if (ALL_TABS.includes(tab as ActiveTab)) {
          setAnnouncement({ type: 'info', text: "That page is only for the project's PM/PO team. Showing the board." });
        }
      }
    } else {
      if (selectedProject) setSelectedProject(null);
      if (showMyTasks) setShowMyTasks(false);
    }
    if ((r.task || null) !== selectedTaskId) setSelectedTaskId(r.task || null);
    routeApplied.current = true;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [route, loading, projects, signedIn]);

  // My tasks remembers where it was opened from, for its Back button.
  const myTasksFrom = useRef<{ projectId: string; tab: ActiveTab } | null>(null);
  const openMyTasks = () => {
    myTasksFrom.current = selectedProject && !showMyTasks ? { projectId: selectedProject.id, tab: activeTab } : null;
    setSelectedProject(null);
    setSelectedTaskId(null);
    setShowMyTasks(true);
  };
  const leaveMyTasks = () => {
    const from = myTasksFrom.current;
    const project = from ? projects.find((p) => p.id === from.projectId) : undefined;
    setShowMyTasks(false);
    if (project && from) {
      handleSelectProject(project);
      setActiveTab(from.tab);
    } else {
      setSelectedProject(null);
    }
  };
  const myTasksBackLabel = (() => {
    const from = myTasksFrom.current;
    const project = from ? projects.find((p) => p.id === from.projectId) : undefined;
    return project ? `Back to ${project.name}` : 'Back to projects';
  })();

  // The project's repository, once both are loaded. Picking it inside the select/launch handlers used a repository
  // list fetched before the project existed (or before a reload finished), so a just-launched project showed
  // "No repo connected" and its commits never loaded.
  useEffect(() => {
    const repoId = selectedProject?.repo_id;
    if (!repoId || selectedRepo?.id === repoId) return;
    const linked = repositories.find((r) => r.id === repoId);
    if (linked) setSelectedRepo(linked);
  }, [selectedProject, repositories, selectedRepo]);

  const handleBackToProjects = useCallback(() => {
    setSelectedProject(null);
    setShowMyTasks(false);
    api.getProjects().then(setProjects).catch(console.error);
    api.getReconciliations().then(setReconciliations).catch(console.error);
  }, []);

  const handleProjectCreated = (newProject: Project) => {
    setProjects(prev => [...prev, newProject]);
    setSelectedProject(newProject);
    // A project launched with tasks opens on its board; one still without a scope opens on Requirements,
    // where the PRD is uploaded and turned into tasks.
    setActiveTab((newProject.tasks_count ?? 0) > 0 ? 'board' : 'prd');
    localStorage.setItem('wipit_active_project_id', newProject.id);

    loadInitialData();

    if (newProject.repo_id) {
      const linked = repositories.find(r => r.id === newProject.repo_id);
      if (linked) setSelectedRepo(linked);
    }
    setShowCreateProject(false);
  };

  const handleProjectUpdated = (updatedProject: Project) => {
    setProjects(prev => prev.map(p => p.id === updatedProject.id ? updatedProject : p));
    if (selectedProject?.id === updatedProject.id) {
      setSelectedProject(updatedProject);
    }
  };

  const handleProjectDeleted = (deletedId: string) => {
    const remaining = projects.filter(p => p.id !== deletedId);
    setProjects(remaining);
    setSelectedProject(null);
  };

  // Action handlers
  const handleScanRepo = async () => {
    if (!selectedRepo) return;
    setIsScanning(true);
    try {
      await api.scanRepository(selectedRepo.id);
      await loadProjectData();
    } catch (err) {
      alert(`Error scanning repository: ${err}`);
    } finally {
      setIsScanning(false);
    }
  };

  const handleMoveTask = async (taskId: string, newStatus: TaskStatus) => {
    setTasks((prev) =>
      prev.map((t) => (t.id === taskId ? { ...t, status: newStatus } : t))
    );

    try {
      await api.updateTaskStatus(taskId, newStatus);
    } catch (err) {
      console.error('Failed to update task status:', err);
      loadProjectData();
    }
  };

  const handleTaskCreated = (newTask: Task) => {
    setTasks((prev) => [newTask, ...prev]);
  };

  const handleTaskUpdated = (updatedTask: Task) => {
    setTasks((prev) =>
      prev.map((t) => (t.id === updatedTask.id ? updatedTask : t))
    );
  };

  const handleTaskDeleted = (taskId: string) => {
    setTasks((prev) => prev.filter((t) => t.id !== taskId));
    if (selectedTaskId === taskId) {
      setSelectedTaskId(null);
    }
  };

  const handleReviewResolved = (reconciliationId: string) => {
    setPendingReviews((prev) => prev.filter((r) => r.id !== reconciliationId));
    loadProjectData();
  };

  const handleOpenCreateTask = (status?: TaskStatus) => {
    setCreateInitialStatus(status);
    setShowCreateTask(true);
  };

  // Open a project (refreshing the list first: an invite may just have been accepted), then a tab or task.
  const openProjectFrom = async (projectId: string | null | undefined, tab?: string, taskId?: string) => {
    if (tab === 'my-tasks' && !taskId) {
      openMyTasks();
      return;
    }
    if (!projectId) return;
    let list = projects;
    if (!list.some((p) => p.id === projectId)) {
      list = await api.getProjects().catch(() => projects);
      setProjects(list);
    }
    const project = list.find((p) => p.id === projectId);
    if (!project) return;
    if (selectedProject?.id !== project.id) handleSelectProject(project);
    setShowMyTasks(false);
    const allowed: ActiveTab[] = canManage(project) ? ['reviews', 'team', 'board', 'init'] : ['team', 'board'];
    if (tab && allowed.includes(tab as ActiveTab)) setActiveTab(tab as ActiveTab);
    if (taskId) setSelectedTaskId(taskId);
  };

  const manager = canManage(selectedProject);
  const doneCount = tasks.filter((t) => t.status === 'DONE').length;
  const railCounts = {
    tasks: tasks.length,
    commits: commits.length,
    reviews: pendingReviews.length,
    progress: tasks.length ? Math.round((doneCount / tasks.length) * 100) : null,
    activity: reconciliations.length,
    team: users.filter((u) => u.is_active !== false).length,
    repos: repositories.length,
  };

  // Title and description for whichever view is showing (see services/pageMeta.ts).
  const signedInView = Boolean(authToken && currentUser);
  useEffect(() => {
    if (!KNOWN_SECTIONS.includes(route.section)) return;   // the 404 page sets its own
    const landing = appOrigin
      ? route.section === '' || route.section === 'home'
      : !marketingOrigin && (signedInView ? route.section === 'home' : !AUTH_VIEWS.includes(route.section));
    if (landing) {
      applyPageMeta({ title: 'WIPit: your board should match your code', path: '/' });
    } else if (!signedInView) {
      applyPageMeta(route.section === 'signup'
        ? { title: 'Create your account', description: 'Start with WIPit free: connect a repository, upload a spec, and let your board keep itself up to date.', noindex: true }
        : { title: 'Sign in', description: 'Sign in to your WIPit workspace.', noindex: true });
    } else {
      const tabName = activeTab.replace(/-/g, ' ');
      const title = showMyTasks ? 'My tasks' : selectedProject ? `${selectedProject.name}: ${tabName[0].toUpperCase()}${tabName.slice(1)}` : 'Projects';
      applyPageMeta({ title, description: 'Your WIPit workspace.', noindex: true });
    }
  }, [route.section, signedInView, selectedProject, activeTab, showMyTasks]);

  if (!KNOWN_SECTIONS.includes(route.section)) {
    return <NotFoundPage />;
  }

  // Marketing site: always the landing page, showing who is signed in (the shared name cookie; the token itself stays
  // on the app site). The workspace lives on the app site.
  if (appOrigin && (route.section === '' || route.section === 'home')) {
    return (
      <ToastProvider>
        <Announce message={announcement} onDone={() => setAnnouncement(null)} />
        <LandingPage
          user={sitePerson}
          onSignIn={() => goToApp('signin')}
          onSignUp={(plan) => goToApp(plan ? `signup?plan=${plan}` : 'signup')}
          onOpenWorkspace={() => goToApp('workspace')}
          onOpenMyTasks={() => goToApp('workspace/my-tasks')}
          onSignOut={() => { session.clear(); refreshSitePerson(); }}
        />
      </ToastProvider>
    );
  }

  if (authChecking) {
    return (
      <div className="min-h-screen bg-ink flex flex-col items-center justify-center space-y-5 select-none">
        <img
          src="/WIPIT_logo.png"
          alt="WIPit Logo"
          className="w-24 h-16 object-contain animate-pulse"
          onError={(e) => {
            (e.target as HTMLElement).style.display = 'none';
          }}
        />
        <div className="flex items-center space-x-2.5 text-[#B9B9C2] font-medium text-sm">
          <Loader2 className="w-4 h-4 animate-spin text-violet-400" />
          <span>Connecting to WIPit…</span>
        </div>
      </div>
    );
  }

  // Marketing site: sign-in and the workspace live on the app site.
  if (appOrigin && AUTH_VIEWS.includes(route.section)) {
    window.location.replace(`${appOrigin}/#/${route.raw}`);
    return null;
  }

  if (!authToken || !currentUser) {
    // The app site never shows the landing page: a visitor there is signing in or up.
    const wantsAuth = Boolean(marketingOrigin) || AUTH_VIEWS.includes(route.section);
    return (
      <ToastProvider>
        <Announce message={announcement} onDone={() => setAnnouncement(null)} />
        {wantsAuth ? (
          <AuthPage
            onAuthSuccess={handleAuthSuccess}
            initialMode={route.view === 'signup' ? 'signup' : 'signin'}
            plan={isPlanId(route.plan) ? route.plan : route.view === 'signup' ? selectedPlan.get() : null}
            initialEmail={route.email}
            onBack={() => (marketingOrigin ? window.location.assign(marketingOrigin) : navigate(''))}
          />
        ) : (
          <LandingPage
            user={null}
            onSignIn={() => (appOrigin ? goToApp('signin') : navigate('signin'))}
            onSignUp={(plan) => (appOrigin ? goToApp(plan ? `signup?plan=${plan}` : 'signup') : signUpWithPlan(plan))}
            onOpenWorkspace={() => (appOrigin ? goToApp('signin') : navigate('signin'))}
            onOpenMyTasks={() => (appOrigin ? goToApp('signin') : navigate('signin'))}
            onSignOut={() => handleSignOut()}
          />
        )}
      </ToastProvider>
    );
  }

  if (route.section === 'home') {
    return (
      <ToastProvider>
        <Announce message={announcement} onDone={() => setAnnouncement(null)} />
        <LandingPage
          user={currentUser}
          onSignIn={() => navigate('workspace')}
          onSignUp={(plan) => { if (plan) selectedPlan.set(plan); navigate('workspace'); }}
          onOpenWorkspace={() => navigate('workspace')}
          onOpenMyTasks={() => navigate('workspace/my-tasks')}
          onSignOut={() => handleSignOut()}
        />
      </ToastProvider>
    );
  }

  return (
    <ToastProvider>
      <Announce message={announcement} onDone={() => setAnnouncement(null)} />
      <div className="flex h-screen bg-paper text-slate-900 overflow-hidden font-sans">
      {/* The black rail: every section of the open project with its size (or the hub's lists) */}
      <Sidebar
        activeTab={activeTab}
        onSelectTab={setActiveTab}
        pendingReviewsCount={pendingReviews.length}
        selectedRepo={selectedRepo}
        selectedProject={selectedProject}
        onOpenBatchAddTeam={() => setActiveTab('team')}
        onOpenProjectSettings={() => setShowProjectSettings(true)}
        onBackToProjects={() => { if (showMyTasks) leaveMyTasks(); handleBackToProjects(); }}
        counts={railCounts}
        projects={projects}
        view={showMyTasks ? 'my-tasks' : selectedProject ? 'project' : 'projects'}
        onOpenMyTasks={openMyTasks}
        onSelectProject={handleSelectProject}
        mobileOpen={railOpen}
        onCloseMobile={() => setRailOpen(false)}
      />
      <div className="flex-1 flex flex-col min-w-0 overflow-hidden"
        style={{ background: 'radial-gradient(1100px 360px at 88% -120px, rgb(140 112 255 / 0.11), transparent 70%), radial-gradient(700px 300px at 10% -140px, rgb(255 90 31 / 0.05), transparent 70%), #FAFAF8' }}>
      <Header
        projects={projects}
        selectedProject={selectedProject}
        onSelectProject={handleSelectProject}
        onBackToProjects={handleBackToProjects}
        onOpenCreateProject={() => setShowCreateProject(true)}
        onOpenProjectSettings={() => setShowProjectSettings(true)}
        repositories={repositories}
        selectedRepo={selectedRepo}
        users={users}
        currentUser={currentUser}
        onSignOut={() => handleSignOut()}
        onUserUpdated={handleUserUpdated}
        onSelectRepo={(repo) => setSelectedRepo(repo)}
        onScanRepo={handleScanRepo}
        isScanning={isScanning}
        onOpenCreateTask={() => handleOpenCreateTask()}
        onOpenPRDModal={() => setActiveTab('prd')}
        pendingReviewsCount={pendingReviews.length}
        onOpenReviews={() => {
          if (!selectedProject && projects.length > 0) {
            handleSelectProject(projects[0]);
          }
          setActiveTab('reviews');
        }}
        onOpenCommandPalette={() => setShowCommandPalette(true)}
        onOpenMyTasks={openMyTasks}
        myTasksActive={showMyTasks}
        onOpenMenu={() => setRailOpen(true)}
        notifications={
          <NotificationsBell
            onOpen={openProjectFrom}
            onMembershipChanged={() => api.getProjects().then(setProjects).catch(console.error)}
          />
        }
      />
      {!loading && <CommitTrackingNudge user={currentUser} />}

      {/* Main Container: Loading state, Projects Landing Hub, or Project Workspace */}
      {loading ? (
        <div className="flex-1 p-7 space-y-4" aria-busy="true" aria-label="Loading your workspace">
          <div className="skeleton h-14 w-72" />
          <div className="skeleton h-4 w-[28rem] max-w-full" />
          <div className="grid grid-cols-1 md:grid-cols-3 gap-6 pt-6">
            {[0, 1, 2].map((i) => <div key={i} className="skeleton h-40" />)}
          </div>
        </div>
      ) : showMyTasks ? (
        <MyTasksView
          onOpenTask={(projectId, taskId) => openProjectFrom(projectId, 'board', taskId)}
          onBack={leaveMyTasks}
          backLabel={myTasksBackLabel}
        />
      ) : !selectedProject ? (
        <ProjectsLandingView
          projects={projects}
          repositories={repositories}
          users={users}
          reconciliations={reconciliations}
          onSelectProject={handleSelectProject}
          onOpenCreateProject={() => setShowCreateProject(true)}
          onOpenProjectSettings={(proj) => {
            setSelectedProject(proj);
            setShowProjectSettings(true);
          }}
        />
      ) : (
        <div className="flex-1 flex overflow-hidden">
          <main key={['init', 'prd', 'matrix'].includes(activeTab) ? 'plan' : activeTab === 'overview' ? 'analytics' : activeTab} className="flex-1 flex flex-col overflow-hidden animate-rise">
            {/* Project Genesis / PRD Ingestion & Plan Generator */}
            {manager && (activeTab === 'init' || activeTab === 'prd' || activeTab === 'matrix') && selectedProject && (
              <RequirementsView
                project={selectedProject}
                users={users}
                boardTasks={tasks}
                onOpenTask={(id) => setSelectedTaskId(id)}
                onCommitted={() => {
                  loadProjectData();
                  setActiveTab('board');
                }}
              />
            )}


            {/* Autonomous Workspace: Live Kanban Board */}
            {activeTab === 'board' && (
              <KanbanBoard
                tasks={tasks}
                users={users}
                reconciliations={reconciliations}
                selectedProjectId={selectedProject?.id}
                onTaskClick={(task) => setSelectedTaskId(task.id)}
                onMoveTask={handleMoveTask}
                onOpenCreateTask={handleOpenCreateTask}
                onTasksUpdated={loadProjectData}
                readOnly={!manager}
              />
            )}

            {/* Code Intelligence: Live Git Diffs & Context Engine */}
            {manager && activeTab === 'code' && (
              <CodeIntelligenceView
                selectedRepo={selectedRepo}
                commits={commits}
                tasks={tasks}
                reconciliations={reconciliations}
                onSelectTask={(id) => setSelectedTaskId(id)}
                onNavigateToTab={setActiveTab}
                onScanRepo={handleScanRepo}
                isScanning={isScanning}
              />
            )}

            {/* PM Review Desk: HITL Reconciliation Queue */}
            {manager && activeTab === 'reviews' && (
              <ReviewQueue
                reviews={pendingReviews}
                commits={commits}
                users={users}
                projectId={selectedProject?.id}
                onReviewResolved={handleReviewResolved}
                onRefreshData={() => {
                  loadProjectData();
                  loadInitialData();
                }}
              />
            )}

            {/* Activity Feed & Narrative Audit */}
            {manager && activeTab === 'activity' && (
              <ActivityFeedView
                reconciliations={reconciliations}
                commits={commits}
                tasks={tasks}
                onSelectTask={(id) => setSelectedTaskId(id)}
                onNavigateToTab={setActiveTab}
              />
            )}

            {/* Analytics & Health: Pulse & Git Commits */}
            {manager && (activeTab === 'analytics' || activeTab === 'overview') && (
              <OverviewView
                selectedRepo={selectedRepo}
                selectedProject={selectedProject}
                tasks={tasks}
                users={users}
                commits={commits}
                reconciliations={reconciliations}
                pendingReviews={pendingReviews}
                health={health}
                onNavigateToTab={setActiveTab}
                onSelectTask={(id) => setSelectedTaskId(id)}
                onScanRepo={handleScanRepo}
                onOpenPRDModal={() => setActiveTab('prd')}
                isScanning={isScanning}
              />
            )}

            {/* Commits & Tags Log */}
            {manager && activeTab === 'commits' && (
              <CommitsView selectedRepo={selectedRepo} />
            )}

            {/* Repositories & Git Hooks */}
            {manager && activeTab === 'repos' && (
              <RepoView
                repositories={repositories}
                onRepoAdded={loadInitialData}
                onRepoDeleted={(deletedId) => {
                  setRepositories((prev) => prev.filter((r) => r.id !== deletedId));
                  if (selectedRepo?.id === deletedId) {
                    setSelectedRepo(repositories.find((r) => r.id !== deletedId) || null);
                  }
                }}
              />
            )}

            {/* Teams and invitations */}
            {activeTab === 'team' && selectedProject && (
              <TeamsView
                projectId={selectedProject.id}
                currentUserId={currentUser?.id}
                users={users}
                onChanged={() => { loadInitialData(); loadProjectData(); }}
              />
            )}

            {/* Team members: the project's progress and their own */}
            {activeTab === 'my-progress' && selectedProject && (
              <MyProgressView projectId={selectedProject.id} onOpenTask={(id) => setSelectedTaskId(id)} />
            )}
          </main>
        </div>
      )}

      </div>

      {/* Global Command Palette (Ctrl+K) */}
      <CommandPalette
        isOpen={showCommandPalette}
        onClose={() => setShowCommandPalette(false)}
        tasks={tasks}
        commits={commits}
        users={users}
        projects={projects}
        selectedProject={selectedProject}
        onSelectTask={(taskId) => setSelectedTaskId(taskId)}
        onNavigateToTab={setActiveTab}
        onOpenCreateTask={() => handleOpenCreateTask()}
        onOpenCreateProject={() => setShowCreateProject(true)}
        onOpenProjectSettings={() => setShowProjectSettings(true)}
        onSelectProject={handleSelectProject}
        onScanRepo={handleScanRepo}
        onOpenPRDModal={() => setActiveTab('prd')}
      />

      {/* Unified All-in-One Onboarding Wizard */}
      <OnboardingWizard
        isOpen={showCreateProject}
        onClose={() => setShowCreateProject(false)}
        onProjectLaunched={handleProjectCreated}
      />

      {/* Project Workspace Settings Modal */}
      <ProjectSettingsModal
        isOpen={showProjectSettings}
        onClose={() => setShowProjectSettings(false)}
        project={selectedProject}
        repositories={repositories}
        totalProjectsCount={projects.length}
        onProjectUpdated={handleProjectUpdated}
        onProjectDeleted={handleProjectDeleted}
      />

      {/* Task Creation Modal */}
      {showCreateTask && (
        <CreateTaskModal
          repoId={selectedRepo?.id || (repositories[0]?.id ?? '')}
          projectId={selectedProject?.id}
          users={users}
          initialStatus={createInitialStatus}
          onClose={() => setShowCreateTask(false)}
          onTaskCreated={handleTaskCreated}
        />
      )}

      {/* Interactive Task Drawer & AI Audit Trail */}
      {selectedTaskId && (
        <TaskDrawer
          taskId={selectedTaskId}
          users={users}
          allTasks={tasks}
          onClose={() => setSelectedTaskId(null)}
          onUnavailable={(message) => {
            // A ?task= link to a task this user may not see: close it (the URL follows) and say why.
            setSelectedTaskId(null);
            setAnnouncement({ type: 'error', text: message });
          }}
          onTaskUpdated={handleTaskUpdated}
          onTaskDeleted={handleTaskDeleted}
          readOnly={Boolean(selectedProject) && !manager}
          canEditProject={(projectId) => {
            // Fails closed: a task whose project isn't one of yours, or that has none, stays read-only.
            return canManage(projects.find((p) => p.id === projectId));
          }}
          onInspectDiff={(_sha) => {
            setSelectedTaskId(null);
            setActiveTab('code');
          }}
        />
      )}



      </div>
    </ToastProvider>
  );
};

export default App;
