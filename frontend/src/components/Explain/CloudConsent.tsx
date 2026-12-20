import React, { useEffect, useState } from 'react';
import { CloudUpload, ShieldCheck, AlertTriangle } from 'lucide-react';
import { api } from '../../services/api';

export interface AIProviderStatus {
  name: string;
  type: string;
  is_local: boolean;
  model?: string | null;
  configured: boolean;
  available: boolean;
  used_for: string[];
}

interface CloudConsentProps {
  documentsAllowed: boolean;
  commitsAllowed: boolean;
  onChange: (updates: { cloud_documents_allowed?: boolean; cloud_commits_allowed?: boolean }) => void;
}

/**
 * Per-project consent before any content leaves the machine (improve02 §4.2.5).
 * Renders nothing when no cloud provider is configured: local-only installs never see this.
 */
export const CloudConsent: React.FC<CloudConsentProps> = ({ documentsAllowed, commitsAllowed, onChange }) => {
  const [providers, setProviders] = useState<AIProviderStatus[] | null>(null);
  const [pending, setPending] = useState<null | 'documents' | 'commits'>(null);
  const [acknowledged, setAcknowledged] = useState(false);

  useEffect(() => {
    api.getAIProviders().then(setProviders).catch(() => setProviders([]));
  }, []);

  const cloud = (providers || []).filter((p) => !p.is_local && p.configured);
  if (!cloud.length) return null;
  const names = cloud.map((p) => `${p.name[0].toUpperCase()}${p.name.slice(1)}`).join(', ');

  const request = (kind: 'documents' | 'commits', enable: boolean) => {
    if (!enable) {
      onChange(kind === 'documents' ? { cloud_documents_allowed: false } : { cloud_commits_allowed: false });
      return;
    }
    setAcknowledged(false);
    setPending(kind);
  };

  const confirm = () => {
    if (!pending || !acknowledged) return;
    onChange(pending === 'documents' ? { cloud_documents_allowed: true } : { cloud_commits_allowed: true });
    setPending(null);
  };

  return (
    <div className="p-4 rounded-2xl border border-slate-200 bg-white space-y-3">
      <div className="flex items-center gap-2 text-xs font-semibold text-slate-900">
        <CloudUpload className="w-4 h-4 text-purple-600" /> Cloud AI (optional)
      </div>
      <p className="text-xs text-slate-500">
        WIPit uses cloud AI ({names}) to read documents and judge commits. Switching an option off keeps that
        content out of the AI, with less accurate results. Every request is recorded in the AI activity log.
      </p>

      {[
        { kind: 'documents' as const, checked: documentsAllowed, title: 'Requirement documents',
          detail: 'Document text is sent to understand requirements and break them into tasks.' },
        { kind: 'commits' as const, checked: commitsAllowed, title: 'Code changes',
          detail: 'Cleaned diff excerpts (secrets redacted) are sent to judge commits. Stronger privacy impact.' },
      ].map((opt) => (
        <label key={opt.kind} className="flex items-start gap-3 cursor-pointer">
          <input
            type="checkbox"
            checked={opt.checked}
            onChange={(e) => request(opt.kind, e.target.checked)}
            className="rounded text-purple-600 focus:ring-purple-500 w-4 h-4 mt-0.5"
          />
          <span>
            <span className="text-xs font-semibold text-slate-800 block">{opt.title}</span>
            <span className="text-[11px] text-slate-500">{opt.detail}</span>
          </span>
        </label>
      ))}

      {!documentsAllowed && !commitsAllowed && (
        <div className="flex items-center gap-1.5 text-[11px] text-emerald-700">
          <ShieldCheck className="w-3.5 h-3.5" /> Cloud AI is off: no content is sent to the AI service.
        </div>
      )}

      {pending && (
        <div className="fixed inset-0 z-[70] flex items-center justify-center p-4" role="dialog" aria-modal="true">
          <div className="absolute inset-0 bg-slate-900/40" onClick={() => setPending(null)} />
          <div className="relative max-w-md w-full bg-white rounded-2xl shadow-2xl p-5 space-y-3">
            <h3 className="text-sm font-semibold text-slate-900 flex items-center gap-2">
              <AlertTriangle className="w-4 h-4 text-amber-600" />
              Send {pending === 'documents' ? 'requirement documents' : 'code changes'} to a cloud provider?
            </h3>
            <ul className="text-xs text-slate-600 space-y-1.5 list-disc pl-4">
              <li>Recipient: <strong>{names}</strong>.</li>
              <li>
                Content: {pending === 'documents'
                  ? 'the text of documents you upload or paste for this project.'
                  : 'cleaned diff excerpts and commit messages (detected secrets are redacted first).'}
              </li>
              <li>
                <strong>Free tiers of cloud AI APIs may allow the provider to use submitted content to improve their
                models.</strong> Check the provider's current terms before sending confidential material.
              </li>
              <li>You can switch this off at any time; each request is listed in the AI activity log.</li>
            </ul>
            <label className="flex items-start gap-2 text-xs text-slate-800 cursor-pointer">
              <input type="checkbox" checked={acknowledged} onChange={(e) => setAcknowledged(e.target.checked)} className="mt-0.5" />
              I understand and consent for this project.
            </label>
            <div className="flex justify-end gap-2">
              <button onClick={() => setPending(null)} className="px-3 py-1.5 rounded-xl border border-slate-200 text-xs font-semibold text-slate-700">
                Cancel
              </button>
              <button
                onClick={confirm}
                disabled={!acknowledged}
                className="px-3 py-1.5 rounded-xl bg-purple-600 text-white text-xs font-semibold disabled:opacity-40"
              >
                Enable
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
