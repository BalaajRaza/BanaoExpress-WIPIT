import React, { useState } from 'react';
import {
  Bot,
  Sliders,
  Check,
  ChevronDown,
  ChevronUp,
  Eye,
  Anchor,
  Hand,
  Rocket,
} from 'lucide-react';
import { TrustLevel } from '../../types';
import { CloudConsent } from '../Explain/CloudConsent';

export type AutomationPreset = 'MANUAL' | 'CONSERVATIVE' | 'BALANCED' | 'AUTONOMOUS';

export interface Step5Data {
  /** How much WIPIT may do without you (improve02 §4.3). New projects: SHADOW. */
  trust_level: TrustLevel;
  preset: AutomationPreset;
  install_hook: boolean;
  /** Only values you changed from the preset; omitted values follow the preset. */
  overrides?: {
    auto_transition_threshold?: number;
    review_flag_threshold?: number;
    author_affinity_boost?: number;
  };
  cloud_documents_allowed?: boolean;
  cloud_commits_allowed?: boolean;
}

interface Step5AutomationProps {
  data: Step5Data;
  onChange: (updates: Partial<Step5Data>) => void;
  error?: string | null;
}

const TRUST_LEVELS: Array<{
  id: TrustLevel;
  title: string;
  badge: string;
  icon: React.ElementType;
  summary: string;
  rows: Array<[string, string]>;
}> = [
  {
    id: 'SHADOW',
    title: 'Shadow',
    badge: 'Recommended to start',
    icon: Eye,
    summary: 'WIPIT watches commits and suggests board updates. Cards with a suggestion wait in In Review until you accept it.',
    rows: [
      ['Code lands (→ In Review)', 'You approve'],
      ['Finish work (→ Done)', 'You approve'],
      ['Assignments', 'You approve'],
    ],
  },
  {
    id: 'ASSISTED',
    title: 'Assisted',
    badge: 'After WIPIT proves itself',
    icon: Hand,
    summary: 'Moving work to In Review when code lands happens automatically. Completion still needs you.',
    rows: [
      ['Code lands (→ In Review)', 'Automatic when confident'],
      ['Finish work (→ Done)', 'You approve'],
      ['Assignments', 'You approve'],
    ],
  },
  {
    id: 'AUTONOMOUS',
    title: 'Autonomous',
    badge: 'Maximum hands-off',
    icon: Rocket,
    summary: 'Confident updates on the default branch are applied automatically, including Done.',
    rows: [
      ['Code lands (→ In Review)', 'Automatic when confident'],
      ['Finish work (→ Done)', 'Automatic on default branch'],
      ['Assignments', 'You approve (always)'],
    ],
  },
];

// Must match backend/app/schemas/settings.py AUTOMATION_PRESETS.
export const PRESET_VALUES: Record<AutomationPreset, { auto: number; review: number; boost: number; label: string; hint: string }> = {
  MANUAL: { auto: 1.0, review: 0.6, boost: 0.1, label: 'Manual', hint: 'Never auto-apply, even in Assisted/Autonomous' },
  CONSERVATIVE: { auto: 0.92, review: 0.65, boost: 0.05, label: 'Conservative', hint: 'Only very strong matches' },
  BALANCED: { auto: 0.85, review: 0.6, boost: 0.1, label: 'Balanced', hint: 'Recommended' },
  AUTONOMOUS: { auto: 0.78, review: 0.55, boost: 0.15, label: 'Permissive', hint: 'More matches, more noise' },
};

export const Step5Automation: React.FC<Step5AutomationProps> = ({ data, onChange, error }) => {
  const [showAdvanced, setShowAdvanced] = useState(false);
  const preset = PRESET_VALUES[data.preset] || PRESET_VALUES.BALANCED;
  const effectiveAuto = data.overrides?.auto_transition_threshold ?? preset.auto;
  const effectiveReview = data.overrides?.review_flag_threshold ?? preset.review;
  const effectiveBoost = data.overrides?.author_affinity_boost ?? preset.boost;

  return (
    <div className="space-y-6 max-w-3xl mx-auto">
      <div>
        <h2 className="text-xl font-semibold text-slate-900 tracking-tight flex items-center gap-2">
          <Bot className="w-5 h-5 text-purple-600" />
          How much should WIPIT do on its own?
        </h2>
        <p className="text-sm text-slate-500 mt-1">
          Start in Shadow mode: WIPIT shows you what it would do and why. Once it has been right often enough,
          it will suggest moving up a level. You can change this at any time in project settings.
        </p>
      </div>

      {error && (
        <div className="p-3.5 bg-red-50 border border-red-200 text-red-700 text-xs rounded-xl">
          <span className="font-semibold">Error:</span> {error}
        </div>
      )}

      <div className="grid grid-cols-1 md:grid-cols-3 gap-3" role="radiogroup" aria-label="Trust level">
        {TRUST_LEVELS.map((level) => {
          const Icon = level.icon;
          const selected = data.trust_level === level.id;
          return (
            <button
              key={level.id}
              type="button"
              role="radio"
              aria-checked={selected}
              onClick={() => onChange({ trust_level: level.id })}
              className={`p-4 rounded-2xl text-left border transition-all flex flex-col gap-3 ${
                selected
                  ? 'border-purple-600 bg-purple-50/40 shadow-sm ring-2 ring-purple-600/10'
                  : 'border-slate-200 bg-white hover:border-slate-300 hover:bg-slate-50/50'
              }`}
            >
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <div className={`w-8 h-8 rounded-xl flex items-center justify-center ${selected ? 'bg-purple-600 text-white' : 'bg-slate-100 text-slate-600'}`}>
                    <Icon className="w-4 h-4" />
                  </div>
                  <div>
                    <div className="font-semibold text-sm text-slate-900 leading-tight">{level.title}</div>
                    <div className={`text-[11px] font-semibold ${selected ? 'text-purple-700' : 'text-slate-400'}`}>{level.badge}</div>
                  </div>
                </div>
                {selected && (
                  <span className="w-5 h-5 rounded-full bg-purple-600 text-white flex items-center justify-center">
                    <Check className="w-3 h-3 stroke-[3]" />
                  </span>
                )}
              </div>
              <p className="text-xs text-slate-500 leading-relaxed">{level.summary}</p>
              <dl className="text-[11px] space-y-1 pt-2 border-t border-slate-100">
                {level.rows.map(([what, who]) => (
                  <div key={what} className="flex justify-between gap-2">
                    <dt className="text-slate-500">{what}</dt>
                    <dd className={`font-semibold text-right ${who.startsWith('You') ? 'text-slate-700' : 'text-purple-700'}`}>{who}</dd>
                  </div>
                ))}
              </dl>
            </button>
          );
        })}
      </div>

      <p className="text-[11px] text-slate-500">
        In every mode: results from the fallback heuristic (when no AI model is available) are only ever suggested,
        task reassignment is never automatic, and every automatic change can be undone.
      </p>

      <CloudConsent
        documentsAllowed={!!data.cloud_documents_allowed}
        commitsAllowed={!!data.cloud_commits_allowed}
        onChange={(updates) => onChange(updates)}
      />

      <div className="bg-slate-50/60 p-4 rounded-2xl border border-slate-200">
        <label className="flex items-start gap-3 cursor-pointer">
          <input
            type="checkbox"
            checked={data.install_hook}
            onChange={(e) => onChange({ install_hook: e.target.checked })}
            className="rounded text-purple-600 focus:ring-purple-500 w-4 h-4 mt-0.5 shrink-0"
          />
          <div>
            <span className="text-xs font-semibold text-slate-900 flex items-center gap-1.5">
              <Anchor className="w-3.5 h-3.5 text-purple-600" />
              Install the Git post-commit hook (recommended)
            </span>
            <p className="text-xs text-slate-500 mt-0.5 leading-relaxed">
              Adds <code className="font-mono text-purple-700">.git/hooks/post-commit</code> so each commit reaches WIPIT
              immediately. It is marked verified once the first real commit arrives through it.
            </p>
          </div>
        </label>
      </div>

      <div className="border border-slate-200 rounded-2xl overflow-hidden bg-white">
        <button
          type="button"
          onClick={() => setShowAdvanced(!showAdvanced)}
          className="w-full p-3.5 flex items-center justify-between text-xs font-semibold text-slate-700 hover:bg-slate-50 transition-colors"
          aria-expanded={showAdvanced}
        >
          <span className="flex items-center gap-2">
            <Sliders className="w-4 h-4 text-purple-600" />
            Advanced: match thresholds ({preset.label})
          </span>
          {showAdvanced ? <ChevronUp className="w-4 h-4" /> : <ChevronDown className="w-4 h-4" />}
        </button>

        {showAdvanced && (
          <div className="p-4 bg-slate-50/50 border-t border-slate-100 space-y-4">
            <div className="flex flex-wrap gap-2">
              {(Object.keys(PRESET_VALUES) as AutomationPreset[]).map((id) => (
                <button
                  key={id}
                  type="button"
                  onClick={() => onChange({ preset: id, overrides: {} })}
                  className={`px-3 py-1.5 rounded-lg border text-xs font-semibold ${
                    data.preset === id ? 'border-purple-600 bg-purple-50 text-purple-800' : 'border-slate-200 bg-white text-slate-600 hover:bg-slate-50'
                  }`}
                  title={PRESET_VALUES[id].hint}
                >
                  {PRESET_VALUES[id].label}
                </button>
              ))}
            </div>

            {[
              { key: 'review_flag_threshold' as const, label: 'Suggest from match score', value: effectiveReview, min: 0.3, max: 0.95,
                help: 'Commits scoring at least this much against a task become suggestions in your Review Inbox.' },
              { key: 'auto_transition_threshold' as const, label: 'Auto-apply from match score', value: effectiveAuto, min: 0.5, max: 1.0,
                help: 'Used only in Assisted/Autonomous mode, for the moves those modes allow.' },
              { key: 'author_affinity_boost' as const, label: 'Author-is-assignee boost', value: effectiveBoost, min: 0, max: 0.3,
                help: "Extra weight when the commit's author is the task's assignee." },
            ].map((field) => (
              <div key={field.key}>
                <div className="flex justify-between text-xs font-semibold text-slate-700 mb-1">
                  <span>{field.label}</span>
                  <span className="font-mono text-purple-700">{field.value.toFixed(2)}</span>
                </div>
                <input
                  type="range"
                  min={field.min}
                  max={field.max}
                  step="0.01"
                  value={field.value}
                  onChange={(e) => onChange({ overrides: { ...data.overrides, [field.key]: parseFloat(e.target.value) } })}
                  className="w-full accent-purple-600 cursor-pointer"
                  aria-label={field.label}
                />
                <span className="text-[11px] text-slate-400">{field.help}</span>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
};
