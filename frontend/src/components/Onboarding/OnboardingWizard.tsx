import React, { useState, useEffect, useCallback } from 'react';
import { 
  X, 
  Sparkles, 
  FolderGit2, 
  Users, 
  Layers, 
  Bot, 
  Rocket, 
  ArrowLeft, 
  ArrowRight, 
  Check, 
  AlertCircle, 
  Save,
  RotateCcw
} from 'lucide-react';
import { 
  Project, 
  OnboardingLaunchRequest, 
  SystemReadiness,
  OnboardingRosterMember,
  OnboardingTaskItem
} from '../../types';
import { api } from '../../services/api';
import { Step1Basics, Step1Data } from './Step1Basics';
import { Step2Repository, Step2Data } from './Step2Repository';
import { Step3TeamRoster } from './Step3TeamRoster';
import { Step4Scope, ScopeMode } from './Step4Scope';
import { FlowStage } from '../Requirements/ScopeFlow';
import { PlanReadiness } from '../../types';
import { ApiError } from '../../services/api';
import { Step5Automation, Step5Data } from './Step5Automation';
import { Step6ReviewLaunch } from './Step6ReviewLaunch';

interface OnboardingWizardProps {
  isOpen: boolean;
  onClose: () => void;
  onProjectLaunched: (project: Project) => void;
}

const STEPS = [
  { id: 1, title: 'Basics', icon: Sparkles },
  { id: 2, title: 'Codebase', icon: FolderGit2 },
  { id: 3, title: 'Team', icon: Users },
  { id: 4, title: 'Backlog', icon: Layers },
  { id: 5, title: 'Automation', icon: Bot },
  { id: 6, title: 'Launch', icon: Rocket },
];

export const OnboardingWizard: React.FC<OnboardingWizardProps> = ({
  isOpen,
  onClose,
  onProjectLaunched
}) => {
  const [currentStep, setCurrentStep] = useState<number>(1);
  const [draftId, setDraftId] = useState<string | null>(null);
  // Step 4: documents flow (requirements + proposals live on the server, scoped to the draft)
  const [scopeMode, setScopeMode] = useState<ScopeMode>('LATER');
  const [scopeStage, setScopeStage] = useState<FlowStage>('DOCUMENTS');
  const [scopeReadiness, setScopeReadiness] = useState<PlanReadiness | null>(null);
  const [isSavingDraft, setIsSavingDraft] = useState(false);
  const [readiness, setReadiness] = useState<SystemReadiness | null>(null);
  // An online WIPit (wipit.dev) can't open folders on the visitor's computer; Step 2 explains that.
  const [hostedServer, setHostedServer] = useState(false);
  useEffect(() => { api.getAuthProviders().then((p) => setHostedServer(!!p.hosted)).catch(() => {}); }, []);

  // Form State
  const [basics, setBasics] = useState<Step1Data>({
    name: '',
    description: '',
    archetype: 'SAAS'
  });

  const [codebase, setCodebase] = useState<Step2Data>({
    mode: 'LOCAL',
    path_or_url: '',
    default_branch: 'main',
    tracked_branches: ['main'],
    init_if_missing: false,
    history_baseline: 'NONE',
    detected_stack: [],
    discovered_authors: []
  });

  const [roster, setRoster] = useState<OnboardingRosterMember[]>([]);
  const [backlog, setBacklog] = useState<OnboardingTaskItem[]>([]);

  const [automation, setAutomation] = useState<Step5Data>({
    trust_level: 'SHADOW',
    preset: 'BALANCED',
    install_hook: true,
    overrides: {},
  });

  // Step validation errors
  const [stepErrors, setStepErrors] = useState<Record<number, string | null>>({});
  const [isLaunching, setIsLaunching] = useState(false);
  const [launchError, setLaunchError] = useState<string | null>(null);
  const [launchWarnings, setLaunchWarnings] = useState<string[]>([]);

  // Load readiness and drafts on open
  useEffect(() => {
    if (!isOpen) return;

    // Check system readiness
    api.getReadiness()
      .then(setReadiness)
      .catch(console.error);

    // On a cloud-only server, cloud AI is on by default. Pre-tick both choices (shown in the AI-usage step, where
    // the PM can still switch them off) unless a choice was already made, e.g. in a restored draft.
    api.getHealth()
      .then((h) => {
        if (!h?.ai?.cloud_by_default) return;
        setAutomation((prev) => ({
          ...prev,
          cloud_documents_allowed: prev.cloud_documents_allowed ?? true,
          cloud_commits_allowed: prev.cloud_commits_allowed ?? true,
        }));
      })
      .catch(() => undefined);

    // Check for existing drafts
    api.getDrafts()
      .then((drafts) => {
        if (drafts && drafts.length > 0) {
          const draft = drafts[0];
          setDraftId(draft.id);
          setCurrentStep(draft.current_step || 1);
          if (draft.data) {
            if (draft.data.basics) setBasics((prev) => ({ ...prev, ...draft.data.basics }));
            if (draft.data.codebase) setCodebase((prev) => ({ ...prev, ...draft.data.codebase }));
            if (draft.data.roster) setRoster(draft.data.roster);
            if (draft.data.backlog) setBacklog(draft.data.backlog);
            if (draft.data.automation) setAutomation((prev) => ({ ...prev, trust_level: 'SHADOW', ...draft.data.automation }));
            if (draft.data.scope_mode) setScopeMode(draft.data.scope_mode);
            if (draft.data.scope_stage) setScopeStage(draft.data.scope_stage);
          }
        }
      })
      .catch(console.error);
  }, [isOpen]);

  // Review step: always show fresh plan readiness for the documents flow (gates the Launch button).
  useEffect(() => {
    if (currentStep === 6 && scopeMode === 'DOCUMENTS' && draftId) {
      api.getPlanReadiness({ draft_id: draftId }).then(setScopeReadiness).catch(() => setScopeReadiness(null));
    }
  }, [currentStep, scopeMode, draftId]);

  // Save draft helper
  const saveDraft = useCallback(async (step: number): Promise<string | null> => {
    try {
      setIsSavingDraft(true);
      const payload = {
        current_step: step,
        data: {
          basics,
          // Drafts are stored as plain JSON on the server: a repository token never goes in one.
          codebase: { ...codebase, access_token: undefined },
          roster,
          backlog,
          automation,
          scope_mode: scopeMode,
          scope_stage: scopeStage
        }
      };

      if (draftId) {
        await api.updateDraft(draftId, payload);
        return draftId;
      }
      const created = await api.createDraft(payload);
      setDraftId(created.id);
      return created.id;
    } catch (err) {
      console.warn('Could not auto-save project draft:', err);
      return draftId;
    } finally {
      setIsSavingDraft(false);
    }
  }, [draftId, basics, codebase, roster, backlog, automation, scopeMode, scopeStage]);

  // The documents flow needs a saved draft (with the current roster) before calling the server.
  const ensureDraft = useCallback(async (): Promise<string> => {
    const id = await saveDraft(4);
    if (!id) throw new Error('Could not save the onboarding draft. Check that the WIPIT server is running.');
    return id;
  }, [saveDraft]);

  // Discard draft & reset
  const handleResetDraft = async () => {
    if (draftId) {
      await api.deleteDraft(draftId).catch(console.error);
      setDraftId(null);
    }
    setBasics({ name: '', description: '', archetype: 'SAAS' });
    setCodebase({
      mode: 'LOCAL',
      path_or_url: '',
      default_branch: 'main',
      tracked_branches: ['main'],
      init_if_missing: false,
      history_baseline: 'NONE',
      detected_stack: [],
      discovered_authors: []
    });
    setRoster([]);
    setBacklog([]);
    setAutomation({
      trust_level: 'SHADOW',
      preset: 'BALANCED',
      install_hook: true,
      overrides: {},
    });
    setCurrentStep(1);
    setStepErrors({});
    setLaunchError(null);
  };

  // Step Validation before progressing
  const validateStep = (step: number): boolean => {
    setStepErrors(prev => ({ ...prev, [step]: null }));

    if (step === 1) {
      if (!(basics.name || '').trim()) {
        setStepErrors(prev => ({ ...prev, 1: 'Project name is required.' }));
        return false;
      }
    } else if (step === 2) {
      if (codebase.mode === 'LOCAL' && hostedServer) {
        setStepErrors(prev => ({ ...prev, 2: 'The online WIPit cannot open folders on your computer. Connect the repository by its URL, or choose "Connect Later".' }));
        return false;
      }
      if (codebase.mode === 'LOCAL' && !(codebase.path_or_url || '').trim()) {
        setStepErrors(prev => ({ ...prev, 2: 'Please specify a local folder path or select "Connect Later".' }));
        return false;
      }
      if (codebase.mode === 'REMOTE' && !(codebase.path_or_url || '').trim()) {
        setStepErrors(prev => ({ ...prev, 2: 'Please specify a valid remote Git URL.' }));
        return false;
      }
    }

    return true;
  };

  const handleNext = () => {
    if (!validateStep(currentStep)) return;
    const nextStep = Math.min(currentStep + 1, 6);
    setCurrentStep(nextStep);
    saveDraft(nextStep);
  };

  const handleBack = () => {
    const prevStep = Math.max(currentStep - 1, 1);
    setCurrentStep(prevStep);
    saveDraft(prevStep);
  };

  const handleJumpToStep = (step: number) => {
    if (step < currentStep || validateStep(currentStep)) {
      setCurrentStep(step);
      saveDraft(step);
    }
  };

  // Launch Project Handler
  const handleLaunch = async () => {
    setIsLaunching(true);
    setLaunchError(null);
    setLaunchWarnings([]);

    try {
      const launchReq: OnboardingLaunchRequest = {
        draft_id: draftId || undefined,
        basics: {
          name: (basics.name || '').trim(),
          description: (basics.description || '').trim() || undefined,
          archetype: basics.archetype
        },
        codebase: codebase.mode !== 'NONE' ? {
          path_or_url: (codebase.path_or_url || '').trim(),
          is_remote: codebase.mode === 'REMOTE',
          tracked_branches: codebase.tracked_branches,
          init_if_missing: codebase.init_if_missing,
          install_hook: automation.install_hook,
          history_baseline: codebase.history_baseline,
          access_token: codebase.mode === 'REMOTE' ? (codebase.access_token || '').trim() || undefined : undefined,
        } : undefined,
        roster: roster,
        backlog: scopeMode === 'DESCRIBE' ? backlog : [],
        automation: {
          preset: automation.preset,
          trust_level: automation.trust_level || 'SHADOW',
          overrides: automation.overrides,
          // Left out when the PM never chose, so the server's default applies (on for a cloud-only server).
          cloud_documents_allowed: automation.cloud_documents_allowed,
          cloud_commits_allowed: automation.cloud_commits_allowed,
        }
      };

      const res = await api.launchOnboarding(launchReq);
      if (res && res.project_id) {
        if (res.warnings && res.warnings.length > 0) {
          setLaunchWarnings(res.warnings);
        }

        // Fetch newly created project to return to caller
        const project = await api.getProject(res.project_id);
        onProjectLaunched(project);
      }
    } catch (err: any) {
      console.error('Onboarding launch error:', err);
      const detail = err.message || 'Failed to complete project onboarding.';
      setLaunchError(detail);

      // The server reports which step failed ({step, field, message}); jump there.
      const step = err instanceof ApiError ? Number(err.detail?.step) : NaN;
      if (step >= 1 && step <= 5) {
        setStepErrors(prev => ({ ...prev, [step]: detail }));
        setCurrentStep(step);
      }
    } finally {
      setIsLaunching(false);
    }
  };

  if (!isOpen) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-3 sm:p-6 bg-slate-900/50 overflow-y-auto" role="dialog" aria-modal="true" aria-label="New project">
      <div className="bg-paper rounded-2xl shadow-elevated w-full max-w-4xl overflow-hidden flex flex-col max-h-[92vh] my-auto">
        
        {/* Header */}
        <div className="px-6 sm:px-8 pt-6 pb-4 flex items-end justify-between gap-4 shrink-0">
          <div className="flex items-end gap-5 flex-wrap">
            <h1 className="text-[34px] sm:text-[40px] font-black tracking-[-0.035em] leading-[0.9] text-ink">
              New project
            </h1>
            <p className="text-[13.5px] text-slate-600 pb-0.5">
              Step {currentStep} of {STEPS.length}: <b className="text-ink">{STEPS[currentStep - 1]?.title}</b>
            </p>
          </div>

          <div className="flex items-center gap-3">
            {draftId && (
              <button
                type="button"
                onClick={handleResetDraft}
                className="text-xs text-slate-400 hover:text-red-600 flex items-center gap-1 font-medium transition-colors"
                title="Discard draft and reset"
              >
                <RotateCcw className="w-3.5 h-3.5" />
                <span>Reset</span>
              </button>
            )}

            <button
              onClick={onClose}
              className="p-2 text-slate-400 hover:text-slate-600 rounded-xl hover:bg-slate-100 transition-colors"
            >
              <X className="w-5 h-5" />
            </button>
          </div>
        </div>

        {/* System Readiness Banner (Non-intrusive) */}
        {readiness && !readiness.ready && (
          <div className="bg-amber-50 px-6 py-2 border-b border-amber-200 flex items-center justify-between text-xs text-amber-800 shrink-0">
            <div className="flex items-center gap-2">
              <AlertCircle className="w-4 h-4 text-amber-600 shrink-0" />
              <span>
                <strong>System Notice:</strong> {readiness.issues.join(' · ')}
              </span>
            </div>
          </div>
        )}

        {/* Step Progress Tracker */}
        <div className="px-6 sm:px-8 pb-4 border-b border-rule shrink-0">
          <div className="grid grid-cols-6 gap-1.5">
            {STEPS.map((step) => {
              const Icon = step.icon;
              const isPassed = step.id < currentStep;
              const isCurrent = step.id === currentStep;

              return (
                <button
                  key={step.id}
                  type="button"
                  onClick={() => handleJumpToStep(step.id)}
                  aria-current={isCurrent ? 'step' : undefined}
                  className="group text-left focus-visible:outline-offset-4"
                >
                  <span className={`block h-1 rounded-full transition-colors duration-300 ${
                    isPassed ? 'bg-ink' : isCurrent ? 'bg-violet-600' : 'bg-rule group-hover:bg-slate-300'}`} />
                  <span className="mt-2 flex items-center gap-1.5">
                    <span className={`mono text-[11px] ${isCurrent ? 'text-violet-700' : 'text-slate-500'}`}>
                      {isPassed ? <Check className="w-3.5 h-3.5 inline -mt-0.5 text-stage-task-text" /> : step.id}
                    </span>
                    <Icon className={`hidden sm:block w-3.5 h-3.5 ${isCurrent ? 'text-violet-600' : 'text-slate-400'}`} />
                    <span className={`text-[12.5px] truncate ${isCurrent ? 'font-bold text-ink' : isPassed ? 'font-semibold text-slate-700' : 'font-medium text-slate-500'}`}>
                      {step.title}
                    </span>
                  </span>
                </button>
              );
            })}
          </div>
        </div>

        {/* Step Content Area */}
        <div key={currentStep} className="p-6 sm:px-8 overflow-y-auto flex-1 bg-white animate-rise">
          {currentStep === 1 && (
            <Step1Basics
              data={basics}
              onChange={(upd) => setBasics(prev => ({ ...prev, ...upd }))}
              error={stepErrors[1]}
            />
          )}

          {currentStep === 2 && (
            <Step2Repository
              data={codebase}
              onChange={(upd) => setCodebase(prev => ({ ...prev, ...upd }))}
              error={stepErrors[2]}
            />
          )}

          {currentStep === 3 && (
            <Step3TeamRoster
              roster={roster}
              discoveredAuthors={codebase.discovered_authors}
              repoPath={codebase.mode === 'LOCAL' && codebase.path_or_url.trim() ? codebase.path_or_url.trim() : null}
              onChange={setRoster}
              error={stepErrors[3]}
            />
          )}

          {currentStep === 4 && (
            <Step4Scope
              mode={scopeMode}
              onModeChange={setScopeMode}
              draftId={draftId}
              ensureDraft={ensureDraft}
              roster={roster}
              archetype={basics.archetype}
              tasks={backlog}
              onTasksChange={setBacklog}
              onReadinessChange={setScopeReadiness}
              stage={scopeStage}
              onStageChange={setScopeStage}
              error={stepErrors[4]}
              onEditTeam={() => { setCurrentStep(3); saveDraft(3); }}
            />
          )}

          {currentStep === 5 && (
            <Step5Automation
              data={automation}
              onChange={(upd) => setAutomation(prev => ({ ...prev, ...upd }))}
              error={stepErrors[5]}
            />
          )}

          {currentStep === 6 && (
            <Step6ReviewLaunch
              basics={basics}
              codebase={codebase}
              roster={roster}
              backlog={backlog}
              automation={automation}
              scopeMode={scopeMode}
              readiness={scopeReadiness}
              onEditStep={(st) => setCurrentStep(st)}
              onLaunch={handleLaunch}
              isLaunching={isLaunching}
              launchError={launchError}
              launchWarnings={launchWarnings}
            />
          )}
        </div>

        {/* Sticky Footer */}
        <div className="px-6 py-4 border-t border-slate-100 bg-slate-50/70 flex items-center justify-between shrink-0">
          <div className="flex items-center gap-2">
            {currentStep > 1 && (
              <button
                type="button"
                onClick={handleBack}
                disabled={isLaunching}
                className="px-4 py-2 rounded-xl border border-slate-200 text-xs font-semibold text-slate-700 bg-white hover:bg-slate-50 transition-colors flex items-center gap-1.5"
              >
                <ArrowLeft className="w-3.5 h-3.5" />
                <span>Back</span>
              </button>
            )}

            {isSavingDraft && (
              <span className="text-[11px] text-slate-400 flex items-center gap-1 font-mono">
                <Save className="w-3 h-3 animate-spin" />
                Saving draft...
              </span>
            )}
          </div>

          <div className="flex items-center gap-2">
            {currentStep < 6 ? (
              <button
                type="button"
                onClick={handleNext}
                className="px-5 py-2.5 rounded-xl bg-purple-600 hover:bg-purple-700 active:bg-purple-800 text-white text-xs font-semibold shadow-2xs transition-colors flex items-center gap-1.5"
              >
                <span>Continue</span>
                <ArrowRight className="w-3.5 h-3.5" />
              </button>
            ) : null}
          </div>
        </div>

      </div>
    </div>
  );
};
