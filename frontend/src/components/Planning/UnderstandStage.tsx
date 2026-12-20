import React, { useEffect, useMemo, useState } from 'react';
import { ArrowLeft, ArrowRight, CheckCircle2, Loader2, MessageSquareReply, RotateCcw, X } from 'lucide-react';
import { api } from '../../services/api';
import { PlanBrief, WorkScope } from '../../types';
import { PlanState } from './usePlan';
import { EngineNote, ErrorNotice, RunningNotice } from './StepStatus';

interface Props {
  scope: WorkScope;
  plan: PlanState;
  onBack: () => void;
  onContinue: () => void;
}

const lines = (v: string) => v.split('\n').map((x) => x.trim()).filter(Boolean);
const commas = (v: string) => v.split(',').map((x) => x.trim()).filter(Boolean);

/** Step 1: WIPit reads every document and writes a short brief the PM corrects before anything is planned. */
export const UnderstandStage: React.FC<Props> = ({ scope, plan, onBack, onContinue }) => {
  const info = plan.snapshot?.plan || null;
  const brief = (info?.brief && 'summary' in info.brief ? info.brief : null) as PlanBrief | null;
  const [gemini, setGemini] = useState<{ configured: boolean; model?: string | null } | null>(null);
  const [draft, setDraft] = useState<PlanBrief | null>(null);
  const [saving, setSaving] = useState(false);
  const [wasPaused, setWasPaused] = useState(false);
  // Answers to the questions the document leaves open, keyed by the question text.
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [answering, setAnswering] = useState(false);
  const [answerResult, setAnswerResult] = useState<{ changed: string[]; note: string | null; count: number } | null>(null);

  useEffect(() => {
    api.getAIProviders()
      .then((ps) => {
        const g = ps.find((p) => !p.is_local);
        setGemini(g ? { configured: g.configured, model: g.model } : { configured: false });
      })
      .catch(() => setGemini({ configured: false }));
  }, []);
  useEffect(() => { setDraft(brief ? JSON.parse(JSON.stringify(brief)) : null); }, [info?.brief]); // eslint-disable-line react-hooks/exhaustive-deps

  const cloudAllowed = info ? info.cloud_allowed : true;
  const read = () => {
    setWasPaused(false);
    plan.start('understand', () => api.startUnderstand(scope));
  };
  const handlePause = async () => {
    setWasPaused(true);
    await plan.pause();
  };
  const toggleCloud = async (allowed: boolean) => {
    await api.setPlanCloud(scope, allowed);
    await plan.reload();
  };
  const dirty = useMemo(() => JSON.stringify(draft) !== JSON.stringify(brief), [draft, brief]);

  const confirm = async () => {
    if (!draft) return;
    setSaving(true);
    try {
      await api.updateBrief(scope, draft as unknown as Record<string, unknown>, true);
      await plan.reload();
      onContinue();
    } catch (e) {
      plan.setError(e instanceof Error ? e.message : String(e));
    } finally {
      setSaving(false);
    }
  };

  const typedAnswers = (draft?.open_questions || [])
    .map((q) => ({ question: q, answer: (answers[q] || '').trim() }))
    .filter((a) => a.answer);
  const applyAnswers = async () => {
    if (!typedAnswers.length || !draft) return;
    setAnswering(true);
    setAnswerResult(null);
    try {
      // Unsaved edits above are saved first, so the update starts from what the PM sees.
      if (dirty) await api.updateBrief(scope, draft as unknown as Record<string, unknown>, false);
      const res = await api.answerPlanQuestions(scope, typedAnswers);
      setAnswers({});
      setAnswerResult({ changed: res.changed, note: res.note, count: typedAnswers.length });
      await plan.reload();
    } catch (e) {
      plan.setError(e instanceof Error ? e.message : String(e));
    } finally {
      setAnswering(false);
    }
  };

  const set = <K extends keyof PlanBrief>(k: K, v: PlanBrief[K]) => setDraft((d) => (d ? { ...d, [k]: v } : d));

  return (
    <div className="flex flex-col gap-4">
      <div>
        <h2 className="font-display text-lg font-semibold text-slate-900">What WIPit understood</h2>
        <p className="text-sm text-slate-600 mt-1">
          Before planning anything, WIPit reads all your documents and sums up the product. Correct anything it got wrong:
          every later step builds on this.
        </p>
      </div>

      {gemini?.configured ? (
        <label className="flex items-start gap-2.5 p-3 rounded-xl border border-slate-200 bg-white text-sm text-slate-700">
          <input type="checkbox" className="mt-0.5 accent-purple-600" checked={cloudAllowed}
            onChange={(e) => toggleCloud(e.target.checked)} disabled={!!plan.running} />
          <span>
            <span className="font-medium text-slate-900">Read documents with cloud AI</span>
            <span className="block text-xs text-slate-500 mt-0.5">
              Your documents are sent to the AI service to be read. Turning this off makes results much less accurate.
            </span>
          </span>
        </label>
      ) : gemini && (
        <div className="p-3 rounded-xl border border-amber-200 bg-amber-50 text-xs text-amber-900">
          Cloud AI isn't available right now, so results will be rough. Try again in a few minutes.
        </div>
      )}

      {plan.error && <ErrorNotice message={plan.error} onDismiss={() => plan.setError(null)} />}
      {plan.running === 'understand' && (
        <RunningNotice
          label="Reading your documents"
          hint="Long documents can take a minute or two."
          startedAt={plan.startedAt}
          onPause={handlePause}
        />
      )}

      {brief && wasPaused && plan.running !== 'understand' && (
        <div className="p-3 rounded-xl border border-amber-200 bg-amber-50 text-xs text-amber-900 flex items-center justify-between">
          <span>Reading paused. Your existing summary was preserved.</span>
          <button type="button" onClick={() => setWasPaused(false)} className="text-xs font-medium underline">Dismiss</button>
        </div>
      )}

      {wasPaused && !brief && plan.running !== 'understand' && (
        <div className="p-6 rounded-xl border border-dashed border-amber-300 bg-amber-50/60 text-center">
          <p className="text-sm font-semibold text-amber-900">Reading documents paused.</p>
          <p className="text-xs text-amber-800 mt-1 max-w-md mx-auto">
            You can go back to Documents to add more files or adjust details, or resume reading when you're ready.
          </p>
          <div className="mt-4 flex items-center justify-center gap-3">
            <button
              type="button"
              onClick={onBack}
              className="px-3.5 py-2 rounded-lg border border-slate-300 bg-white hover:bg-slate-50 text-slate-700 text-sm font-medium flex items-center gap-1.5"
            >
              <ArrowLeft className="w-4 h-4" /> Go to Documents
            </button>
            <button
              type="button"
              onClick={read}
              className="px-4 py-2 rounded-lg bg-purple-600 hover:bg-purple-700 text-white text-sm font-medium"
            >
              Resume reading
            </button>
          </div>
        </div>
      )}

      {!brief && !wasPaused && plan.running !== 'understand' && (
        <div className="p-6 rounded-xl border border-dashed border-slate-300 bg-white text-center">
          <p className="text-sm text-slate-600">Nothing read yet.</p>
          <button type="button" onClick={read}
            className="mt-3 px-4 py-2 rounded-lg bg-purple-600 hover:bg-purple-700 text-white text-sm font-medium">
            Read documents
          </button>
        </div>
      )}

      {draft && plan.running !== 'understand' && (
        <div className="flex flex-col gap-4">
          <EngineNote engine={info?.brief_engine} />
          <section className="p-4 rounded-xl border border-slate-200 bg-white flex flex-col gap-3">
            <label className="text-sm font-medium text-slate-700" htmlFor="brief-name">Product name</label>
            <input id="brief-name" value={draft.product_name} onChange={(e) => set('product_name', e.target.value)}
              className="px-3 py-2 rounded-lg border border-slate-300 text-sm" />
            <label className="text-sm font-medium text-slate-700" htmlFor="brief-summary">Summary</label>
            <textarea id="brief-summary" rows={4} value={draft.summary} onChange={(e) => set('summary', e.target.value)}
              className="px-3 py-2 rounded-lg border border-slate-300 text-sm leading-relaxed" />
            <div className="grid sm:grid-cols-2 gap-3">
              <div>
                <label className="text-sm font-medium text-slate-700" htmlFor="brief-aud">Who it's for</label>
                <input id="brief-aud" value={draft.audience.join(', ')} onChange={(e) => set('audience', commas(e.target.value))}
                  className="mt-1.5 w-full px-3 py-2 rounded-lg border border-slate-300 text-sm" />
              </div>
              <div>
                <label className="text-sm font-medium text-slate-700" htmlFor="brief-plat">Platforms</label>
                <input id="brief-plat" value={draft.platforms.join(', ')} onChange={(e) => set('platforms', commas(e.target.value))}
                  className="mt-1.5 w-full px-3 py-2 rounded-lg border border-slate-300 text-sm" />
              </div>
            </div>
          </section>

          <section className="p-4 rounded-xl border border-slate-200 bg-white">
            <h3 className="text-sm font-semibold text-slate-900">What it does ({draft.capabilities.length})</h3>
            <ul className="mt-2 flex flex-col divide-y divide-slate-100">
              {draft.capabilities.map((c, i) => (
                <li key={`${c.name}-${i}`} className="py-2 flex items-start gap-2 text-sm">
                  <div className="flex-1">
                    <span className="font-medium text-slate-900">{c.name}</span>
                    {c.description && <span className="text-slate-600">: {c.description}</span>}
                  </div>
                  <button type="button" aria-label={`Remove ${c.name}`} title="Remove"
                    onClick={() => set('capabilities', draft.capabilities.filter((_, j) => j !== i))}
                    className="p-1 rounded text-slate-400 hover:text-rose-600 hover:bg-rose-50">
                    <X className="w-3.5 h-3.5" />
                  </button>
                </li>
              ))}
            </ul>
          </section>

          <section className="grid sm:grid-cols-2 gap-3">
            <div className="p-4 rounded-xl border border-slate-200 bg-white">
              <label className="text-sm font-semibold text-slate-900" htmlFor="brief-cons">Technical rules and constraints</label>
              <p className="text-xs text-slate-500 mt-0.5">One per line. These become notes on features, not tasks of their own.</p>
              <textarea id="brief-cons" rows={6} value={draft.constraints.join('\n')}
                onChange={(e) => set('constraints', lines(e.target.value))}
                className="mt-2 w-full px-3 py-2 rounded-lg border border-slate-300 text-sm" />
            </div>
            <div className="p-4 rounded-xl border border-slate-200 bg-white">
              <label className="text-sm font-semibold text-slate-900" htmlFor="brief-oos">Not part of this project</label>
              <p className="text-xs text-slate-500 mt-0.5">One per line.</p>
              <textarea id="brief-oos" rows={6} value={draft.out_of_scope.join('\n')}
                onChange={(e) => set('out_of_scope', lines(e.target.value))}
                className="mt-2 w-full px-3 py-2 rounded-lg border border-slate-300 text-sm" />
            </div>
          </section>

          {answerResult && (
            <div role="status" className="p-3 rounded-xl border border-emerald-200 bg-emerald-50 text-sm text-emerald-900 flex items-start gap-2">
              <CheckCircle2 className="w-4 h-4 mt-0.5 shrink-0 text-emerald-600" />
              <div className="flex-1">
                {answerResult.note ? answerResult.note
                  : answerResult.changed.length
                    ? <>Applied {answerResult.count} answer{answerResult.count === 1 ? '' : 's'}. Updated: {answerResult.changed.join(', ')}. Check the changes above.</>
                    : <>Saved {answerResult.count} answer{answerResult.count === 1 ? '' : 's'}. Nothing above needed to change; the next steps will plan with {answerResult.count === 1 ? 'it' : 'them'}.</>}
              </div>
              <button type="button" onClick={() => setAnswerResult(null)} aria-label="Dismiss" className="p-0.5 rounded hover:bg-emerald-100">
                <X className="w-3.5 h-3.5" />
              </button>
            </div>
          )}

          {draft.open_questions.length > 0 && (
            <section className="p-4 rounded-xl border border-amber-200 bg-amber-50/60" aria-labelledby="open-q-title">
              <h3 id="open-q-title" className="text-sm font-semibold text-amber-900">Questions the document leaves open</h3>
              <p className="text-xs text-amber-900/80 mt-0.5">
                Answer the ones you can. WIPit updates the summary to match and plans the next steps with your answers.
                Leave a question empty if it isn't decided yet.
              </p>
              <ol className="mt-3 flex flex-col gap-3">
                {draft.open_questions.map((q, i) => (
                  <li key={q} className="flex flex-col gap-1.5">
                    <label htmlFor={`open-q-${i}`} className="text-sm text-amber-950 font-medium leading-snug">{i + 1}. {q}</label>
                    <textarea id={`open-q-${i}`} rows={2} value={answers[q] || ''} disabled={answering}
                      onChange={(e) => setAnswers((a) => ({ ...a, [q]: e.target.value }))}
                      placeholder="Your answer, e.g. the decision and any detail that matters for planning"
                      className="w-full px-3 py-2 rounded-lg border border-amber-200 bg-white text-sm placeholder:text-slate-400 focus:outline-none focus:ring-2 focus:ring-purple-500/20 focus:border-purple-500" />
                  </li>
                ))}
              </ol>
              <div className="mt-3 flex items-center justify-end gap-2">
                {answering && <span className="text-xs text-amber-900/80">Updating the summary with your answers…</span>}
                <button type="button" onClick={applyAnswers} disabled={!typedAnswers.length || answering || !!plan.running}
                  className="px-3.5 py-2 rounded-lg bg-purple-600 hover:bg-purple-700 text-white text-sm font-medium flex items-center gap-1.5 disabled:opacity-40">
                  {answering ? <Loader2 className="w-4 h-4 animate-spin" /> : <MessageSquareReply className="w-4 h-4" />}
                  {typedAnswers.length > 1 ? `Apply ${typedAnswers.length} answers` : 'Apply answer'}
                </button>
              </div>
            </section>
          )}

          {(draft.answered_questions || []).length > 0 && (
            <details className="p-4 rounded-xl border border-slate-200 bg-white group">
              <summary className="text-sm font-semibold text-slate-900 cursor-pointer select-none">
                Your answers ({draft.answered_questions!.length})
                <span className="ml-2 text-xs font-normal text-slate-500">used in every planning step</span>
              </summary>
              <dl className="mt-3 flex flex-col gap-3">
                {draft.answered_questions!.map((a) => (
                  <div key={a.question} className="text-sm">
                    <dt className="text-slate-600">{a.question}</dt>
                    <dd className="mt-0.5 text-slate-900 pl-3 border-l-2 border-purple-300">{a.answer}</dd>
                  </div>
                ))}
              </dl>
            </details>
          )}
        </div>
      )}

      <div className="flex items-center justify-between pt-2">
        <button type="button" onClick={onBack} className="px-3 py-2 rounded-lg border border-slate-300 bg-white text-sm text-slate-700 hover:bg-slate-50 flex items-center gap-1.5">
          <ArrowLeft className="w-4 h-4" /> Back
        </button>
        <div className="flex items-center gap-2">
          {brief && (
            <button type="button" onClick={read} disabled={!!plan.running}
              className="px-3 py-2 rounded-lg border border-slate-300 bg-white text-sm text-slate-700 hover:bg-slate-50 flex items-center gap-1.5 disabled:opacity-50"
              title="Reading again replaces the plan built from it">
              <RotateCcw className="w-4 h-4" /> Read again
            </button>
          )}
          <button type="button" onClick={confirm} disabled={!draft || saving || answering || !!plan.running}
            className="px-4 py-2 rounded-lg bg-purple-600 hover:bg-purple-700 text-white text-sm font-medium flex items-center gap-1.5 disabled:opacity-40">
            {dirty ? 'Save and continue' : 'Looks right, continue'} <ArrowRight className="w-4 h-4" />
          </button>
        </div>
      </div>
    </div>
  );
};
