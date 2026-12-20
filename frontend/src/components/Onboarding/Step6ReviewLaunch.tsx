import React from 'react';
import { 
  Rocket, 
  Sparkles, 
  FolderGit2, 
  Users, 
  Layers, 
  Bot, 
  Edit3, 
  AlertTriangle,
  Loader2,
  GitBranch
} from 'lucide-react';
import { Step1Data } from './Step1Basics';
import { Step2Data } from './Step2Repository';
import { OnboardingRosterMember, OnboardingTaskItem } from '../../types';
import { Step5Data, PRESET_VALUES } from './Step5Automation';
import { PlanReadiness } from '../../types';
import { fmtDay } from '../Planning/usePlan';

interface Step6ReviewLaunchProps {
  basics: Step1Data;
  codebase: Step2Data;
  roster: OnboardingRosterMember[];
  backlog: OnboardingTaskItem[];
  automation: Step5Data;
  scopeMode?: 'LATER' | 'DOCUMENTS' | 'DESCRIBE';
  readiness?: PlanReadiness | null;
  onEditStep: (step: number) => void;
  onLaunch: () => void;
  isLaunching: boolean;
  launchError?: string | null;
  launchWarnings?: string[];
}

export const Step6ReviewLaunch: React.FC<Step6ReviewLaunchProps> = ({
  basics,
  codebase,
  roster,
  backlog,
  automation,
  scopeMode = 'DESCRIBE',
  readiness,
  onEditStep,
  onLaunch,
  isLaunching,
  launchError,
  launchWarnings
}) => {
  // Documents flow: launch waits until every feature has tasks and the plan is scheduled.
  const documentsBlocked = scopeMode === 'DOCUMENTS' && !!readiness && !readiness.ready;
  const documentsReasons = readiness?.reasons || [];
  return (
    <div className="space-y-6 max-w-3xl mx-auto">
      <div>
        <h2 className="text-xl font-semibold text-slate-900 tracking-tight flex items-center gap-2">
          <Rocket className="w-5 h-5 text-purple-600" />
          Review and launch
        </h2>
        <p className="text-sm text-slate-500 mt-1">
          Check everything once more. Launching creates the project, puts the tasks on the board and starts watching commits.
        </p>
      </div>

      {launchError && (
        <div className="p-4 bg-red-50 border border-red-200 text-red-700 text-xs rounded-2xl flex items-start gap-2.5">
          <AlertTriangle className="w-4 h-4 text-red-600 shrink-0 mt-0.5" />
          <div>
            <span className="font-semibold">Launch Failed:</span> {launchError}
          </div>
        </div>
      )}

      {launchWarnings && launchWarnings.length > 0 && (
        <div className="p-4 bg-amber-50 border border-amber-200 text-amber-800 text-xs rounded-2xl space-y-1">
          <span className="font-semibold flex items-center gap-1.5">
            <AlertTriangle className="w-4 h-4 text-amber-600" />
            Launch Notice:
          </span>
          <ul className="list-disc pl-5 space-y-0.5">
            {launchWarnings.map((w, i) => (
              <li key={i}>{w}</li>
            ))}
          </ul>
        </div>
      )}

      {/* Review Sections Grid */}
      <div className="space-y-3">
        {/* Step 1: Basics */}
        <div className="bg-white border border-slate-200 p-4 rounded-2xl shadow-2xs">
          <div className="flex items-center justify-between mb-2">
            <div className="flex items-center gap-2">
              <Sparkles className="w-4 h-4 text-purple-600" />
              <span className="text-xs font-semibold text-slate-900">Project Identity</span>
            </div>
            <button
              type="button"
              onClick={() => onEditStep(1)}
              className="text-xs text-purple-600 hover:text-purple-700 font-semibold flex items-center gap-1"
            >
              <Edit3 className="w-3.5 h-3.5" />
              <span>Edit</span>
            </button>
          </div>

          <div className="grid grid-cols-2 gap-4 text-xs">
            <div>
              <span className="text-slate-400 block text-[11px]">Name:</span>
              <span className="font-semibold text-slate-800">{basics.name || 'Untitled Project'}</span>
            </div>
            <div>
              <span className="text-slate-400 block text-[11px]">Type:</span>
              <span className="font-semibold text-purple-700 bg-purple-50 px-2 py-0.5 rounded-md inline-block">
                {basics.archetype}
              </span>
            </div>
            {basics.description && (
              <div className="col-span-2">
                <span className="text-slate-400 block text-[11px]">Description:</span>
                <span className="text-slate-600">{basics.description}</span>
              </div>
            )}
          </div>
        </div>

        {/* Step 2: Codebase */}
        <div className="bg-white border border-slate-200 p-4 rounded-2xl shadow-2xs">
          <div className="flex items-center justify-between mb-2">
            <div className="flex items-center gap-2">
              <FolderGit2 className="w-4 h-4 text-purple-600" />
              <span className="text-xs font-semibold text-slate-900">Codebase & Repository</span>
            </div>
            <button
              type="button"
              onClick={() => onEditStep(2)}
              className="text-xs text-purple-600 hover:text-purple-700 font-semibold flex items-center gap-1"
            >
              <Edit3 className="w-3.5 h-3.5" />
              <span>Edit</span>
            </button>
          </div>

          <div className="space-y-2 text-xs">
            <div>
              <span className="text-slate-400 block text-[11px]">Path / Source:</span>
              <span className="font-mono text-slate-800 font-medium break-all">
                {codebase.mode === 'NONE' ? 'No repository connected yet' : codebase.path_or_url || 'None'}
              </span>
            </div>

            {codebase.mode !== 'NONE' && (
              <div className="flex flex-wrap items-center gap-3 pt-1">
                <div className="flex items-center gap-1 text-slate-600 font-mono text-[11px]">
                  <GitBranch className="w-3 h-3 text-purple-600" />
                  <span>Branch: {codebase.default_branch || 'main'}</span>
                </div>
                <div className="text-[11px] text-slate-500">
                  Baseline: {codebase.history_baseline === 'NONE' ? 'Clean (New commits)' : codebase.history_baseline}
                </div>
                {codebase.init_if_missing && (
                  <span className="text-[11px] bg-amber-100 text-amber-800 px-2 py-0.5 rounded font-semibold">
                    Will run git init
                  </span>
                )}
              </div>
            )}

            {codebase.detected_stack && codebase.detected_stack.length > 0 && (
              <div className="flex flex-wrap gap-1 pt-1">
                {codebase.detected_stack.map(s => (
                  <span key={s} className="text-[11px] bg-slate-100 text-slate-700 px-2 py-0.5 rounded font-mono">
                    {s}
                  </span>
                ))}
              </div>
            )}
          </div>
        </div>

        {/* Step 3: Team Roster */}
        <div className="bg-white border border-slate-200 p-4 rounded-2xl shadow-2xs">
          <div className="flex items-center justify-between mb-2">
            <div className="flex items-center gap-2">
              <Users className="w-4 h-4 text-purple-600" />
              <span className="text-xs font-semibold text-slate-900">
                Team Allocation ({roster.length} member{roster.length === 1 ? '' : 's'})
              </span>
            </div>
            <button
              type="button"
              onClick={() => onEditStep(3)}
              className="text-xs text-purple-600 hover:text-purple-700 font-semibold flex items-center gap-1"
            >
              <Edit3 className="w-3.5 h-3.5" />
              <span>Edit</span>
            </button>
          </div>

          {roster.length > 0 ? (
            <div className="flex flex-wrap gap-2 pt-1">
              {roster.map(m => (
                <div
                  key={m.email}
                  className="bg-slate-50 border border-slate-200 px-2.5 py-1.5 rounded-xl text-xs flex items-center gap-2"
                >
                  <div className="w-5 h-5 rounded-full bg-purple-200 text-purple-800 font-semibold text-[11px] flex items-center justify-center">
                    {m.name.charAt(0).toUpperCase()}
                  </div>
                  <span className="font-semibold text-slate-800">{m.name}</span>
                  <span className="text-[11px] text-slate-400 font-mono">({m.role})</span>
                </div>
              ))}
            </div>
          ) : (
            <p className="text-xs text-amber-600">
              No team members added. Tasks will default to unassigned.
            </p>
          )}
        </div>

        {/* Step 4: Backlog */}
        <div className="bg-white border border-slate-200 p-4 rounded-2xl shadow-2xs">
          <div className="flex items-center justify-between mb-2">
            <div className="flex items-center gap-2">
              <Layers className="w-4 h-4 text-purple-600" />
              <span className="text-xs font-semibold text-slate-900">
                {scopeMode === 'LATER'
                  ? 'Plan: add documents after launch'
                  : scopeMode === 'DOCUMENTS'
                  ? `Plan from documents${readiness ? ` (${readiness.features} features, ${readiness.tasks} tasks${readiness.finish ? `, finishes ${fmtDay(readiness.finish)}` : ''})` : ''}`
                  : `Backlog Tasks (${backlog.length} task${backlog.length === 1 ? '' : 's'})`}
              </span>
            </div>
            <button
              type="button"
              onClick={() => onEditStep(4)}
              className="text-xs text-purple-600 hover:text-purple-700 font-semibold flex items-center gap-1"
            >
              <Edit3 className="w-3.5 h-3.5" />
              <span>Edit</span>
            </button>
          </div>

          {scopeMode === 'LATER' ? (
            <p className="text-xs text-slate-600">
              Your project will open on its Plan page after launch.
            </p>
          ) : scopeMode === 'DOCUMENTS' ? (
            <p className="text-xs text-slate-600">
              {readiness?.ready
                ? `Your ${readiness.tasks} planned tasks go on the board with their phases and dates.`
                : 'Finish the plan in step 4 first.'}
            </p>
          ) : backlog.length > 0 ? (
            <div className="space-y-1.5 text-xs pt-1">
              <div className="text-[11px] text-slate-500 mb-1">
                {backlog.filter(t => t.priority === 'CRITICAL' || t.priority === 'HIGH').length} High/Critical Priority Tasks
              </div>
              <div className="max-h-36 overflow-y-auto space-y-1 pr-1">
                {backlog.slice(0, 5).map((t, i) => (
                  <div key={i} className="flex items-center justify-between py-1 px-2 bg-slate-50 rounded-lg">
                    <span className="font-medium text-slate-800 truncate mr-2">
                      #{i + 1} {t.title}
                    </span>
                    <span className="text-[11px] font-mono text-purple-700 shrink-0">
                      {t.priority}
                    </span>
                  </div>
                ))}
                {backlog.length > 5 && (
                  <div className="text-[11px] text-slate-400 italic text-center pt-1">
                    ...and {backlog.length - 5} more tasks
                  </div>
                )}
              </div>
            </div>
          ) : (
            <p className="text-xs text-slate-400">
              Backlog is empty. You can add tasks on the Kanban board after launching.
            </p>
          )}
        </div>

        {/* Step 5: Automation */}
        <div className="bg-white border border-slate-200 p-4 rounded-2xl shadow-2xs">
          <div className="flex items-center justify-between mb-2">
            <div className="flex items-center gap-2">
              <Bot className="w-4 h-4 text-purple-600" />
              <span className="text-xs font-semibold text-slate-900">Automation Preset</span>
            </div>
            <button
              type="button"
              onClick={() => onEditStep(5)}
              className="text-xs text-purple-600 hover:text-purple-700 font-semibold flex items-center gap-1"
            >
              <Edit3 className="w-3.5 h-3.5" />
              <span>Edit</span>
            </button>
          </div>

          <div className="flex items-center justify-between text-xs">
            <div>
              <span className="font-semibold text-slate-900">
                {{ SHADOW: 'Shadow mode: WIPIT suggests, you decide', ASSISTED: 'Assisted mode: routine updates automatic', AUTONOMOUS: 'Autonomous mode' }[automation.trust_level || 'SHADOW']}
              </span>
              <span className="text-slate-400 block text-[11px]">
                {codebase.mode === 'REMOTE' ? 'New commits are fetched every couple of minutes' : automation.install_hook ? 'Post-commit hook will be installed' : 'No hook will be installed'}
              </span>
            </div>
            <span className="text-[11px] font-mono bg-purple-50 text-purple-700 px-2 py-0.5 rounded font-semibold">
              Suggest from {(automation.overrides?.review_flag_threshold ?? PRESET_VALUES[automation.preset]?.review ?? 0.6).toFixed(2)}
            </span>
          </div>
        </div>
      </div>

      {/* Launch Action */}
      <div className="pt-2">
        {documentsBlocked && (
          <div className="p-3 rounded-xl bg-amber-50 border border-amber-200 text-xs text-amber-900" role="alert">
            Launch is waiting on the plan: {documentsReasons.join('; ')}.
            <button type="button" onClick={() => onEditStep(4)} className="ml-2 underline font-semibold">Go to step 4</button>
          </div>
        )}
        <button
          type="button"
          onClick={onLaunch}
          disabled={isLaunching || !(basics.name || '').trim() || documentsBlocked}
          className="w-full py-3.5 px-6 rounded-2xl bg-purple-600 hover:bg-purple-700 active:bg-purple-800 text-white font-semibold text-sm shadow-md transition-all flex items-center justify-center gap-2.5 disabled:opacity-50"
        >
          {isLaunching ? (
            <>
              <Loader2 className="w-5 h-5 animate-spin" />
              <span>Setting up your project…</span>
            </>
          ) : (
            <>
              <Rocket className="w-5 h-5" />
              <span>Launch project</span>
            </>
          )}
        </button>
      </div>
    </div>
  );
};
