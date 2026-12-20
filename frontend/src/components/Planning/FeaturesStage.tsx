import React, { useState } from 'react';
import { ArrowLeft, ArrowRight, ChevronDown, ChevronUp, FileText, Plus, RotateCcw, Trash2 } from 'lucide-react';
import { api } from '../../services/api';
import { PlanFeatureItem, PlanPhaseItem, WorkScope } from '../../types';
import { PlanState, fmtShort } from './usePlan';
import { EngineNote, ErrorNotice, RunningNotice } from './StepStatus';
import { RerunPanel } from './RerunPanel';

interface Props {
  scope: WorkScope;
  plan: PlanState;
  onBack: () => void;
  onContinue: () => void;
}

const PRIORITY_STYLE: Record<string, string> = {
  MUST: 'bg-purple-100 text-purple-800',
  SHOULD: 'bg-slate-100 text-slate-700',
  COULD: 'bg-white text-slate-500 border border-slate-200',
};
const PRIORITY_LABEL: Record<string, string> = { MUST: 'Must have', SHOULD: 'Should have', COULD: 'Nice to have' };

/** Step 3: phases as columns, features as cards. Drag a card (or use its menu) to move it to another phase. */
export const FeaturesStage: React.FC<Props> = ({ scope, plan, onBack, onContinue }) => {
  const snap = plan.snapshot;
  const phases = snap?.phases || [];
  const features = (snap?.features || []).filter((f) => f.status === 'PROPOSED');
  const [dragId, setDragId] = useState<string | null>(null);
  const [overPhase, setOverPhase] = useState<string | null>(null);
  const [adding, setAdding] = useState<string | null>(null);
  const [newName, setNewName] = useState('');
  const [open, setOpen] = useState<string | null>(null);

  const [rerunOpen, setRerunOpen] = useState(false);
  const generate = (guidance?: string) => {
    setRerunOpen(false);
    plan.start('features', () => api.startGenerateFeatures(scope, guidance));
  };
  const coverageHints = (snap?.plan?.coverage_notes || []).map((c) => `Cover the "${c.heading}" section`);
  const act = async (fn: () => Promise<unknown>) => {
    try {
      await fn();
      await plan.reload();
    } catch (e) {
      plan.setError(e instanceof Error ? e.message : String(e));
    }
  };
  const move = (featureId: string, phaseId: string) => act(() => api.updateFeature(featureId, { phase_id: phaseId }));
  const add = (phaseId: string) => {
    const name = newName.trim();
    if (name.length < 2) return;
    act(async () => {
      await api.addFeature(scope, { name, phase_id: phaseId });
      setNewName('');
      setAdding(null);
    });
  };

  const byPhase = (p: PlanPhaseItem) => features.filter((f) => f.phase_id === p.id);
  const orphans = features.filter((f) => !phases.some((p) => p.id === f.phase_id));

  return (
    <div className="flex flex-col gap-4">
      <div>
        <h2 className="font-display text-lg font-semibold text-slate-900">Phases and features</h2>
        <p className="text-sm text-slate-600 mt-1">
          Each feature is something the product does for its users. Move features between phases, change what matters most,
          or add what's missing. Technical rules from the document are attached to the features they affect.
        </p>
      </div>

      {plan.error && <ErrorNotice message={plan.error} onDismiss={() => plan.setError(null)} />}
      {plan.running === 'features' && (
        <RunningNotice
          label="Planning phases and features"
          hint="WIPit is reading the whole document again with your summary."
          startedAt={plan.startedAt}
          onPause={plan.pause}
        />
      )}

      {!features.length && plan.running !== 'features' && (
        <div className="p-6 rounded-xl border border-dashed border-slate-300 bg-white text-center">
          <p className="text-sm text-slate-600">No features yet.</p>
          <button type="button" onClick={() => generate()}
            className="mt-3 px-4 py-2 rounded-lg bg-purple-600 hover:bg-purple-700 text-white text-sm font-medium">
            Plan features
          </button>
        </div>
      )}

      {features.length > 0 && plan.running !== 'features' && (
        <>
          <EngineNote engine={snap?.plan?.features_engine} />
          {(snap?.plan?.coverage_notes || []).length > 0 && (
            <div className="p-3 rounded-xl border border-amber-200 bg-amber-50 text-xs text-amber-900">
              <span className="font-medium">No feature came from these sections:</span>{' '}
              {snap!.plan!.coverage_notes.slice(0, 6).map((c) => c.heading).join(', ')}
              {snap!.plan!.coverage_notes.length > 6 ? ` and ${snap!.plan!.coverage_notes.length - 6} more` : ''}.
              {' '}Check whether something is missing, or ignore this if they're background.
            </div>
          )}

          <div className="flex gap-3 overflow-x-auto pb-2 -mx-1 px-1">
            {phases.map((p) => {
              const items = byPhase(p);
              const effort = items.reduce((s, f) => s + f.effort_days, 0);
              return (
                <section key={p.id}
                  onDragOver={(e) => { e.preventDefault(); setOverPhase(p.id); }}
                  onDragLeave={() => setOverPhase(null)}
                  onDrop={(e) => { e.preventDefault(); setOverPhase(null); if (dragId) move(dragId, p.id); setDragId(null); }}
                  className={`w-72 shrink-0 rounded-xl border p-2.5 flex flex-col gap-2 ${overPhase === p.id ? 'border-purple-400 bg-purple-50/60' : 'border-slate-200 bg-slate-50'}`}
                  aria-label={p.name}>
                  <header className="px-1">
                    <h3 className="text-sm font-semibold text-slate-900">{p.name}</h3>
                    <p className="text-[11px] text-slate-500">
                      {p.start_date ? `${fmtShort(p.start_date)} – ${fmtShort(p.end_date)}` : p.duration_days ? `${p.duration_days} working days` : 'Length set by its work'}
                      {' · '}{items.length} feature{items.length === 1 ? '' : 's'}{effort ? ` · ${Math.round(effort)} days of work` : ''}
                    </p>
                    {p.goal && <p className="text-xs text-slate-600 mt-1 line-clamp-2">{p.goal}</p>}
                  </header>
                  {items.map((f) => (
                    <FeatureCard key={f.id} feature={f} phases={phases} open={open === f.id}
                      onToggle={() => setOpen(open === f.id ? null : f.id)}
                      onDragStart={() => setDragId(f.id)}
                      onMove={(pid) => move(f.id, pid)}
                      onPriority={(priority) => act(() => api.updateFeature(f.id, { priority }))}
                      onRemove={() => act(() => api.updateFeature(f.id, { status: 'REMOVED' }))}
                      onSave={(changes) => act(() => api.updateFeature(f.id, changes))} />
                  ))}
                  {adding === p.id ? (
                    <div className="flex flex-col gap-1.5 p-2 rounded-lg bg-white border border-slate-200">
                      <input autoFocus value={newName} onChange={(e) => setNewName(e.target.value)} placeholder="Feature name"
                        onKeyDown={(e) => { if (e.key === 'Enter') add(p.id); if (e.key === 'Escape') setAdding(null); }}
                        className="px-2.5 py-1.5 rounded-md border border-slate-300 text-sm" aria-label="New feature name" />
                      <div className="flex gap-1.5 justify-end">
                        <button type="button" onClick={() => setAdding(null)} className="px-2 py-1 text-xs text-slate-600">Cancel</button>
                        <button type="button" onClick={() => add(p.id)} className="px-2.5 py-1 rounded-md bg-purple-600 text-white text-xs font-medium">Add</button>
                      </div>
                    </div>
                  ) : (
                    <button type="button" onClick={() => { setAdding(p.id); setNewName(''); }}
                      className="px-2 py-1.5 rounded-lg text-xs text-slate-600 hover:bg-white flex items-center gap-1">
                      <Plus className="w-3.5 h-3.5" /> Add feature
                    </button>
                  )}
                </section>
              );
            })}
          </div>
          {orphans.length > 0 && (
            <p className="text-xs text-amber-700">{orphans.length} feature(s) have no phase: {orphans.map((f) => f.name).join(', ')}.</p>
          )}
        </>
      )}

      {rerunOpen && !plan.running && (
        <RerunPanel
          title="Plan features again"
          replaces="This replaces the features above and the tasks WIPit wrote for them. Your phases stay."
          suggestions={coverageHints}
          confirmLabel="Plan again"
          onRun={generate}
          onCancel={() => setRerunOpen(false)}
        />
      )}

      <div className="flex items-center justify-between pt-2">
        <button type="button" onClick={onBack} className="px-3 py-2 rounded-lg border border-slate-300 bg-white text-sm text-slate-700 hover:bg-slate-50 flex items-center gap-1.5">
          <ArrowLeft className="w-4 h-4" /> Back
        </button>
        <div className="flex items-center gap-2">
          {features.length > 0 && (
            <button type="button" onClick={() => setRerunOpen(true)} disabled={!!plan.running || rerunOpen}
              title="Planning again replaces these features and their tasks"
              className="px-3 py-2 rounded-lg border border-slate-300 bg-white text-sm text-slate-700 hover:bg-slate-50 flex items-center gap-1.5 disabled:opacity-50">
              <RotateCcw className="w-4 h-4" /> Plan again
            </button>
          )}
          <button type="button" onClick={onContinue} disabled={!features.length || !!plan.running}
            className="px-4 py-2 rounded-lg bg-purple-600 hover:bg-purple-700 text-white text-sm font-medium flex items-center gap-1.5 disabled:opacity-40">
            Continue to tasks <ArrowRight className="w-4 h-4" />
          </button>
        </div>
      </div>
    </div>
  );
};

interface CardProps {
  feature: PlanFeatureItem;
  phases: PlanPhaseItem[];
  open: boolean;
  onToggle: () => void;
  onDragStart: () => void;
  onMove: (phaseId: string) => void;
  onPriority: (p: 'MUST' | 'SHOULD' | 'COULD') => void;
  onRemove: () => void;
  onSave: (changes: { name?: string; description?: string; quality_notes?: string[] }) => void;
}

const FeatureCard: React.FC<CardProps> = ({ feature: f, phases, open, onToggle, onDragStart, onMove, onPriority, onRemove, onSave }) => {
  const [name, setName] = useState(f.name);
  const [description, setDescription] = useState(f.description || '');
  const [notes, setNotes] = useState(f.quality_notes.join('\n'));
  return (
    <article draggable onDragStart={onDragStart}
      className="rounded-lg bg-white border border-slate-200 shadow-2xs cursor-grab active:cursor-grabbing">
      <button type="button" onClick={onToggle} aria-expanded={open} className="w-full text-left p-2.5 flex items-start gap-2">
        <div className="flex-1 min-w-0">
          <div className="text-sm font-medium text-slate-900 leading-snug">{f.name}</div>
          {f.description && !open && <div className="text-xs text-slate-500 mt-0.5 line-clamp-2">{f.description}</div>}
          <div className="mt-1.5 flex flex-wrap items-center gap-1.5">
            <span className={`px-1.5 py-0.5 rounded text-[11px] font-medium ${PRIORITY_STYLE[f.priority]}`}>{PRIORITY_LABEL[f.priority]}</span>
            {f.quality_notes.length > 0 && <span className="text-[11px] text-slate-500">{f.quality_notes.length} rule{f.quality_notes.length === 1 ? '' : 's'}</span>}
            {f.task_count > 0 && <span className="text-[11px] text-slate-500">{f.task_count} tasks</span>}
          </div>
        </div>
        {open ? <ChevronUp className="w-4 h-4 text-slate-400 shrink-0" /> : <ChevronDown className="w-4 h-4 text-slate-400 shrink-0" />}
      </button>
      {open && (
        <div className="px-2.5 pb-2.5 flex flex-col gap-2 border-t border-slate-100 pt-2">
          <label className="text-xs font-medium text-slate-600" htmlFor={`fn-${f.id}`}>Name</label>
          <input id={`fn-${f.id}`} value={name} onChange={(e) => setName(e.target.value)} className="px-2 py-1.5 rounded-md border border-slate-300 text-sm" />
          <label className="text-xs font-medium text-slate-600" htmlFor={`fd-${f.id}`}>What the user gets</label>
          <textarea id={`fd-${f.id}`} rows={3} value={description} onChange={(e) => setDescription(e.target.value)} className="px-2 py-1.5 rounded-md border border-slate-300 text-xs" />
          <label className="text-xs font-medium text-slate-600" htmlFor={`fq-${f.id}`}>Technical rules (one per line)</label>
          <textarea id={`fq-${f.id}`} rows={3} value={notes} onChange={(e) => setNotes(e.target.value)} className="px-2 py-1.5 rounded-md border border-slate-300 text-xs" />
          {f.sources.length > 0 && (
            <div className="text-[11px] text-slate-500 flex items-start gap-1">
              <FileText className="w-3 h-3 mt-0.5 shrink-0" />
              <span>From {f.sources.map((s) => s.heading || 'the document').join(', ')}{f.sources[0]?.quote ? `: “${f.sources[0].quote}”` : ''}</span>
            </div>
          )}
          <div className="grid grid-cols-2 gap-1.5">
            <select aria-label="Phase" value={f.phase_id || ''} onChange={(e) => onMove(e.target.value)} className="px-1.5 py-1 rounded-md border border-slate-300 text-xs">
              {phases.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
            </select>
            <select aria-label="Priority" value={f.priority} onChange={(e) => onPriority(e.target.value as 'MUST' | 'SHOULD' | 'COULD')} className="px-1.5 py-1 rounded-md border border-slate-300 text-xs">
              <option value="MUST">Must have</option>
              <option value="SHOULD">Should have</option>
              <option value="COULD">Nice to have</option>
            </select>
          </div>
          <div className="flex items-center justify-between">
            <button type="button" onClick={onRemove} className="text-xs text-rose-600 hover:underline flex items-center gap-1">
              <Trash2 className="w-3 h-3" /> Remove
            </button>
            <button type="button"
              onClick={() => onSave({ name: name.trim() || f.name, description, quality_notes: notes.split('\n').map((x) => x.trim()).filter(Boolean) })}
              className="px-2.5 py-1 rounded-md bg-slate-900 text-white text-xs font-medium">
              Save
            </button>
          </div>
        </div>
      )}
    </article>
  );
};
