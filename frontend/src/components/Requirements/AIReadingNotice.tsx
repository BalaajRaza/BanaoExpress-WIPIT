import React, { useState } from 'react';
import { Cloud, Cpu, Loader2 } from 'lucide-react';
import { api, DocumentAIStatus } from '../../services/api';
import { WorkScope } from '../../types';

interface AIReadingNoticeProps {
  scope: WorkScope;
  ai: DocumentAIStatus | null | undefined;
  onChanged: () => void;
}

/**
 * Says which model will read the documents, and offers the one-click fix when a cloud model is set up but this
 * project has not allowed it (otherwise documents silently go to the small local model, which is slow and
 * often falls back to rules). Allowing it is the PM's explicit choice; nothing is sent before they click.
 */
export const AIReadingNotice: React.FC<AIReadingNoticeProps> = ({ scope, ai, onChanged }) => {
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  if (!ai) return null;

  const cloud = ai.cloud_provider;
  const local = ai.local_provider;
  const localLabel = 'a basic built-in reader';

  if (cloud && ai.cloud_documents_allowed) {
    return (
      <p className="flex items-center gap-1.5 text-[11px] text-slate-500">
        <Cloud className="w-3.5 h-3.5 text-purple-600" /> Documents are read by cloud AI. See Project settings for the record of what was sent.
      </p>
    );
  }

  if (cloud && !ai.cloud_documents_allowed) {
    const allow = async () => {
      if (!scope.project_id) return;
      setSaving(true);
      setError(null);
      try {
        await api.updateProjectSettings(scope.project_id, { cloud_documents_allowed: true });
        onChanged();
      } catch (e) {
        setError(e instanceof Error ? e.message : 'Could not update the project setting.');
      } finally {
        setSaving(false);
      }
    };
    return (
      <div className="p-3 rounded-xl bg-amber-50 border border-amber-200 text-xs text-amber-900 space-y-2">
        <p className="flex items-start gap-2">
          <Cpu className="w-4 h-4 shrink-0 mt-0.5" />
          <span>
            <strong>Cloud AI is available, but this project doesn't allow sending documents to it.</strong>{' '}
            Documents are read by {localLabel} instead, which is slower and much less accurate.
          </span>
        </p>
        {scope.project_id ? (
          <div className="flex flex-wrap items-center gap-2 ml-6">
            <button onClick={allow} disabled={saving}
              className="px-2.5 py-1 rounded-lg bg-amber-600 hover:bg-amber-700 text-white font-semibold flex items-center gap-1 disabled:opacity-60">
              {saving ? <Loader2 className="w-3 h-3 animate-spin" /> : <Cloud className="w-3 h-3" />} Allow cloud AI for documents
            </button>
            <span className="text-[11px] text-amber-800">
              Document text for this project will be sent to cloud AI. Commits and code are not affected. You can turn this off in Project settings.
            </span>
          </div>
        ) : (
          <p className="ml-6 text-[11px]">You can allow it in the Automation step of this setup.</p>
        )}
        {error && <p className="ml-6 text-red-700">{error}</p>}
      </div>
    );
  }

  if (!cloud && local) {
    return (
      <p className="flex items-center gap-1.5 text-[11px] text-slate-500">
        <Cpu className="w-3.5 h-3.5" /> Documents are read by {localLabel}. Long documents can take several minutes.
      </p>
    );
  }
  return null;
};
