import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  Upload, ClipboardPaste, FileText, Loader2, AlertTriangle, ShieldAlert, ChevronDown, ChevronUp, Trash2,
  CheckCircle2, XCircle, ArrowRight,
} from 'lucide-react';
import { api, ApiError } from '../../services/api';
import { DocumentReport, DocumentSummary, IngestionRejection, WorkScope } from '../../types';
import { WhyLink } from '../Explain/WhyPanel';

interface DocumentsStageProps {
  scope: WorkScope | null;
  /** Create/save the scope (e.g. the onboarding draft) before the first upload. */
  ensureScope: () => Promise<WorkScope>;
  onContinue: () => void;
  onDescribeInstead?: () => void;
}

const STATUS_STYLE: Record<string, { label: string; cls: string }> = {
  PROCESSING: { label: 'Reading…', cls: 'bg-sky-50 text-sky-700 border-sky-200' },
  ACCEPTED: { label: 'Ready', cls: 'bg-emerald-50 text-emerald-700 border-emerald-200' },
  NEEDS_CONFIRMATION: { label: 'Needs your decision', cls: 'bg-amber-50 text-amber-800 border-amber-200' },
  REJECTED: { label: 'Not usable', cls: 'bg-red-50 text-red-700 border-red-200' },
  FAILED: { label: 'Failed', cls: 'bg-red-50 text-red-700 border-red-200' },
};

const ACCEPT = '.pdf,.docx,.md,.markdown,.txt';

export const DocumentsStage: React.FC<DocumentsStageProps> = ({ scope, ensureScope, onContinue, onDescribeInstead }) => {
  const [docs, setDocs] = useState<DocumentSummary[]>([]);
  const [rejections, setRejections] = useState<Array<IngestionRejection & { name: string }>>([]);
  const [busy, setBusy] = useState(false);
  const [pasteOpen, setPasteOpen] = useState(false);
  const [pasteText, setPasteText] = useState('');
  const [expanded, setExpanded] = useState<string | null>(null);
  const [report, setReport] = useState<DocumentReport | null>(null);
  // What each check said, kept apart so the message never blends the model's view with the rules' count.
  const [reasons, setReasons] = useState<Record<string, { model: string[]; rules: string[]; kind?: string }>>({});
  const fileInput = useRef<HTMLInputElement>(null);

  const refresh = useCallback(async () => {
    if (!scope) return;
    try {
      setDocs((await api.listDocuments(scope)).filter((d) => d.status !== 'REJECTED'));
    } catch {
      /* keep last state */
    }
  }, [scope]);

  useEffect(() => { refresh(); }, [refresh]);

  // Poll while documents are being classified in the background.
  useEffect(() => {
    if (!docs.some((d) => d.status === 'PROCESSING')) return;
    const t = setTimeout(refresh, 1500);
    return () => clearTimeout(t);
  }, [docs, refresh]);

  // Explain "doesn't look like a spec" with the classification decision's reasons.
  useEffect(() => {
    docs.filter((d) => d.status === 'NEEDS_CONFIRMATION' && d.decision_id && !reasons[d.id]).forEach((d) => {
      api.getDecision(d.decision_id!).then((dec) => {
        const kind = dec.output?.model?.category || dec.output?.category;
        setReasons((prev) => ({ ...prev, [d.id]: {
          model: (dec.output?.model?.reasons || []).slice(0, 2),
          rules: (dec.output?.heuristic_reasons || []).slice(0, 2),
          kind: kind && !['other', 'requirements'].includes(kind) ? String(kind).replace(/_/g, ' ') : undefined,
        } }));
      }).catch(() => undefined);
    });
  }, [docs, reasons]);

  const ingest = async (input: { file?: File; text?: string }, name: string) => {
    const target = scope || (await ensureScope());
    try {
      const doc = await api.uploadDocument(target, input);
      setDocs((prev) => [doc, ...prev.filter((d) => d.id !== doc.id)]);
    } catch (e) {
      if (e instanceof ApiError && e.status === 422 && e.detail?.code) {
        setRejections((prev) => [{ ...(e.detail as IngestionRejection), name }, ...prev]);
      } else {
        setRejections((prev) => [{ code: 'ERROR', message: e instanceof Error ? e.message : String(e), actions: [], name }, ...prev]);
      }
    }
  };

  const onFiles = async (files: FileList | null) => {
    if (!files?.length) return;
    setBusy(true);
    setRejections([]);
    try {
      for (const file of Array.from(files)) await ingest({ file }, file.name);
    } finally {
      setBusy(false);
      if (fileInput.current) fileInput.current.value = '';
      refresh();
    }
  };

  const onPaste = async () => {
    if (!pasteText.trim()) return;
    setBusy(true);
    setRejections([]);
    try {
      await ingest({ text: pasteText }, 'Pasted text');
      setPasteText('');
      setPasteOpen(false);
    } finally {
      setBusy(false);
      refresh();
    }
  };

  const toggleReport = async (doc: DocumentSummary) => {
    if (expanded === doc.id) { setExpanded(null); setReport(null); return; }
    setExpanded(doc.id);
    setReport(await api.getDocument(doc.id));
  };

  const toggleSection = async (sectionId: string, included: boolean) => {
    if (!report) return;
    await api.setDocumentSection(report.id, sectionId, included);
    setReport(await api.getDocument(report.id));
    refresh();
  };

  const confirm = async (doc: DocumentSummary, useAs: 'REQUIREMENTS' | 'CONTEXT') => {
    await api.confirmDocument(doc.id, useAs);
    refresh();
  };

  const remove = async (doc: DocumentSummary) => {
    await api.deleteDocument(doc.id);
    refresh();
  };

  const ready = docs.some((d) => d.status === 'ACCEPTED') && !docs.some((d) => d.status === 'PROCESSING' || d.status === 'NEEDS_CONFIRMATION');

  return (
    <div className="space-y-4">
      <div
        className="border-2 border-dashed border-slate-200 rounded-2xl p-6 text-center bg-slate-50/50"
        onDragOver={(e) => e.preventDefault()}
        onDrop={(e) => { e.preventDefault(); onFiles(e.dataTransfer.files); }}
      >
        <Upload className="w-7 h-7 text-purple-500 mx-auto mb-2" />
        <p className="text-sm font-semibold text-slate-800">Add your requirements documents</p>
        <p className="text-xs text-slate-500 mt-1">PDF, Word (.docx), Markdown or plain text · up to 20 MB / 200 pages each · several files are fine</p>
        <div className="mt-3 flex justify-center gap-2">
          <button type="button" onClick={() => fileInput.current?.click()} disabled={busy}
            className="px-3 py-1.5 rounded-xl bg-purple-600 hover:bg-purple-700 text-white text-xs font-semibold disabled:opacity-50 flex items-center gap-1.5">
            {busy ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <FileText className="w-3.5 h-3.5" />} Choose files
          </button>
          <button type="button" onClick={() => setPasteOpen((v) => !v)}
            className="px-3 py-1.5 rounded-xl border border-slate-200 bg-white text-xs font-semibold text-slate-700 flex items-center gap-1.5">
            <ClipboardPaste className="w-3.5 h-3.5" /> Paste text
          </button>
        </div>
        <input ref={fileInput} type="file" multiple accept={ACCEPT} className="hidden" onChange={(e) => onFiles(e.target.files)} />
      </div>

      {pasteOpen && (
        <div className="space-y-2">
          <textarea value={pasteText} onChange={(e) => setPasteText(e.target.value)} rows={8}
            placeholder="Paste your specification, user stories or requirements here…"
            className="w-full px-3 py-2 rounded-xl border border-slate-200 text-xs bg-white focus:outline-none focus:ring-2 focus:ring-purple-500/20" />
          <div className="flex justify-end">
            <button type="button" onClick={onPaste} disabled={busy || !pasteText.trim()}
              className="px-3 py-1.5 rounded-xl bg-purple-600 text-white text-xs font-semibold disabled:opacity-50">Add text</button>
          </div>
        </div>
      )}

      {rejections.map((r, i) => (
        <div key={i} className="p-3 rounded-xl border border-red-200 bg-red-50 text-xs space-y-2" role="alert">
          <div className="flex items-start gap-2 text-red-800">
            <XCircle className="w-4 h-4 shrink-0 mt-0.5" />
            <div><span className="font-semibold">{r.name}:</span> {r.message}</div>
          </div>
          <div className="flex flex-wrap gap-2 ml-6">
            {r.actions.includes('UPLOAD_ANOTHER') && (
              <button onClick={() => fileInput.current?.click()} className="px-2 py-1 rounded-lg bg-white border border-red-200 text-red-700 font-semibold">Upload another file</button>
            )}
            {r.actions.includes('UPLOAD_MULTIPLE') && (
              <button onClick={() => fileInput.current?.click()} className="px-2 py-1 rounded-lg bg-white border border-red-200 text-red-700 font-semibold">Upload parts</button>
            )}
            {r.actions.includes('PASTE_TEXT') && (
              <button onClick={() => setPasteOpen(true)} className="px-2 py-1 rounded-lg bg-white border border-red-200 text-red-700 font-semibold">Paste text instead</button>
            )}
            {r.actions.includes('DESCRIBE_PROJECT') && onDescribeInstead && (
              <button onClick={onDescribeInstead} className="px-2 py-1 rounded-lg bg-white border border-red-200 text-red-700 font-semibold">Describe your project instead</button>
            )}
          </div>
        </div>
      ))}

      <div className="space-y-2">
        {docs.map((doc) => {
          const st = STATUS_STYLE[doc.status] || STATUS_STYLE.PROCESSING;
          const cov = doc.coverage;
          return (
            <div key={doc.id} className="rounded-2xl border border-slate-200 bg-white">
              <div className="p-3 flex items-start justify-between gap-3">
                <div className="min-w-0">
                  <div className="flex items-center gap-2 text-sm font-semibold text-slate-900">
                    <FileText className="w-4 h-4 text-purple-600 shrink-0" />
                    <span className="truncate">{doc.filename || 'Pasted text'}</span>
                    <span className={`text-[11px] font-semibold px-2 py-0.5 rounded-full border ${st.cls}`}>
                      {doc.status === 'PROCESSING' && <Loader2 className="w-3 h-3 animate-spin inline mr-1" />}{st.label}
                    </span>
                    {doc.duplicate && <span className="text-[11px] text-slate-500">(already added: using the existing analysis)</span>}
                  </div>
                  <div className="text-[11px] text-slate-500 mt-1">
                    {doc.detected_label} · Read {cov.sections_total} of {cov.sections_total} sections · {cov.sections_used} analysed
                    {cov.sections_skipped.length > 0 && <> · {cov.sections_skipped.length} skipped as non-requirements ({cov.sections_skipped.slice(0, 3).join(', ')}{cov.sections_skipped.length > 3 ? '…' : ''})</>}
                  </div>
                  {doc.classification && (
                    <div className="text-[11px] text-slate-600 mt-1 flex items-center gap-2">
                      <span>
                        Classified as <strong>{doc.classification === 'PARTIAL' ? 'partially relevant (used as context)' : doc.classification === 'REQUIREMENTS' ? 'a requirements document' : 'not a specification'}</strong>
                        {doc.use_as === 'CONTEXT' && doc.classification !== 'PARTIAL' ? ' · used as context' : ''}
                      </span>
                      <WhyLink decisionId={doc.decision_id} onResolved={refresh} />
                    </div>
                  )}
                </div>
                <div className="flex items-center gap-1 shrink-0">
                  <button onClick={() => toggleReport(doc)} className="p-1.5 rounded-lg text-slate-500 hover:bg-slate-100" aria-label="Show sections">
                    {expanded === doc.id ? <ChevronUp className="w-4 h-4" /> : <ChevronDown className="w-4 h-4" />}
                  </button>
                  <button onClick={() => remove(doc)} className="p-1.5 rounded-lg text-slate-400 hover:text-red-600 hover:bg-red-50" aria-label="Remove document">
                    <Trash2 className="w-4 h-4" />
                  </button>
                </div>
              </div>

              {doc.injection_flags.length > 0 && (
                <div className="mx-3 mb-3 p-2.5 rounded-xl bg-amber-50 border border-amber-200 text-[11px] text-amber-900 flex gap-2">
                  <ShieldAlert className="w-4 h-4 shrink-0" />
                  <span>
                    {doc.injection_flags.length} passage{doc.injection_flags.length > 1 ? 's look' : ' looks'} like instructions aimed at an AI
                    (e.g. '{doc.injection_flags[0].excerpt.slice(0, 80)}'). WIPIT treats them as plain document text and won't follow them.
                  </span>
                </div>
              )}

              {doc.status === 'NEEDS_CONFIRMATION' && (
                <div className="mx-3 mb-3 p-3 rounded-xl bg-amber-50 border border-amber-200 text-xs space-y-2">
                  <div className="flex gap-2 text-amber-900">
                    <AlertTriangle className="w-4 h-4 shrink-0" />
                    <div className="space-y-1">
                      <p className="font-semibold">
                        {reasons[doc.id]?.kind
                          ? `This may not be a requirements document. It looks more like ${reasons[doc.id]!.kind}.`
                          : 'WIPIT is not sure this is a requirements document.'}
                      </p>
                      {reasons[doc.id]?.model.length ? (
                        <p><span className="font-medium">AI model:</span> {reasons[doc.id]!.model.join(' ')}</p>
                      ) : null}
                      {reasons[doc.id]?.rules.length ? (
                        <p><span className="font-medium">Rule-based check:</span> found {reasons[doc.id]!.rules.join('; ')}.</p>
                      ) : null}
                      <p>Choose how to use it: as background context, or as requirements anyway.</p>
                    </div>
                  </div>
                  <div className="flex flex-wrap gap-2 ml-6">
                    <button onClick={() => confirm(doc, 'CONTEXT')} className="px-2.5 py-1 rounded-lg bg-white border border-amber-300 font-semibold text-amber-900">Use as context only</button>
                    <button onClick={() => confirm(doc, 'REQUIREMENTS')} className="px-2.5 py-1 rounded-lg bg-white border border-amber-300 font-semibold text-amber-900">Continue anyway</button>
                    <button onClick={() => remove(doc)} className="px-2.5 py-1 rounded-lg bg-white border border-amber-300 font-semibold text-amber-900">Remove</button>
                  </div>
                </div>
              )}

              {expanded === doc.id && report && (
                <div className="border-t border-slate-100 p-3 space-y-1 max-h-72 overflow-y-auto">
                  {report.sections.map((s) => (
                    <label key={s.id} className="flex items-center gap-2 text-xs py-1">
                      <input type="checkbox" checked={s.included} onChange={(e) => toggleSection(s.id, e.target.checked)} />
                      <span className="font-medium text-slate-800 truncate">{s.heading || `Section ${s.ordinal + 1}`}</span>
                      <span className={`text-[11px] px-1.5 py-0.5 rounded border ${s.role === 'NON_REQUIREMENT' ? 'bg-slate-100 text-slate-500 border-slate-200' : s.role === 'CONTEXT' ? 'bg-sky-50 text-sky-700 border-sky-200' : 'bg-purple-50 text-purple-700 border-purple-200'}`}>
                        {s.role === 'NON_REQUIREMENT' ? 'skipped by default' : s.role.toLowerCase()}
                      </span>
                      <span className="ml-auto text-[11px] text-slate-400">{s.char_count.toLocaleString()} chars{s.page_start ? ` · p.${s.page_start}` : ''}</span>
                    </label>
                  ))}
                </div>
              )}
            </div>
          );
        })}
      </div>

      <div className="flex items-center justify-between pt-2">
        <span className="text-[11px] text-slate-500 flex items-center gap-1">
          {ready ? <><CheckCircle2 className="w-3.5 h-3.5 text-emerald-600" /> Documents are ready to analyse.</> : 'Add at least one document and resolve any that need a decision.'}
        </span>
        <button type="button" onClick={onContinue} disabled={!ready}
          className="px-4 py-2 rounded-xl bg-purple-600 hover:bg-purple-700 text-white text-xs font-semibold disabled:opacity-40 flex items-center gap-1.5">
          Continue <ArrowRight className="w-3.5 h-3.5" />
        </button>
      </div>
    </div>
  );
};
