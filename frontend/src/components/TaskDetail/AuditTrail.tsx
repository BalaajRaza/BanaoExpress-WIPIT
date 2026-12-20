import React, { useState } from 'react';
import { AuditTrailItem } from '../../types';
import { 
  GitCommit, 
  Bot, 
  History,
  FileCode,
  CheckCircle2,
  Undo2,
  ExternalLink,
  ShieldCheck,
  Cpu
} from 'lucide-react';
import { WhyLink } from '../Explain/WhyPanel';
import { api } from '../../services/api';
import { StatusChange } from '../../utils/status';

interface AuditTrailProps {
  items: AuditTrailItem[];
  onUndoTransition?: (reconciliationId: string) => void;
  onInspectDiff?: (commitSha: string) => void;
}

export const AuditTrail: React.FC<AuditTrailProps> = ({ 
  items, 
  onUndoTransition,
  onInspectDiff 
}) => {
  const [revertingId, setRevertingId] = useState<string | null>(null);

  if (!items || items.length === 0) {
    return (
      <div className="p-6 rounded-2xl bg-slate-50 border border-slate-200/80 text-center space-y-2">
        <History className="w-8 h-8 text-slate-400 mx-auto" />
        <h4 className="text-xs font-semibold text-slate-700">No history yet</h4>
        <p className="text-[11px] text-slate-500 max-w-xs mx-auto">
          As developers commit code matching this task, WIPit records every suggested status change and its reasoning here.
        </p>
      </div>
    );
  }

  const handleUndo = async (reconciliationId: string) => {
    if (!confirm('Are you sure you want to revert this transition back to its prior status?')) {
      return;
    }
    setRevertingId(reconciliationId);
    try {
      await api.undoReconciliation(reconciliationId);
      if (onUndoTransition) {
        onUndoTransition(reconciliationId);
      }
    } catch (err: any) {
      alert(`Failed to undo transition: ${err.message || err}`);
    } finally {
      setRevertingId(null);
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <h4 className="text-xs font-semibold text-slate-700 flex items-center space-x-1.5">
          <History className="w-4 h-4 text-purple-600" />
          <span>Evidence Receipts & Audit Trail ({items.length})</span>
        </h4>
        <span className="text-[11px] font-semibold text-purple-700 bg-purple-50 px-2.5 py-0.5 rounded-full border border-purple-200 flex items-center space-x-1">
          <ShieldCheck className="w-3 h-3 text-purple-600" />
          <span>Verifiable Receipts</span>
        </span>
      </div>

      <div className="space-y-4">
        {items.map((item, idx) => {
          const confidencePct = Math.round(item.confidence_score * 100);
          const isHighConfidence = confidencePct >= 85;
          // F7: never invent a value. A missing stage-1 score is shown as "not available".
          const rawStage1 = item.stage1_score ?? item.evidence?.stage1_vector_score;
          const stage1Pct = typeof rawStage1 === 'number' && rawStage1 > 0 ? Math.round(rawStage1 * 100) : null;
          const isHumanOverride = item.evidence?.action === 'HUMAN_OVERRIDE' || item.reasoning.includes('Human Override');
          const touchedFiles = item.evidence?.touched_files || [];
          const matchedCriteria = item.evidence?.matched_criteria || [];

          return (
            <div
              key={item.reconciliation_id || idx}
              className={`p-4 rounded-2xl border shadow-xs space-y-3.5 transition-all ${
                isHumanOverride
                  ? 'bg-amber-50/40 border-amber-200'
                  : 'bg-white border-slate-200 hover:border-purple-200'
              }`}
            >
              {/* Header: Status transition & Confidence badge */}
              <div className="flex items-center justify-between flex-wrap gap-2">
                <StatusChange item={item} />

                <div className="flex items-center space-x-1.5">
                  <span
                    className={`px-2.5 py-0.5 rounded-full text-[11px] font-semibold border shadow-xs ${
                      isHighConfidence
                        ? 'bg-emerald-50 text-emerald-700 border-emerald-200'
                        : 'bg-amber-50 text-amber-700 border-amber-200'
                    }`}
                  >
                    {confidencePct}% match
                  </span>
                  <WhyLink decisionId={item.decision_id} />

                  {item.is_auto_applied && (
                    <span className="px-2 py-0.5 rounded-full text-[11px] font-semibold bg-purple-50 text-purple-700 border border-purple-200">
                      Auto-Applied
                    </span>
                  )}

                  {isHumanOverride && (
                    <span className="px-2 py-0.5 rounded-full text-[11px] font-semibold bg-amber-100 text-amber-800 border border-amber-300">
                      Human Override
                    </span>
                  )}
                </div>
              </div>

              {/* Commit Info Receipt */}
              <div className="p-2.5 rounded-xl bg-slate-50 border border-slate-200 flex items-center justify-between text-xs shadow-xs flex-wrap gap-2">
                <div className="flex items-center space-x-2 truncate">
                  <button
                    type="button"
                    onClick={() => onInspectDiff && onInspectDiff(item.commit_sha)}
                    className="flex items-center space-x-1 font-mono text-purple-700 hover:text-purple-900 font-semibold bg-white px-2 py-0.5 rounded border border-purple-200"
                    title="Click to inspect commit diff"
                  >
                    <GitCommit className="w-3.5 h-3.5" />
                    <span>{item.commit_sha.slice(0, 7)}</span>
                  </button>
                  {item.commit_message && (
                    <span className="text-slate-700 truncate font-medium">
                      "{item.commit_message}"
                    </span>
                  )}
                </div>
                <div className="flex items-center space-x-2 text-[11px] text-slate-400">
                  {item.commit_author && <span>by {item.commit_author}</span>}
                  {onInspectDiff && (
                    <button
                      type="button"
                      onClick={() => onInspectDiff(item.commit_sha)}
                      className="px-2 py-0.5 rounded-lg text-purple-700 hover:bg-purple-100/70 border border-purple-200 flex items-center space-x-1 font-semibold text-[11px]"
                    >
                      <ExternalLink className="w-2.5 h-2.5" />
                      <span>Diff</span>
                    </button>
                  )}
                </div>
              </div>

              {/* Touched Files Evidence */}
              {touchedFiles.length > 0 && (
                <div className="space-y-1">
                  <span className="text-[11px] font-semibold text-slate-500 flex items-center space-x-1">
                    <FileCode className="w-3 h-3 text-slate-400" />
                    <span>Touched Code Files ({touchedFiles.length})</span>
                  </span>
                  <div className="flex items-center space-x-1.5 flex-wrap gap-y-1">
                    {touchedFiles.map((file, fIdx) => (
                      <span
                        key={fIdx}
                        className="text-[11px] font-mono px-2 py-0.5 rounded-md bg-slate-100 text-slate-700 border border-slate-200 font-medium"
                      >
                        {file}
                      </span>
                    ))}
                  </div>
                </div>
              )}

              {/* Matched Acceptance Criteria Badges */}
              {matchedCriteria.length > 0 && (
                <div className="space-y-1">
                  <span className="text-[11px] font-semibold text-slate-500 flex items-center space-x-1">
                    <CheckCircle2 className="w-3 h-3 text-emerald-600" />
                    <span>Fulfilled Acceptance Criteria</span>
                  </span>
                  <div className="space-y-1">
                    {matchedCriteria.map((crit, cIdx) => (
                      <div
                        key={cIdx}
                        className="flex items-start space-x-1.5 p-1.5 rounded-lg bg-emerald-50/60 border border-emerald-200/80 text-[11px] text-emerald-900 font-medium"
                      >
                        <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600 shrink-0 mt-0.5" />
                        <span className="leading-snug">{crit}</span>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {/* Two-Stage Confidence Breakdown Meter */}
              <div className="p-2.5 rounded-xl bg-slate-50 border border-slate-200 space-y-1.5 text-[11px]">
                <div className="flex items-center justify-between text-slate-600 font-semibold text-[11px]">
                  <span className="flex items-center space-x-1">
                    <Cpu className="w-3 h-3 text-purple-600" />
                    <span>Two-Stage Confidence Breakdown</span>
                  </span>
                  <span className="font-mono text-purple-700">{confidencePct}% Total</span>
                </div>
                <div className="grid grid-cols-2 gap-2 pt-0.5">
                  <div>
                    <div className="flex justify-between text-[11px] text-slate-500 mb-0.5">
                      <span>Stage 1 Vector Match:</span>
                      <span className="font-mono font-semibold text-slate-700">{stage1Pct === null ? 'not available' : `${stage1Pct}%`}</span>
                    </div>
                    <div className="w-full bg-slate-200 h-1.5 rounded-full overflow-hidden">
                      <div
                        className="bg-purple-500 h-full rounded-full transition-all"
                        style={{ width: `${stage1Pct === null ? 0 : Math.min(stage1Pct, 100)}%` }}
                      />
                    </div>
                  </div>
                  <div>
                    <div className="flex justify-between text-[11px] text-slate-500 mb-0.5">
                      <span>Combined match score:</span>
                      <span className="font-mono font-semibold text-slate-700">{confidencePct}%</span>
                    </div>
                    <div className="w-full bg-slate-200 h-1.5 rounded-full overflow-hidden">
                      <div
                        className={`h-full rounded-full transition-all ${
                          isHighConfidence ? 'bg-emerald-500' : 'bg-amber-500'
                        }`}
                        style={{ width: `${Math.min(confidencePct, 100)}%` }}
                      />
                    </div>
                  </div>
                </div>
              </div>

              {/* AI Reasoning Rationale */}
              <div className="p-3 rounded-xl bg-purple-50/70 border border-purple-100 text-xs text-slate-700 space-y-1">
                <div className="flex items-center space-x-1.5 text-[11px] font-semibold text-purple-800">
                  <Bot className="w-3.5 h-3.5 text-purple-600" />
                  <span>Why this was suggested</span>
                </div>
                <p className="italic text-slate-700 leading-relaxed pl-5 font-normal">
                  "{item.reasoning}"
                </p>
              </div>

              {/* Footer: Date & Undo Transition Button */}
              <div className="flex items-center justify-between pt-1 border-t border-slate-100 text-[11px] text-slate-400">
                <span>{new Date(item.timestamp).toLocaleString()}</span>

                {!isHumanOverride && item.is_auto_applied && (
                  <button
                    type="button"
                    onClick={() => handleUndo(item.reconciliation_id)}
                    disabled={revertingId === item.reconciliation_id}
                    className="px-2.5 py-1 rounded-lg text-rose-600 hover:bg-rose-50 border border-rose-200 transition-colors flex items-center space-x-1 text-[11px] font-semibold disabled:opacity-50"
                    title="Safely revert this transition back to prior status"
                  >
                    <Undo2 className="w-3 h-3" />
                    <span>{revertingId === item.reconciliation_id ? 'Reverting...' : 'Undo Transition'}</span>
                  </button>
                )}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
};
