import React, { useEffect, useState } from 'react';
import { AlertTriangle, Loader2, Pause } from 'lucide-react';
import { PlanEngine } from '../../types';

/** A model step in progress: what is happening and for how long. */
export const RunningNotice: React.FC<{
  label: string;
  hint?: string;
  startedAt: number | null;
  onPause?: () => void | Promise<void>;
  pauseLabel?: string;
}> = ({ label, hint, startedAt, onPause, pauseLabel = 'Pause' }) => {
  const [now, setNow] = useState(Date.now());
  const [pausing, setPausing] = useState(false);

  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(t);
  }, []);

  const seconds = startedAt ? Math.max(0, Math.round((now - startedAt) / 1000)) : 0;

  const handlePause = async () => {
    if (!onPause || pausing) return;
    setPausing(true);
    try {
      await onPause();
    } finally {
      setPausing(false);
    }
  };

  return (
    <div role="status" className="p-4 rounded-xl border border-purple-200 bg-purple-50 flex items-start justify-between gap-3">
      <div className="flex items-start gap-3">
        <Loader2 className="w-4 h-4 mt-0.5 animate-spin text-purple-700 shrink-0" />
        <div className="text-sm text-purple-900">
          <div className="font-medium">{label}</div>
          <div className="text-xs text-purple-800/80 mt-0.5">
            {hint || 'This usually takes under a minute.'} {seconds > 0 && `${seconds}s so far.`} You can leave this page; the work continues.
          </div>
        </div>
      </div>
      {onPause && (
        <button
          type="button"
          onClick={handlePause}
          disabled={pausing}
          aria-label="Pause execution"
          title="Pause execution so you can make changes or add documents"
          className="shrink-0 px-3 py-1.5 rounded-lg border border-purple-300 bg-white hover:bg-purple-100 text-purple-900 text-xs font-semibold flex items-center gap-1.5 transition-colors shadow-sm disabled:opacity-50"
        >
          {pausing ? <Loader2 className="w-3.5 h-3.5 animate-spin text-purple-700" /> : <Pause className="w-3.5 h-3.5 text-purple-700" />}
          <span>{pausing ? 'Pausing…' : pauseLabel}</span>
        </button>
      )}
    </div>
  );
};

export const ErrorNotice: React.FC<{ message: string; onDismiss?: () => void }> = ({ message, onDismiss }) => (
  <div role="alert" className="p-3 rounded-xl border border-rose-200 bg-rose-50 text-sm text-rose-800 flex items-start gap-2.5">
    <AlertTriangle className="w-4 h-4 mt-0.5 shrink-0" />
    <div className="flex-1">{message}</div>
    {onDismiss && <button type="button" onClick={onDismiss} className="text-xs font-medium underline">Dismiss</button>}
  </div>
);

/** Shown when a small local model did the work, since results will be rough. */
export const EngineNote: React.FC<{ engine?: PlanEngine }> = ({ engine }) => {
  if (!engine || !engine.model) return null;
  if (!engine.local) {
    return <p className="text-xs text-slate-500">Written by WIPit AI.</p>;
  }
  return (
    <div className="p-3 rounded-xl border border-amber-200 bg-amber-50 text-xs text-amber-900 flex items-start gap-2">
      <AlertTriangle className="w-3.5 h-3.5 mt-0.5 shrink-0" />
      <span>
        Cloud AI wasn't used for this step, so results may be rough. Allow cloud AI in the Understand step for better plans.
      </span>
    </div>
  );
};
