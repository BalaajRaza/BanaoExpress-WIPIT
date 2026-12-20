import { useCallback, useEffect, useRef, useState } from 'react';
import { api, waitForJobResult } from '../../services/api';
import { Job, PlanSnapshot, WorkScope } from '../../types';

export type PlanStep = 'understand' | 'features' | 'tasks';

export interface AssignableMember { ref: string; name: string; role: string }

/** Plan state for one scope, plus the long model step that may be running (re-attaches after navigation). */
export function usePlan(scope: WorkScope | null) {
  const [snapshot, setSnapshot] = useState<PlanSnapshot | null>(null);
  const [running, setRunning] = useState<PlanStep | null>(null);
  const [job, setJob] = useState<Job | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [startedAt, setStartedAt] = useState<number | null>(null);
  const following = useRef<string | null>(null);
  const key = `${scope?.project_id || ''}|${scope?.draft_id || ''}`;

  const reload = useCallback(async () => {
    if (!scope) return null;
    const snap = await api.getPlan(scope);
    setSnapshot(snap);
    return snap;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);

  const follow = useCallback(async (step: PlanStep, jobId: string) => {
    if (following.current === jobId) return;
    following.current = jobId;
    setRunning(step);
    setError(null);
    setStartedAt(Date.now());
    try {
      await waitForJobResult(jobId, setJob, { timeoutMs: 30 * 60 * 1000 });
    } catch (e) {
      const msg = e instanceof Error ? e.message : String(e);
      if (msg !== 'PAUSED') {
        setError(msg);
      }
    } finally {
      following.current = null;
      setRunning(null);
      setJob(null);
      setStartedAt(null);
      await reload().catch(() => null);
    }
  }, [reload]);

  const pause = useCallback(async () => {
    if (!scope) return;
    try {
      if (following.current) {
        await api.cancelJob(following.current).catch(() => null);
      }
      await api.pausePlan(scope).catch(() => null);
    } finally {
      following.current = null;
      setRunning(null);
      setJob(null);
      setStartedAt(null);
      await reload().catch(() => null);
    }
  }, [scope, reload]);

  const start = useCallback(async (step: PlanStep, starter: () => Promise<{ job_id: string }>) => {
    setError(null);
    try {
      const res = await starter();
      await follow(step, res.job_id);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }, [follow]);

  useEffect(() => {
    if (!scope) return;
    reload().then((snap) => {
      const jobs = snap?.active_jobs;
      if (!jobs) return;
      (['understand', 'features', 'tasks'] as PlanStep[]).forEach((step) => {
        if (jobs[step]) follow(step, jobs[step] as string);
      });
    }).catch((e) => setError(String(e)));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);

  return { snapshot, reload, running, job, error, setError, start, startedAt, pause };
}

export type PlanState = ReturnType<typeof usePlan>;

const DAY = new Intl.DateTimeFormat(undefined, { weekday: 'short', day: 'numeric', month: 'short' });
const SHORT = new Intl.DateTimeFormat(undefined, { day: 'numeric', month: 'short' });

export function fmtDay(iso?: string | null): string {
  if (!iso) return '';
  const [y, m, d] = iso.split('-').map(Number);
  return DAY.format(new Date(y, m - 1, d));
}

export function fmtShort(iso?: string | null): string {
  if (!iso) return '';
  const [y, m, d] = iso.split('-').map(Number);
  return SHORT.format(new Date(y, m - 1, d));
}

export function fmtRange(start?: string | null, end?: string | null): string {
  if (!start) return 'Not scheduled';
  if (!end || end === start) return fmtDay(start);
  return `${fmtDay(start)} – ${fmtDay(end)}`;
}

export function fmtDays(n?: number | null): string {
  if (n === null || n === undefined) return '';
  const v = Math.round(n * 10) / 10;
  return `${v} ${v === 1 ? 'day' : 'days'}`;
}

export function todayIso(): string {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
}
