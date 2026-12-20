import React, { useState, useEffect } from 'react';
import { 
  AlertTriangle, 
  RotateCw, 
  Sparkles, 
  TrendingUp,
  BrainCircuit
} from 'lucide-react';
import { Project } from '../../types';
import { api } from '../../services/api';

interface MemberWorkload {
  user_id: str;
  name: str;
  email: str;
  role: str;
  project_role: str;
  seniority?: str;
  allocation_pct: number;
  capacity_pts_per_week?: number;
  open_tasks_count: number;
  open_points: number;
  effective_capacity?: number;
  load_pct?: number;
  is_overloaded: boolean;
  inferred_skills: string[];
}

type str = string;

interface WorkloadData {
  project_id: string;
  total_open_tasks: number;
  total_open_points: number;
  members: MemberWorkload[];
  overloaded_members_count: number;
  suggested_rebalances_available: boolean;
}

interface WorkloadRadarProps {
  project?: Project | null;
  onSelectMember?: (userId: string) => void;
}

export const WorkloadRadar: React.FC<WorkloadRadarProps> = ({
  project,
  onSelectMember
}) => {
  const [data, setData] = useState<WorkloadData | null>(null);
  const [loading, setLoading] = useState(false);
  const [inferring, setInferring] = useState(false);
  const [message, setMessage] = useState<string | null>(null);

  const fetchWorkload = () => {
    if (!project?.id) return;
    setLoading(true);
    api.getProjectWorkload(project.id)
      .then(setData)
      .catch((err) => console.warn('Could not fetch project workload:', err))
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    fetchWorkload();
  }, [project?.id]);

  const handleTriggerInference = async () => {
    if (!project?.id) return;
    setInferring(true);
    setMessage(null);
    try {
      await api.triggerInferExpertise(project.id);
      setMessage('Working out who knows which parts of the code. This can take a minute.');
      setTimeout(() => {
        fetchWorkload();
        setMessage(null);
      }, 3000);
    } catch (err: any) {
      alert(`Could not start the analysis: ${err.message || err}`);
    } finally {
      setInferring(false);
    }
  };

  if (!project || !data || data.members.length === 0) return null;

  return (
    <div className="bg-white border border-slate-200/90 rounded-2xl p-5 shadow-2xs space-y-4">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pb-3 border-b border-slate-100">
        <div className="flex items-center gap-2.5">
          <div className="w-8 h-8 rounded-xl bg-purple-100 text-purple-700 flex items-center justify-center shadow-2xs">
            <TrendingUp className="w-4 h-4" />
          </div>
          <div>
            <h3 className="text-sm font-semibold text-slate-900 flex items-center gap-2">
              Team Workload & Capacity Radar
              {data.overloaded_members_count > 0 ? (
                <span className="text-[11px] font-mono px-2 py-0.5 rounded-full bg-red-100 text-red-800 font-semibold flex items-center gap-1">
                  <AlertTriangle className="w-3 h-3 text-red-600" />
                  {data.overloaded_members_count} Overloaded
                </span>
              ) : (
                <span className="text-[11px] font-mono px-2 py-0.5 rounded-full bg-emerald-100 text-emerald-800 font-semibold">
                  Balanced Headroom
                </span>
              )}
            </h3>
            <p className="text-xs text-slate-500">
              Active sprint point allocation vs weekly capacity thresholds.
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={handleTriggerInference}
            disabled={inferring}
            className="px-3 py-1.5 rounded-xl border border-slate-200 hover:border-purple-300 bg-white hover:bg-purple-50 text-slate-700 hover:text-purple-700 text-xs font-semibold flex items-center gap-1.5 shadow-2xs transition-all disabled:opacity-50"
            title="Scan Git history to infer skills and module ownership"
          >
            <BrainCircuit className={`w-3.5 h-3.5 text-purple-600 ${inferring ? 'animate-pulse' : ''}`} />
            <span>{inferring ? 'Inferring...' : 'Infer Expertise'}</span>
          </button>

          <button
            type="button"
            onClick={fetchWorkload}
            disabled={loading}
            className="p-1.5 rounded-xl border border-slate-200 text-slate-400 hover:text-slate-600 hover:bg-slate-50 transition-colors"
            title="Refresh workload metrics"
          >
            <RotateCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
          </button>
        </div>
      </div>

      {message && (
        <div className="p-3 bg-purple-50 border border-purple-200 text-purple-800 text-xs rounded-xl flex items-center gap-2">
          <Sparkles className="w-4 h-4 text-purple-600 shrink-0" />
          <span>{message}</span>
        </div>
      )}

      {/* Members Radar Grid */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
        {data.members.map((member) => {
          const loadPct = member.load_pct ?? (member.open_points > 0 ? 50 : 0);
          const isOverloaded = member.is_overloaded;

          return (
            <div
              key={member.user_id}
              onClick={() => onSelectMember && onSelectMember(member.user_id)}
              className={`p-3.5 rounded-xl border transition-all cursor-pointer ${
                isOverloaded
                  ? 'bg-red-50/40 border-red-200 shadow-2xs hover:border-red-300'
                  : 'bg-slate-50/50 border-slate-200 hover:border-slate-300 hover:bg-slate-50'
              }`}
            >
              <div className="flex items-start justify-between mb-2">
                <div>
                  <div className="flex items-center gap-1.5">
                    <span className="text-xs font-semibold text-slate-900">{member.name}</span>
                    {member.seniority && (
                      <span className="text-[11px] font-mono font-semibold px-1.5 py-0.2 rounded bg-purple-100 text-purple-800">
                        {member.seniority}
                      </span>
                    )}
                  </div>
                  <span className="text-[11px] text-slate-400 font-mono">
                    {member.project_role} · {member.open_tasks_count} open task{member.open_tasks_count === 1 ? '' : 's'}
                  </span>
                </div>

                <span className={`text-xs font-mono font-semibold ${
                  isOverloaded ? 'text-red-700' : 'text-slate-700'
                }`}>
                  {member.open_points} pts
                  {member.effective_capacity ? ` / ${member.effective_capacity}` : ''}
                </span>
              </div>

              {/* Load Bar */}
              <div className="w-full bg-slate-200 h-1.5 rounded-full overflow-hidden mb-1.5">
                <div
                  className={`h-full transition-all duration-300 ${
                    isOverloaded
                      ? 'bg-red-500'
                      : loadPct > 75
                      ? 'bg-amber-500'
                      : 'bg-emerald-500'
                  }`}
                  style={{ width: `${Math.min(loadPct, 100)}%` }}
                />
              </div>

              <div className="flex items-center justify-between text-[11px]">
                <span className="text-slate-400">
                  {member.effective_capacity ? `${loadPct}% Load` : 'Capacity unmetered'}
                </span>

                {member.inferred_skills && member.inferred_skills.length > 0 && (
                  <span className="text-purple-700 font-mono font-medium truncate max-w-[130px]">
                    {member.inferred_skills.slice(0, 2).join(', ')}
                  </span>
                )}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
};
