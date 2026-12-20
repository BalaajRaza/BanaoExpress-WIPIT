import React, { useState } from 'react';
import { RotateCcw, X } from 'lucide-react';

interface Props {
  /** e.g. "Plan features again" */
  title: string;
  /** What running again replaces, shown as a warning. */
  replaces: string;
  /** Ready-made notes the PM can add with one click (e.g. sections no feature came from). */
  suggestions?: string[];
  confirmLabel: string;
  onRun: (guidance: string) => void;
  onCancel: () => void;
}

const MAX = 2000;

/** "Run again" with optional guidance for the model: what the last attempt missed, what to focus on. */
export const RerunPanel: React.FC<Props> = ({ title, replaces, suggestions = [], confirmLabel, onRun, onCancel }) => {
  const [text, setText] = useState('');
  const add = (s: string) => setText((t) => (t.trim() ? `${t.trim()}\n${s}` : s).slice(0, MAX));
  return (
    <section className="p-4 rounded-xl border border-purple-200 bg-purple-50/50 flex flex-col gap-2.5" aria-label={title}>
      <div className="flex items-start justify-between gap-2">
        <div>
          <h3 className="text-sm font-semibold text-slate-900">{title}</h3>
          <p className="text-xs text-slate-600 mt-0.5">{replaces}</p>
        </div>
        <button type="button" onClick={onCancel} aria-label="Cancel" className="p-1 rounded text-slate-500 hover:bg-white">
          <X className="w-4 h-4" />
        </button>
      </div>
      <label htmlFor="rerun-guidance" className="text-sm font-medium text-slate-800">
        Guidance for WIPit <span className="font-normal text-slate-500">(optional)</span>
      </label>
      <textarea id="rerun-guidance" rows={4} value={text} maxLength={MAX} onChange={(e) => setText(e.target.value)}
        placeholder={'What did the last attempt miss or get wrong? What should it focus on?\ne.g. "You missed distributor onboarding. Keep payments in Phase 2. Make features smaller."'}
        className="w-full px-3 py-2 rounded-lg border border-slate-300 bg-white text-sm placeholder:text-slate-400 focus:outline-none focus:ring-2 focus:ring-purple-500/20 focus:border-purple-500" />
      {suggestions.length > 0 && (
        <div className="flex flex-wrap gap-1.5" aria-label="Suggestions">
          {suggestions.slice(0, 6).map((s) => (
            <button key={s} type="button" onClick={() => add(s)}
              className="px-2 py-1 rounded-md border border-slate-200 bg-white text-[11px] text-slate-700 hover:border-purple-300 hover:text-purple-800 text-left">
              + {s}
            </button>
          ))}
        </div>
      )}
      <div className="flex items-center justify-between gap-2">
        <span className="text-[11px] text-slate-500">{text.length}/{MAX}</span>
        <div className="flex items-center gap-2">
          <button type="button" onClick={onCancel} className="px-3 py-1.5 rounded-lg text-sm text-slate-700 hover:bg-white">Cancel</button>
          <button type="button" onClick={() => onRun(text.trim())}
            className="px-3.5 py-1.5 rounded-lg bg-purple-600 hover:bg-purple-700 text-white text-sm font-medium flex items-center gap-1.5">
            <RotateCcw className="w-4 h-4" /> {confirmLabel}
          </button>
        </div>
      </div>
    </section>
  );
};
