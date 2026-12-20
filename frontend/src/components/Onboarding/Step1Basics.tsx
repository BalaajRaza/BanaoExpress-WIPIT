import React from 'react';
import { 
  Building2, 
  Rocket, 
  Smartphone, 
  Cpu, 
  FileCode, 
  Sparkles,
  Check
} from 'lucide-react';
import { ProjectArchetype } from '../../types';

export interface Step1Data {
  name: string;
  description: string;
  archetype: ProjectArchetype;
}

interface Step1BasicsProps {
  data: Step1Data;
  onChange: (updates: Partial<Step1Data>) => void;
  error?: string | null;
}

const ARCHETYPES: Array<{
  id: ProjectArchetype;
  label: string;
  icon: React.ElementType;
  description: string;
  tags: string[];
  color: string;
  badge: string;
}> = [
  {
    id: 'FINTECH',
    label: 'Fintech & Ledgers',
    icon: Building2,
    description: 'Ledgers, payments and a strict audit trail.',
    tags: ['Idempotency', 'Ledgers', 'Audit Trail', 'Transactions'],
    color: 'emerald',
    badge: 'Banking & Core'
  },
  {
    id: 'SAAS',
    label: 'B2B SaaS Platform',
    icon: Rocket,
    description: 'OAuth/JWT auth, multi-tenant databases, REST APIs, metrics dashboards, and subscription billing.',
    tags: ['Auth/JWT', 'Multi-tenant', 'REST API', 'Billing'],
    color: 'purple',
    badge: 'Web App'
  },
  {
    id: 'MOBILE',
    label: 'Mobile & Real-Time Sync',
    icon: Smartphone,
    description: 'Offline caching, WebSocket live synchronization, push notifications, and background queues.',
    tags: ['Offline-First', 'WebSockets', 'Push Notifications', 'Cache'],
    color: 'sky',
    badge: 'Client Sync'
  },
  {
    id: 'API',
    label: 'Microservices & Mesh',
    icon: Cpu,
    description: 'gRPC/Proto contracts, Docker containers, Kafka message brokers, and service discovery.',
    tags: ['gRPC', 'Docker', 'Event-Driven', 'Kafka'],
    color: 'amber',
    badge: 'Backend Engine'
  },
  {
    id: 'CUSTOM',
    label: 'Custom Architecture',
    icon: FileCode,
    description: 'A flexible setup for new apps where the scope is still taking shape.',
    tags: ['Flexible', 'Polyglot', 'Dynamic Scaffolding'],
    color: 'indigo',
    badge: 'Generic'
  }
];

export const Step1Basics: React.FC<Step1BasicsProps> = ({
  data,
  onChange,
  error
}) => {
  return (
    <div className="space-y-6 max-w-3xl mx-auto">
      <div>
        <h2 className="text-xl font-semibold text-slate-900 tracking-tight flex items-center gap-2">
          <Sparkles className="w-5 h-5 text-purple-600" />
          Name your project
        </h2>
        <p className="text-sm text-slate-500 mt-1">
          Give your project a name and pick the kind of product it is. This helps WIPit suggest sensible tasks.
        </p>
      </div>

      {error && (
        <div className="p-3.5 bg-red-50 border border-red-200 text-red-700 text-xs rounded-xl flex items-center gap-2">
          <span className="font-semibold">Error:</span> {error}
        </div>
      )}

      {/* Project Name & Description */}
      <div className="space-y-4 bg-slate-50/50 p-5 rounded-2xl border border-slate-200/80">
        <div>
          <label className="block text-xs font-semibold text-slate-700 mb-1.5">
            Project Name <span className="text-red-500">*</span>
          </label>
          <input
            type="text"
            value={data.name}
            onChange={(e) => onChange({ name: e.target.value })}
            placeholder="e.g. Core Payment Engine, Apollo Mobile App"
            className="w-full px-4 py-2.5 rounded-xl border border-slate-200 text-sm bg-white text-slate-900 placeholder:text-slate-400 focus:outline-none focus:ring-2 focus:ring-purple-500/20 focus:border-purple-600 transition-all font-medium"
            autoFocus
          />
        </div>

        <div>
          <label className="block text-xs font-semibold text-slate-700 mb-1.5">
            Description <span className="text-slate-400 font-normal">(Optional)</span>
          </label>
          <textarea
            value={data.description}
            onChange={(e) => onChange({ description: e.target.value })}
            placeholder="Brief overview of the project's purpose and key engineering deliverables..."
            rows={2}
            className="w-full px-4 py-2.5 rounded-xl border border-slate-200 text-sm bg-white text-slate-900 placeholder:text-slate-400 focus:outline-none focus:ring-2 focus:ring-purple-500/20 focus:border-purple-600 transition-all font-medium resize-none"
          />
        </div>
      </div>

      {/* Archetype Selector */}
      <div className="space-y-3">
        <label className="block text-xs font-semibold text-slate-700">
          Project type <span className="text-red-500">*</span>
        </label>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
          {ARCHETYPES.map((arch) => {
            const Icon = arch.icon;
            const isSelected = data.archetype === arch.id;

            return (
              <button
                key={arch.id}
                type="button"
                onClick={() => onChange({ archetype: arch.id })}
                className={`p-4 rounded-2xl text-left border transition-all relative flex flex-col justify-between group ${
                  isSelected
                    ? 'border-purple-600 bg-purple-50/40 shadow-sm ring-2 ring-purple-600/10'
                    : 'border-slate-200 bg-white hover:border-slate-300 hover:bg-slate-50/50'
                }`}
              >
                <div>
                  <div className="flex items-center justify-between mb-2">
                    <div className="flex items-center gap-2.5">
                      <div className={`w-8 h-8 rounded-xl flex items-center justify-center transition-colors ${
                        isSelected ? 'bg-purple-600 text-white shadow-2xs' : 'bg-slate-100 text-slate-600 group-hover:bg-slate-200'
                      }`}>
                        <Icon className="w-4 h-4" />
                      </div>
                      <span className="font-semibold text-sm text-slate-900">
                        {arch.label}
                      </span>
                    </div>

                    {isSelected ? (
                      <span className="w-5 h-5 rounded-full bg-purple-600 text-white flex items-center justify-center shadow-2xs">
                        <Check className="w-3 h-3 stroke-[3]" />
                      </span>
                    ) : (
                      <span className="text-[11px] font-medium text-slate-400 px-2 py-0.5 rounded-md bg-slate-100">
                        {arch.badge}
                      </span>
                    )}
                  </div>

                  <p className="text-xs text-slate-500 leading-relaxed mb-3">
                    {arch.description}
                  </p>
                </div>

                <div className="flex flex-wrap gap-1.5 mt-auto">
                  {arch.tags.map((tag) => (
                    <span
                      key={tag}
                      className={`text-[11px] font-mono px-2 py-0.5 rounded-md ${
                        isSelected
                          ? 'bg-purple-100 text-purple-700 font-medium'
                          : 'bg-slate-100 text-slate-600'
                      }`}
                    >
                      {tag}
                    </span>
                  ))}
                </div>
              </button>
            );
          })}
        </div>
      </div>
    </div>
  );
};
