import React, { useEffect, useState } from 'react';
import { createPortal } from 'react-dom';
import {
  X,
  Bot,
  Cpu,
  AlertTriangle,
  FileCode2,
  GitCommit,
  ListChecks,
  Quote,
  Check,
  Undo2,
  Loader2,
  HelpCircle,
  CloudUpload,
} from 'lucide-react';
import { AIDecision, DecisionAction, DecisionSignal, DecisionSource } from '../../types';
import { api } from '../../services/api';
import { plainText, stripMarkdown } from '../../utils/plainText';
import { statusLabel } from '../../utils/status';

/** Plain language first, numbers second (improve02 §9.5). */
export function confidenceLabel(conf?: number | null): string {
  if (conf === null || conf === undefined) return 'No score';
  if (conf >= 0.85) return 'Very likely';
  if (conf >= 0.7) return 'Likely';
  if (conf >= 0.55) return 'Possible';
  return 'Unlikely';
}

const STATUS_LABEL: Record<string, { text: string; cls: string }> = {
  PROPOSED: { text: 'Suggested by WIPIT · awaiting you', cls: 'bg-amber-50 text-amber-800 border-amber-200' },
  APPLIED: { text: 'Applied automatically', cls: 'bg-sky-50 text-sky-800 border-sky-200' },
  ACCEPTED: { text: 'Accepted by you', cls: 'bg-emerald-50 text-emerald-800 border-emerald-200' },
  EDITED: { text: 'Edited by you', cls: 'bg-emerald-50 text-emerald-800 border-emerald-200' },
  REJECTED: { text: 'Rejected by you', cls: 'bg-slate-100 text-slate-700 border-slate-200' },
  UNDONE: { text: 'Undone', cls: 'bg-slate-100 text-slate-700 border-slate-200' },
  SUPERSEDED: { text: 'Superseded', cls: 'bg-slate-100 text-slate-600 border-slate-200' },
};

const SIGNAL_LABEL: Record<string, string> = {
  semantic_similarity: 'Semantic similarity',
  judge_verdict: 'Judge verdict',
  judge_self_rating: "Judge's self-rating",
  author_is_assignee: 'Author is assignee',
  criteria_addressed: 'Criteria addressed',
  files_in_expected_area: 'Files in expected area',
  judge_relatedness: 'Judge relatedness',
  task_key_referenced: 'Task key referenced',
  role_fit: 'Role fit',
  code_ownership: 'Code ownership',
  skill_match: 'Skill match',
  workload_headroom: 'Workload headroom',
  seniority_fit: 'Seniority fit',
  quote_verification: 'Quote found in document',
  requirement_language: 'Requirement language',
  model_classification: 'Model classification',
};

function humanize(name: string): string {
  return SIGNAL_LABEL[name] || name.replace(/_/g, ' ').replace(/^\w/, (c) => c.toUpperCase());
}

function decisionHeadline(d: AIDecision): string {
  const o = d.output || {};
  const subject = d.subject_label || o.title || o.task_title || 'this item';
  switch (d.kind) {
    case 'COMMIT_MATCH':
      return `Move "${subject}" from ${statusLabel(o.previous_status)} to ${statusLabel(o.recommended_status)}`.replace(/\s+/g, ' ');
    case 'ASSIGNMENT':
      return `Assign "${subject}" to ${o.assignee_name || 'nobody'}`;
    case 'DOC_CLASSIFICATION':
      return `Document classified as ${o.classification || 'unknown'}`;
    case 'REQUIREMENT_EXTRACTION':
      return `Requirement: ${plainText(o.statement || subject)}`;
    case 'TASK_DECOMPOSITION':
      return `Task: ${plainText(o.title || subject)}`;
    case 'RISK_FLAG':
      return o.summary || 'Risk detected';
    default:
      return o.summary || d.kind.replace(/_/g, ' ').toLowerCase();
  }
}

const SignalRow: React.FC<{ s: DecisionSignal }> = ({ s }) => {
  const available = s.value !== null && s.value !== undefined;
  const pct = available ? Math.max(0, Math.min(1, Number(s.value))) * 100 : 0;
  return (
    <div className="py-2 border-b border-slate-100 last:border-0">
      <div className="flex items-center gap-3 text-xs">
        <span className="w-40 shrink-0 font-semibold text-slate-800">{humanize(s.name)}</span>
        {available ? (
          <div className="flex-1 h-1.5 bg-slate-100 rounded-full overflow-hidden" aria-hidden>
            <div className="h-full bg-purple-500 rounded-full" style={{ width: `${pct}%` }} />
          </div>
        ) : (
          <span className="flex-1 text-slate-400 italic">not available</span>
        )}
        <span className="w-14 text-right font-mono text-slate-700">
          {available ? s.display || Number(s.value).toFixed(2) : '—'}
        </span>
        <span className="w-24 text-right font-mono text-[11px] text-slate-400">
          {s.weight !== null && s.weight !== undefined ? `× ${s.weight}` : 'not weighted'}
        </span>
      </div>
      {s.explanation && <p className="text-[11px] text-slate-500 mt-1 ml-0 sm:ml-[10.75rem]">{s.explanation}</p>}
    </div>
  );
};

const SourceRow: React.FC<{ src: DecisionSource }> = ({ src }) => {
  if (src.type === 'diff') {
    return (
      <div className="text-xs">
        <div className="flex items-center gap-1.5 font-mono text-slate-700">
          <FileCode2 className="w-3.5 h-3.5 text-purple-600 shrink-0" />
          <span className="truncate">{src.file}</span>
          {src.hunk_header && <span className="text-slate-400">{src.hunk_header}</span>}
        </div>
        {src.excerpt && (
          <pre className="mt-1 ml-5 p-2 bg-slate-900 text-slate-100 rounded-lg text-[11px] overflow-x-auto whitespace-pre">{src.excerpt}</pre>
        )}
      </div>
    );
  }
  if (src.type === 'doc') {
    const badge = src.verification === 'VERIFIED'
      ? { t: '✓ found verbatim', c: 'text-emerald-700 bg-emerald-50 border-emerald-200' }
      : src.verification === 'VERIFIED_FUZZY'
        ? { t: '≈ found (minor differences)', c: 'text-sky-700 bg-sky-50 border-sky-200' }
        : { t: '⚠ not found in document', c: 'text-amber-800 bg-amber-50 border-amber-200' };
    return (
      <div className="text-xs space-y-1">
        <div className="flex items-start gap-1.5 text-slate-700">
          <Quote className="w-3.5 h-3.5 text-purple-600 shrink-0 mt-0.5" />
          <span className="italic">"{stripMarkdown(src.quote)}"</span>
        </div>
        <div className="ml-5 flex items-center gap-2 text-[11px] text-slate-500">
          <span className={`px-1.5 py-0.5 rounded border ${badge.c}`}>{badge.t}</span>
          {src.label && <span>{src.label}</span>}
          {src.page && <span>page {src.page}</span>}
        </div>
      </div>
    );
  }
  const Icon = src.type === 'commit' ? GitCommit : ListChecks;
  return (
    <div className="flex items-center gap-1.5 text-xs text-slate-700">
      <Icon className="w-3.5 h-3.5 text-purple-600 shrink-0" />
      <span className="capitalize text-slate-400">{src.type}</span>
      <span className="truncate">{src.label || src.id}</span>
    </div>
  );
};

interface WhyPanelProps {
  decisionId: string;
  onClose: () => void;
  /** Called after Accept / Reject / Undo so the caller can refresh its data. */
  onResolved?: (decision: AIDecision) => void;
}

export const WhyPanel: React.FC<WhyPanelProps> = ({ decisionId, onClose, onResolved }) => {
  const [decision, setDecision] = useState<AIDecision | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<DecisionAction | null>(null);

  useEffect(() => {
    let alive = true;
    setDecision(null);
    setError(null);
    api.getDecision(decisionId)
      .then((d) => alive && setDecision(d))
      .catch((e) => alive && setError(e instanceof Error ? e.message : String(e)));
    return () => { alive = false; };
  }, [decisionId]);

  const act = async (action: DecisionAction) => {
    if (!decision) return;
    setBusy(action);
    setError(null);
    try {
      const updated = await api.resolveDecision(decision.id, { action });
      setDecision(updated);
      onResolved?.(updated);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(null);
    }
  };

  const isFallback = decision?.engine === 'HEURISTIC';
  const status = decision ? STATUS_LABEL[decision.status] || STATUS_LABEL.PROPOSED : null;
  const calibrated = decision?.calibration && (decision.calibration.sample_size ?? 0) >= 20;
  const canUndo = decision && ['APPLIED', 'ACCEPTED', 'EDITED'].includes(decision.status) && decision.kind === 'COMMIT_MATCH';

  return (
    <div className="fixed inset-0 z-[60] flex justify-end" role="dialog" aria-modal="true" aria-label="Why was this suggested?">
      <div className="absolute inset-0 bg-slate-900/30" onClick={onClose} />
      <aside className="relative w-full max-w-xl h-full bg-white shadow-2xl border-l border-slate-200 flex flex-col">
        <header className="p-5 border-b border-slate-200 flex items-start justify-between gap-3">
          <div>
            <h2 className="text-base font-semibold text-slate-900">Why was this suggested?</h2>
            {decision && (
              <div className="mt-2 flex flex-wrap items-center gap-1.5 text-[11px]">
                {isFallback ? (
                  <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full border bg-amber-50 text-amber-800 border-amber-200 font-semibold">
                    <AlertTriangle className="w-3 h-3" /> Fallback (no AI model)
                  </span>
                ) : decision.engine === 'DETERMINISTIC' ? (
                  <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full border bg-slate-50 text-slate-700 border-slate-200 font-semibold">
                    <Cpu className="w-3 h-3" /> Rule-based (no AI)
                  </span>
                ) : (
                  <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full border bg-purple-50 text-purple-800 border-purple-200 font-semibold">
                    <Bot className="w-3 h-3" /> AI
                  </span>
                )}
                {decision.prompt_id && (
                  <span className="px-2 py-0.5 rounded-full border bg-slate-50 text-slate-600 border-slate-200 font-mono">
                    {decision.prompt_id} v{decision.prompt_version}
                  </span>
                )}
                {decision.data_egress && (
                  <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full border bg-rose-50 text-rose-700 border-rose-200 font-semibold">
                    <CloudUpload className="w-3 h-3" /> Sent to cloud provider
                  </span>
                )}
              </div>
            )}
          </div>
          <button onClick={onClose} className="p-1.5 rounded-lg text-slate-400 hover:text-slate-700 hover:bg-slate-100" aria-label="Close">
            <X className="w-4 h-4" />
          </button>
        </header>

        <div className="flex-1 overflow-y-auto p-5 space-y-5">
          {!decision && !error && (
            <div className="flex items-center gap-2 text-sm text-slate-500"><Loader2 className="w-4 h-4 animate-spin" /> Loading explanation…</div>
          )}
          {error && <div className="p-3 text-xs rounded-xl bg-red-50 border border-red-200 text-red-700">{error}</div>}

          {decision && (
            <>
              <section className="space-y-2">
                <p className="text-sm font-semibold text-slate-900">{decisionHeadline(decision)}</p>
                {status && (
                  <span className={`inline-block text-[11px] font-semibold px-2 py-0.5 rounded-full border ${status.cls}`}>{status.text}</span>
                )}
                {decision.output?.gate_reason && (
                  <p className="text-xs text-slate-600">{decision.output.gate_reason}</p>
                )}
                {decision.output?.reasoning && (
                  <p className="text-xs text-slate-500 italic">“{decision.output.reasoning}”</p>
                )}
              </section>

              {decision.confidence !== null && decision.confidence !== undefined && (
                <section className="p-3 rounded-xl bg-slate-50 border border-slate-200 text-xs space-y-1">
                  <div className="font-semibold text-slate-800">
                    {confidenceLabel(decision.confidence)} ({decision.confidence.toFixed(2)})
                  </div>
                  <div className="text-slate-500">
                    {calibrated
                      ? `When WIPIT scored ${decision.calibration!.bucket}, you agreed ${Math.round((decision.calibration!.agreement_rate ?? 0) * 100)}% of the time (${decision.calibration!.sample_size} decisions).`
                      : `Not yet calibrated against your past decisions${decision.calibration?.sample_size !== undefined ? ` (n = ${decision.calibration.sample_size})` : ''}. Treat this score as a rough guide.`}
                  </div>
                  {decision.confidence_method && (
                    <div className="text-[11px] text-slate-400 font-mono">method: {decision.confidence_method}</div>
                  )}
                </section>
              )}

              {decision.signals.length > 0 && (
                <section>
                  <h3 className="text-xs font-semibold text-slate-500 mb-1">Signals</h3>
                  <div>{decision.signals.map((s) => <SignalRow key={s.name} s={s} />)}</div>
                </section>
              )}

              {decision.sources.length > 0 && (
                <section>
                  <h3 className="text-xs font-semibold text-slate-500 mb-2">Evidence</h3>
                  <div className="space-y-2">{decision.sources.map((src, i) => <SourceRow key={i} src={src} />)}</div>
                </section>
              )}

              {decision.alternatives.length > 0 && (
                <section>
                  <h3 className="text-xs font-semibold text-slate-500 mb-2">Alternatives considered</h3>
                  <ul className="space-y-1 text-xs text-slate-600">
                    {decision.alternatives.map((a, i) => (
                      <li key={i} className="flex justify-between gap-2">
                        <span className="truncate">{a.title || a.name || a.option || a.task_id}</span>
                        <span className="font-mono text-slate-400 shrink-0">
                          {a.score !== undefined ? Number(a.score).toFixed(2) : a.similarity !== undefined ? `similarity ${Number(a.similarity).toFixed(2)}` : ''}
                          {a.why_not ? ` · ${a.why_not}` : ''}
                        </span>
                      </li>
                    ))}
                  </ul>
                </section>
              )}

              {decision.human_note && (
                <section className="text-xs text-slate-600">
                  <span className="font-semibold">Your note:</span> {decision.human_note}
                </section>
              )}

              <section className="flex items-start gap-2 p-3 rounded-xl bg-purple-50/50 border border-purple-100 text-[11px] text-slate-600">
                <HelpCircle className="w-3.5 h-3.5 text-purple-600 shrink-0 mt-0.5" />
                <span>
                  Each signal is measured separately and combined into the score. "Not available" means WIPIT had no data for
                  it, so it didn't count. In Shadow mode nothing is marked Done until you accept.
                </span>
              </section>
            </>
          )}
        </div>

        {decision && (decision.status === 'PROPOSED' || canUndo) && (
          <footer className="p-4 border-t border-slate-200 flex justify-end gap-2">
            {decision.status === 'PROPOSED' ? (
              <>
                <button
                  onClick={() => act('REJECT')}
                  disabled={!!busy}
                  className="px-3 py-1.5 rounded-xl border border-slate-200 text-xs font-semibold text-slate-700 hover:bg-red-50 hover:text-red-700 hover:border-red-200 disabled:opacity-50 flex items-center gap-1"
                >
                  {busy === 'REJECT' ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <X className="w-3.5 h-3.5" />} Reject
                </button>
                <button
                  onClick={() => act('ACCEPT')}
                  disabled={!!busy}
                  className="px-4 py-1.5 rounded-xl bg-purple-600 hover:bg-purple-700 text-white text-xs font-semibold disabled:opacity-50 flex items-center gap-1"
                >
                  {busy === 'ACCEPT' ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Check className="w-3.5 h-3.5" />} Accept
                </button>
              </>
            ) : (
              <button
                onClick={() => act('UNDO')}
                disabled={!!busy}
                className="px-3 py-1.5 rounded-xl border border-slate-200 text-xs font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-50 flex items-center gap-1"
              >
                {busy === 'UNDO' ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Undo2 className="w-3.5 h-3.5" />} Undo
              </button>
            )}
          </footer>
        )}
      </aside>
    </div>
  );
};

/** Small "Why?" link that opens the panel for a decision. */
export const WhyLink: React.FC<{
  decisionId?: string | null;
  label?: string;
  className?: string;
  onResolved?: (decision: AIDecision) => void;
}> = ({ decisionId, label = 'Why?', className = '', onResolved }) => {
  const [open, setOpen] = useState(false);
  if (!decisionId) return null;
  return (
    <>
      <button
        type="button"
        onClick={(e) => { e.stopPropagation(); setOpen(true); }}
        className={`inline-flex items-center gap-0.5 text-[11px] font-semibold text-purple-700 hover:text-purple-900 hover:underline ${className}`}
      >
        <HelpCircle className="w-3 h-3" /> {label}
      </button>
      {open && createPortal(
        // Stop clicks inside the panel from reaching clickable parents (e.g. a task card).
        <div onClick={(e) => e.stopPropagation()} onMouseDown={(e) => e.stopPropagation()}>
          <WhyPanel decisionId={decisionId} onClose={() => setOpen(false)} onResolved={onResolved} />
        </div>,
        document.body
      )}
    </>
  );
};
