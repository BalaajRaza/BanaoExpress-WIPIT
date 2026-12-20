import React, { useEffect, useState } from 'react';
import { Loader2 } from 'lucide-react';
import { api } from '../../services/api';
import { MyProgress } from '../../types';
import { fmtDay, fmtShort } from '../Planning/usePlan';

interface Props {
  projectId: string;
  onOpenTask: (taskId: string) => void;
}

const Bar: React.FC<{ percent: number; label: string }> = ({ percent, label }) => (
  <div className="h-2 rounded-full bg-slate-100 overflow-hidden" role="progressbar" aria-valuenow={percent}
    aria-valuemin={0} aria-valuemax={100} aria-label={label}>
    <div className="h-full bg-purple-500" style={{ width: `${percent}%` }} />
  </div>
);

/** For team members: how the project is going and where they stand. Read-only. */
export const MyProgressView: React.FC<Props> = ({ projectId, onOpenTask }) => {
  const [data, setData] = useState<MyProgress | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setData(null);
    api.getMyProgress(projectId).then(setData).catch((e) => setError(e instanceof Error ? e.message : String(e)));
  }, [projectId]);

  if (error) return <div className="p-8 text-sm text-rose-700" role="alert">{error}</div>;
  if (!data) return <div className="p-8 text-sm text-slate-500 flex items-center gap-2"><Loader2 className="w-4 h-4 animate-spin" /> Loading…</div>;

  const m = data.mine;
  return (
    <div className="flex-1 overflow-y-auto">
      <div className="w-full max-w-[1600px] mx-auto px-4 sm:px-7 pt-6 pb-12 flex flex-col gap-6">
        <header>
          <h1 className="text-[44px] sm:text-[64px] font-black tracking-[-0.035em] leading-[0.9] text-ink">Progress</h1>
          <p className="text-sm text-slate-600 mt-1">
            {data.finish ? `Planned to finish ${fmtDay(data.finish)}` : 'No schedule yet'}
            {data.deadline ? ` · deadline ${fmtDay(data.deadline)}` : ''}
          </p>
        </header>

        <section className="grid sm:grid-cols-2 gap-4">
          <div className="p-5 rounded-xl border border-slate-200 bg-white">
            <h2 className="text-sm font-semibold text-slate-900">Your work</h2>
            <p className="mt-2 font-display text-3xl font-semibold text-slate-900">{m.percent}%</p>
            <p className="text-xs text-slate-500 mb-3">{m.done} of {m.total} tasks done</p>
            <Bar percent={m.percent} label="Your progress" />
            <dl className="mt-4 grid grid-cols-3 gap-2 text-center">
              <div><dt className="text-[11px] text-slate-500">Today</dt><dd className="text-lg font-semibold text-slate-900">{m.today}</dd></div>
              <div><dt className="text-[11px] text-slate-500">This week</dt><dd className="text-lg font-semibold text-slate-900">{m.this_week}</dd></div>
              <div><dt className="text-[11px] text-slate-500">Late</dt><dd className={`text-lg font-semibold ${m.late ? 'text-rose-600' : 'text-slate-900'}`}>{m.late}</dd></div>
            </dl>
          </div>
          <div className="p-5 rounded-xl border border-slate-200 bg-white">
            <h2 className="text-sm font-semibold text-slate-900">Whole project</h2>
            <p className="mt-2 font-display text-3xl font-semibold text-slate-900">{data.overall.percent}%</p>
            <p className="text-xs text-slate-500 mb-3">{data.overall.done} of {data.overall.total} tasks done{data.overall.late ? ` · ${data.overall.late} late` : ''}</p>
            <Bar percent={data.overall.percent} label="Project progress" />
          </div>
        </section>

        {m.next.length > 0 && (
          <section>
            <h2 className="text-sm font-semibold text-slate-900 mb-2">Up next for you</h2>
            <ul className="rounded-xl border border-slate-200 bg-white divide-y divide-slate-100">
              {m.next.map((t) => (
                <li key={t.id}>
                  <button type="button" onClick={() => onOpenTask(t.id)} className="w-full text-left px-4 py-3 flex items-center justify-between gap-3 hover:bg-slate-50">
                    <span className="text-sm text-slate-900">{t.title}</span>
                    <span className="text-xs text-slate-600 shrink-0">Due {fmtDay(t.planned_end)}</span>
                  </button>
                </li>
              ))}
            </ul>
          </section>
        )}

        {data.phases.length > 0 && (
          <section>
            <h2 className="text-sm font-semibold text-slate-900 mb-2">Phases</h2>
            <ul className="flex flex-col gap-3">
              {data.phases.map((p) => (
                <li key={p.id} className={`p-4 rounded-xl border bg-white ${p.current ? 'border-purple-300' : 'border-slate-200'}`}>
                  <div className="flex items-baseline justify-between gap-2">
                    <span className="text-sm font-medium text-slate-900">{p.name}{p.current && <span className="ml-2 text-[11px] text-purple-700 font-medium">Now</span>}</span>
                    <span className="text-xs text-slate-500">{p.start ? `${fmtShort(p.start)} – ${fmtShort(p.end)} · ` : ''}{p.done}/{p.total} done</span>
                  </div>
                  <div className="mt-2"><Bar percent={p.percent} label={`${p.name} progress`} /></div>
                </li>
              ))}
            </ul>
          </section>
        )}
      </div>
    </div>
  );
};
