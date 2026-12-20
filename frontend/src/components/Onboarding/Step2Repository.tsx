import React, { useState, useEffect, useCallback, useRef } from 'react';
import { 
  FolderGit2, 
  Folder, 
  Globe, 
  Loader2, 
  AlertCircle, 
  CheckCircle2, 
  GitBranch, 
  History, 
  Layers, 
  FileQuestion,
  KeyRound,
  Lock,
  Sparkles
} from 'lucide-react';
import { RepoValidationResult, QuickAccessItem, RepoAuthor } from '../../types';
import { api } from '../../services/api';

export interface Step2Data {
  mode: 'LOCAL' | 'REMOTE' | 'NONE';
  path_or_url: string;
  default_branch: string;
  tracked_branches: string[];
  init_if_missing: boolean;
  history_baseline: 'NONE' | 'LAST_20' | 'LAST_50';
  detected_stack: string[];
  discovered_authors: RepoAuthor[];
  /** Read-only token for a private repository. Kept in memory only: never saved in the draft. */
  access_token?: string;
}

/** `https://<token>@host/...` (or `user:token@`) -> the URL without it, and the token. */
function splitCredentials(url: string): { url: string; token: string | null } {
  const m = url.trim().match(/^(https?:\/\/)([^/@\s]+)@/);
  if (!m) return { url, token: null };
  const cred = m[2];
  return { url: m[1] + url.trim().slice(m[0].length), token: cred.includes(':') ? cred.split(':').slice(1).join(':') : cred };
}

interface Step2RepositoryProps {
  data: Step2Data;
  onChange: (updates: Partial<Step2Data>) => void;
  error?: string | null;
}

export const Step2Repository: React.FC<Step2RepositoryProps> = ({
  data,
  onChange,
  error
}) => {
  const [isValidating, setIsValidating] = useState(false);
  const [validationResult, setValidationResult] = useState<RepoValidationResult | null>(null);
  const [quickPlaces, setQuickPlaces] = useState<QuickAccessItem[]>([]);
  const [isBrowsingNative, setIsBrowsingNative] = useState(false);
  const [validationError, setValidationError] = useState<string | null>(null);
  // An online WIPit server can't open folders on the visitor's computer: only repository URLs work there.
  const [hosted, setHosted] = useState(false);
  const remoteTimer = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => {
    let alive = true;
    api.getAuthProviders()
      .then((p) => {
        if (!alive) return;
        if (p.hosted) {
          setHosted(true);
          // The Local Folder tab stays (with an explanation); a new project just starts on the URL tab.
          if (data.mode === 'LOCAL' && !data.path_or_url) onChange({ mode: 'REMOTE' });
          return;
        }
        // Quick access places for the folder picker (laptop installs only).
        api.browseFileSystem()
          .then(res => {
            if (alive && res && res.quick_access) setQuickPlaces(res.quick_access);
          })
          .catch(() => {});
      })
      .catch(() => {});
    return () => { alive = false; };
  }, []);

  // Validate path or remote URL
  const runValidation = useCallback(async (target: string, token?: string) => {
    const trimmed = target.trim();
    if (!trimmed) {
      setValidationResult(null);
      setValidationError(null);
      return;
    }

    setIsValidating(true);
    setValidationError(null);
    try {
      const res = await api.validateRepoPath(trimmed, token);
      setValidationResult(res);

      if (res.valid) {
        onChange({
          default_branch: res.default_branch || data.default_branch || 'main',
          tracked_branches: res.branches && res.branches.length > 0 ? [res.default_branch || res.branches[0]] : ['main'],
          detected_stack: res.detected_stack || [],
          discovered_authors: res.authors || [],
          init_if_missing: false
        });
      } else {
        if (res.state === 'NOT_A_REPO') {
          // Keep authors/branches empty, prompt for init
          onChange({
            detected_stack: res.detected_stack || [],
            discovered_authors: []
          });
        }
        // A private repository is answered next to the token field, not as a generic notice.
        if (res.state !== 'AUTH_REQUIRED') setValidationError(res.message || 'Validation failed.');
      }
    } catch (err: any) {
      setValidationResult(null);
      setValidationError(err.message || 'Could not validate repository path.');
    } finally {
      setIsValidating(false);
    }
  }, [data.default_branch, onChange]);

  // Initial validation if path exists in draft
  useEffect(() => {
    if (data.mode !== 'NONE' && data.path_or_url && !validationResult && !isValidating) {
      runValidation(data.path_or_url, data.access_token);
    }
  }, []);

  const validateRemoteSoon = (url: string, token?: string) => {
    // Checking a URL asks the remote (a second or two): wait until typing pauses.
    if (remoteTimer.current) clearTimeout(remoteTimer.current);
    remoteTimer.current = setTimeout(() => runValidation(url, token), 600);
  };
  const authNeeded = validationResult?.state === 'AUTH_REQUIRED';
  const [showTokenHelp, setShowTokenHelp] = useState(false);

  // Native folder picker
  const handleNativeBrowse = async () => {
    setIsBrowsingNative(true);
    setValidationError(null);
    try {
      const res = await api.browseNativeFolder();
      if (res && res.selected_path) {
        onChange({ path_or_url: res.selected_path });
        runValidation(res.selected_path);
      }
    } catch (err: any) {
      setValidationError(`Native folder browser: ${err.message || err}`);
    } finally {
      setIsBrowsingNative(false);
    }
  };

  return (
    <div className="space-y-6 max-w-3xl mx-auto">
      <div>
        <h2 className="text-xl font-semibold text-slate-900 tracking-tight flex items-center gap-2">
          <FolderGit2 className="w-5 h-5 text-purple-600" />
          Codebase & Git Repository
        </h2>
        <p className="text-sm text-slate-500 mt-1">
          Link the project's Git repository so WIPit can see which tools you use, who commits, and move tasks as work lands.
        </p>
      </div>

      {(error || validationError) && (
        <div className="p-3.5 bg-amber-50 border border-amber-200 text-amber-800 text-xs rounded-xl flex items-start gap-2">
          <AlertCircle className="w-4 h-4 text-amber-600 shrink-0 mt-0.5" />
          <div>
            <span className="font-semibold">Notice:</span> {error || validationError}
          </div>
        </div>
      )}

      {/* Mode Selector */}
      <div className="grid grid-cols-3 gap-2 p-1 bg-slate-100 rounded-xl">
        <button
          type="button"
          onClick={() => {
            onChange({ mode: 'LOCAL' });
            if (data.path_or_url && !hosted) runValidation(data.path_or_url);
          }}
          className={`py-2 px-3 rounded-lg text-xs font-semibold flex items-center justify-center gap-2 transition-all ${
            data.mode === 'LOCAL'
              ? 'bg-white text-purple-700 shadow-2xs'
              : 'text-slate-600 hover:text-slate-900'
          }`}
        >
          <Folder className="w-4 h-4" />
          Local Folder
        </button>

        <button
          type="button"
          onClick={() => {
            onChange({ mode: 'REMOTE' });
            if (data.path_or_url) runValidation(data.path_or_url, data.access_token);
          }}
          className={`py-2 px-3 rounded-lg text-xs font-semibold flex items-center justify-center gap-2 transition-all ${
            data.mode === 'REMOTE'
              ? 'bg-white text-purple-700 shadow-2xs'
              : 'text-slate-600 hover:text-slate-900'
          }`}
        >
          <Globe className="w-4 h-4" />
          Remote Git URL
        </button>

        <button
          type="button"
          onClick={() => {
            onChange({ mode: 'NONE' });
            setValidationResult(null);
            setValidationError(null);
          }}
          className={`py-2 px-3 rounded-lg text-xs font-semibold flex items-center justify-center gap-2 transition-all ${
            data.mode === 'NONE'
              ? 'bg-white text-purple-700 shadow-2xs'
              : 'text-slate-600 hover:text-slate-900'
          }`}
        >
          <Layers className="w-4 h-4" />
          Connect Later
        </button>
      </div>

      {/* Local Folder on the online WIPit: the server can't see this computer's disk. Explain the way to do it. */}
      {data.mode === 'LOCAL' && hosted && (
        <div className="space-y-3 bg-slate-50/50 p-5 rounded-2xl border border-slate-200/80 text-xs text-slate-600">
          <div className="flex items-start gap-2.5">
            <Folder className="w-5 h-5 text-purple-600 shrink-0 mt-0.5" />
            <div>
              <h4 className="text-sm font-semibold text-slate-900">Your code is on your computer</h4>
              <p className="mt-1 leading-relaxed">
                This WIPit runs online, so it can't open folders on your computer. Push the folder to GitHub, GitLab
                or Bitbucket (a private repository is fine) and connect it by its URL. WIPit then sees every commit
                you push.
              </p>
            </div>
          </div>
          <div>
            <p className="font-semibold text-slate-700 mb-1">New project? Create an empty repository on GitHub, then in your folder run:</p>
            <pre className="bg-slate-900 text-slate-100 rounded-lg p-3 text-[11px] leading-relaxed overflow-x-auto">{`git init -b main
git add .
git commit -m "First commit"
git remote add origin https://github.com/<you>/<repo>.git
git push -u origin main`}</pre>
            <p className="mt-1.5 text-slate-500">An empty repository works too: connect it now and push later.</p>
          </div>
          <div className="flex flex-wrap gap-2 pt-1">
            <button type="button" onClick={() => { onChange({ mode: 'REMOTE', path_or_url: '' }); setValidationResult(null); setValidationError(null); }}
              className="px-3 py-2 rounded-lg bg-purple-600 hover:bg-purple-700 text-white text-xs font-semibold flex items-center gap-1.5">
              <Globe className="w-4 h-4" /> Connect by repository URL
            </button>
            <button type="button" onClick={() => { onChange({ mode: 'NONE' }); setValidationResult(null); setValidationError(null); }}
              className="px-3 py-2 rounded-lg border border-slate-300 bg-white hover:bg-slate-50 text-slate-700 text-xs font-semibold">
              Connect later
            </button>
          </div>
        </div>
      )}

      {/* Local Folder Mode */}
      {data.mode === 'LOCAL' && !hosted && (
        <div className="space-y-4 bg-slate-50/50 p-5 rounded-2xl border border-slate-200/80">
          <div>
            <label className="block text-xs font-semibold text-slate-700 mb-1.5">
              Local Repository Folder Path <span className="text-red-500">*</span>
            </label>
            <div className="flex gap-2">
              <input
                type="text"
                value={data.path_or_url}
                onChange={(e) => {
                  const val = e.target.value;
                  onChange({ path_or_url: val });
                  runValidation(val);
                }}
                placeholder="e.g. C:\Users\you\code\my-app or /home/developer/app"
                className="flex-1 px-3.5 py-2.5 rounded-xl border border-slate-200 text-xs bg-white text-slate-800 placeholder:text-slate-400 focus:outline-none focus:ring-2 focus:ring-purple-500/20 focus:border-purple-600 font-mono"
              />
              <button
                type="button"
                onClick={handleNativeBrowse}
                disabled={isBrowsingNative}
                className="px-4 py-2.5 rounded-xl bg-purple-600 hover:bg-purple-700 active:bg-purple-800 text-white text-xs font-semibold flex items-center gap-2 shadow-2xs transition-all disabled:opacity-50 shrink-0"
              >
                {isBrowsingNative ? (
                  <Loader2 className="w-4 h-4 animate-spin" />
                ) : (
                  <Folder className="w-4 h-4" />
                )}
                <span>Browse Folder</span>
              </button>
            </div>
          </div>

          {/* Quick Access Shortcuts */}
          {quickPlaces.length > 0 && (
            <div>
              <p className="text-[11px] font-semibold text-slate-500 mb-1.5">
                Quick Access Directories:
              </p>
              <div className="flex flex-wrap gap-1.5">
                {quickPlaces.map((place) => (
                  <button
                    key={place.path}
                    type="button"
                    onClick={() => {
                      onChange({ path_or_url: place.path });
                      runValidation(place.path);
                    }}
                    className="px-2.5 py-1 rounded-lg bg-white hover:bg-purple-50 hover:text-purple-700 text-slate-600 border border-slate-200 text-xs font-mono transition-colors shadow-2xs"
                  >
                    {place.name}
                  </button>
                ))}
              </div>
            </div>
          )}

          {/* Validation Status Indicator */}
          {isValidating && (
            <div className="flex items-center gap-2 text-xs text-purple-700 bg-purple-50 p-3 rounded-xl border border-purple-100">
              <Loader2 className="w-4 h-4 animate-spin shrink-0" />
              <span>Scanning path and inspecting Git metadata...</span>
            </div>
          )}

          {/* Valid Repository State */}
          {validationResult && validationResult.valid && (
            <div className="bg-emerald-50/70 border border-emerald-200 p-4 rounded-xl space-y-3">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2 text-emerald-800 text-xs font-semibold">
                  <CheckCircle2 className="w-4 h-4 text-emerald-600" />
                  <span>Valid Git Repository Connected: {validationResult.name || 'Repository'}</span>
                </div>
                <span className="text-[11px] font-mono bg-emerald-100 text-emerald-800 px-2 py-0.5 rounded">
                  {validationResult.commit_count || 0} commits
                </span>
              </div>

              {/* Detected Tech Stack Tags */}
              {validationResult.detected_stack && validationResult.detected_stack.length > 0 && (
                <div>
                  <span className="text-[11px] font-semibold text-slate-600 block mb-1">
                    Detected Tech Stack:
                  </span>
                  <div className="flex flex-wrap gap-1.5">
                    {validationResult.detected_stack.map((tech) => (
                      <span
                        key={tech}
                        className="text-[11px] font-medium bg-white text-slate-700 border border-emerald-200 px-2 py-0.5 rounded-md shadow-2xs"
                      >
                        {tech}
                      </span>
                    ))}
                  </div>
                </div>
              )}

              {/* Branch Selection */}
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3 pt-1">
                <div>
                  <label className="block text-[11px] font-semibold text-slate-700 mb-1">
                    Default Branch
                  </label>
                  <div className="flex items-center gap-1.5 bg-white border border-slate-200 rounded-lg px-2.5 py-1.5 text-xs font-mono text-slate-800">
                    <GitBranch className="w-3.5 h-3.5 text-purple-600" />
                    <span>{validationResult.default_branch || data.default_branch || 'main'}</span>
                  </div>
                </div>

                <div>
                  <label className="block text-[11px] font-semibold text-slate-700 mb-1">
                    Tracked Branches
                  </label>
                  <select
                    value={data.tracked_branches[0] || validationResult.default_branch || 'main'}
                    onChange={(e) => onChange({ tracked_branches: [e.target.value] })}
                    className="w-full bg-white border border-slate-200 rounded-lg px-2.5 py-1.5 text-xs font-mono text-slate-800 focus:outline-none focus:ring-1 focus:ring-purple-500"
                  >
                    {validationResult.branches && validationResult.branches.length > 0 ? (
                      validationResult.branches.map((b) => (
                        <option key={b} value={b}>{b}</option>
                      ))
                    ) : (
                      <option value="main">main</option>
                    )}
                  </select>
                </div>
              </div>
            </div>
          )}

          {/* NOT A REPO state -> Offer git init */}
          {validationResult && validationResult.state === 'NOT_A_REPO' && (
            <div className="bg-amber-50 border border-amber-200 p-4 rounded-xl space-y-3">
              <div className="flex items-start gap-2.5">
                <FileQuestion className="w-5 h-5 text-amber-600 shrink-0 mt-0.5" />
                <div>
                  <h4 className="text-xs font-semibold text-amber-900">
                    Directory exists, but is not a Git repository
                  </h4>
                  <p className="text-xs text-amber-700 mt-0.5 leading-relaxed">
                    WIPit requires a Git repository to track commits and autonomously update your Kanban board. Would you like to initialize a new repository here?
                  </p>
                </div>
              </div>

              <label className="flex items-center gap-2.5 p-2.5 bg-white rounded-lg border border-amber-200 cursor-pointer hover:bg-amber-50/50 transition-colors">
                <input
                  type="checkbox"
                  checked={data.init_if_missing}
                  onChange={(e) => onChange({ init_if_missing: e.target.checked })}
                  className="rounded text-purple-600 focus:ring-purple-500 w-4 h-4"
                />
                <span className="text-xs font-semibold text-slate-800">
                  Initialize Git repository here (<code className="text-purple-700 font-mono">git init</code>) upon launch
                </span>
              </label>
            </div>
          )}
        </div>
      )}

      {/* Remote Git URL Mode */}
      {data.mode === 'REMOTE' && (
        <div className="space-y-4 bg-slate-50/50 p-5 rounded-2xl border border-slate-200/80">
          <div>
            <label className="block text-xs font-semibold text-slate-700 mb-1.5">
              Remote Git Clone URL <span className="text-red-500">*</span>
            </label>
            <input
              type="text"
              value={data.path_or_url}
              onChange={(e) => {
                // A token pasted inside the URL moves to the token field, so it is never saved with the URL.
                const { url, token } = splitCredentials(e.target.value);
                const nextToken = token ?? data.access_token;
                onChange(token ? { path_or_url: url, access_token: token } : { path_or_url: url });
                validateRemoteSoon(url, nextToken);
              }}
              placeholder="https://github.com/organization/repository.git"
              className="w-full px-3.5 py-2.5 rounded-xl border border-slate-200 text-xs bg-white text-slate-800 placeholder:text-slate-400 focus:outline-none focus:ring-2 focus:ring-purple-500/20 focus:border-purple-600 font-mono"
            />
            {isValidating && (
              <p className="text-[11px] text-slate-500 mt-1.5 flex items-center gap-1.5"><Loader2 className="w-3 h-3 animate-spin" />Checking the repository…</p>
            )}
            {!isValidating && validationResult?.valid && validationResult.is_remote && validationResult.state !== 'EMPTY' && (
              <p className="text-[11px] text-emerald-700 mt-1.5 flex items-center gap-1.5"><CheckCircle2 className="w-3.5 h-3.5" />{validationResult.message}</p>
            )}
            <p className="text-[11px] text-slate-400 mt-1.5">
              WIPit keeps a copy of this repository and checks it for new commits every couple of minutes.
            </p>
          </div>

          {!isValidating && validationResult?.state === 'EMPTY' && (
            <div className="bg-emerald-50/70 border border-emerald-200 p-3.5 rounded-xl text-xs text-emerald-900 space-y-2">
              <p className="flex items-start gap-2 font-semibold">
                <Sparkles className="w-4 h-4 text-emerald-600 shrink-0 mt-0.5" />
                <span>{validationResult.message}</span>
              </p>
              <p className="text-emerald-800">To push your first commit from a folder on your computer:</p>
              <pre className="bg-slate-900 text-slate-100 rounded-lg p-3 text-[11px] leading-relaxed overflow-x-auto">{`git init -b ${validationResult.default_branch || 'main'}
git add .
git commit -m "First commit"
git remote add origin ${data.path_or_url.trim()}
git push -u origin ${validationResult.default_branch || 'main'}`}</pre>
            </div>
          )}

          {/* Private repositories: a read-only token, kept apart from the URL */}
          <div className={`rounded-xl border p-3.5 space-y-2 ${authNeeded ? 'border-amber-300 bg-amber-50/70' : 'border-slate-200 bg-white'}`}>
            <label htmlFor="repo-access-token" className="flex items-center gap-1.5 text-xs font-semibold text-slate-700">
              <Lock className="w-3.5 h-3.5 text-purple-600" />
              Access token <span className="font-normal text-slate-500">(private repositories only)</span>
            </label>
            {authNeeded && (
              <p role="alert" className="text-xs text-amber-900 flex items-start gap-1.5">
                <AlertCircle className="w-4 h-4 text-amber-600 shrink-0" />
                <span>{validationResult?.message}</span>
              </p>
            )}
            <input
              id="repo-access-token"
              type="password"
              autoComplete="off"
              spellCheck={false}
              value={data.access_token || ''}
              onChange={(e) => {
                const token = e.target.value.trim();
                onChange({ access_token: token });
                if (data.path_or_url.trim()) validateRemoteSoon(data.path_or_url, token);
              }}
              placeholder="github_pat_…  ·  glpat-…  ·  leave empty for a public repository"
              className="w-full px-3.5 py-2 rounded-lg border border-slate-200 text-xs bg-white text-slate-800 placeholder:text-slate-400 focus:outline-none focus:ring-2 focus:ring-purple-500/20 focus:border-purple-600 font-mono"
            />
            <p className="text-[11px] text-slate-500 leading-relaxed">
              A <strong>read-only</strong> token for just this repository is enough. WIPit stores it encrypted, uses it
              only to fetch commits, and never shows it again. Revoke it at any time on GitHub/GitLab to cut access.
            </p>
            <button type="button" onClick={() => setShowTokenHelp((v) => !v)}
              className="text-[11px] font-semibold text-purple-700 hover:text-purple-900 flex items-center gap-1">
              <KeyRound className="w-3.5 h-3.5" /> {showTokenHelp ? 'Hide' : 'How do I create a read-only token?'}
            </button>
            {showTokenHelp && (
              <ul className="text-[11px] text-slate-600 space-y-1.5 list-disc pl-4">
                <li>
                  <strong>GitHub:</strong> Settings → Developer settings → Personal access tokens → <em>Fine-grained
                  tokens</em> → Generate. Resource owner: your organization; Repository access: <em>Only select
                  repositories</em> (this one); Permissions → Repository → <em>Contents: Read-only</em>.
                  {' '}<a className="text-purple-700 underline" href="https://github.com/settings/personal-access-tokens/new" target="_blank" rel="noreferrer">Open GitHub</a>
                </li>
                <li><strong>GitLab:</strong> the project → Settings → Access tokens → role <em>Reporter</em>, scope <em>read_repository</em>.</li>
                <li><strong>Bitbucket:</strong> the repository → Repository settings → Access tokens → permission <em>Repositories: Read</em>.</li>
              </ul>
            )}
          </div>
        </div>
      )}

      {/* Skip Mode */}
      {data.mode === 'NONE' && (
        <div className="p-6 bg-slate-50 rounded-2xl border border-dashed border-slate-200 text-center space-y-2">
          <Layers className="w-8 h-8 text-slate-400 mx-auto" />
          <h3 className="text-sm font-semibold text-slate-700">No Codebase Connected Yet</h3>
          <p className="text-xs text-slate-500 max-w-md mx-auto">
            You can still generate product requirements, break down features, and manage your team roster. You can connect a Git repository at any time later in Project Settings.
          </p>
        </div>
      )}

      {/* Commit History Baseline Selector (When repo is linked) */}
      {data.mode !== 'NONE' && validationResult?.valid && validationResult.state !== 'EMPTY' && !(hosted && data.mode === 'LOCAL') && (
        <div className="bg-slate-50/50 p-4 rounded-2xl border border-slate-200 space-y-2.5">
          <div className="flex items-center gap-2">
            <History className="w-4 h-4 text-purple-600" />
            <h4 className="text-xs font-semibold text-slate-800">
              Import past commits
            </h4>
          </div>
          <p className="text-xs text-slate-500">
            Choose whether to scan recent Git history to discover team member ownership and past activity patterns.
          </p>

          <div className="grid grid-cols-3 gap-2 pt-1">
            <button
              type="button"
              onClick={() => onChange({ history_baseline: 'NONE' })}
              className={`p-2.5 rounded-xl text-left border text-xs transition-all ${
                data.history_baseline === 'NONE'
                  ? 'border-purple-600 bg-purple-50/50 text-purple-900 font-semibold'
                  : 'border-slate-200 bg-white text-slate-600 hover:bg-slate-50'
              }`}
            >
              <div className="font-semibold text-slate-900">Start Clean</div>
              <div className="text-[11px] text-slate-400 mt-0.5">Track new commits only</div>
            </button>

            <button
              type="button"
              onClick={() => onChange({ history_baseline: 'LAST_20' })}
              className={`p-2.5 rounded-xl text-left border text-xs transition-all ${
                data.history_baseline === 'LAST_20'
                  ? 'border-purple-600 bg-purple-50/50 text-purple-900 font-semibold'
                  : 'border-slate-200 bg-white text-slate-600 hover:bg-slate-50'
              }`}
            >
              <div className="font-semibold text-slate-900">Last 20 Commits</div>
              <div className="text-[11px] text-slate-400 mt-0.5">Quick start</div>
            </button>

            <button
              type="button"
              onClick={() => onChange({ history_baseline: 'LAST_50' })}
              className={`p-2.5 rounded-xl text-left border text-xs transition-all ${
                data.history_baseline === 'LAST_50'
                  ? 'border-purple-600 bg-purple-50/50 text-purple-900 font-semibold'
                  : 'border-slate-200 bg-white text-slate-600 hover:bg-slate-50'
              }`}
            >
              <div className="font-semibold text-slate-900">Last 50 Commits</div>
              <div className="text-[11px] text-purple-700 mt-0.5 font-medium">Board starts with real progress</div>
            </button>
          </div>
        </div>
      )}
    </div>
  );
};
