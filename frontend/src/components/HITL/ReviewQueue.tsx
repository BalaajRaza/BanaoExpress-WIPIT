import { PageHead } from '../Common/PageHead';
import React, { useState, useEffect } from 'react';
import { WhyLink, confidenceLabel } from '../Explain/WhyPanel';
import { Reconciliation, Commit, User, AIDecision, OpenQuestionItem, UnmappedAuthor } from '../../types';
import { api } from '../../services/api';
import { 
  Check, 
  X, 
  GitCommit,  
  Bot, 
  Sparkles,
  Users,
  EyeOff,
  Link2
} from 'lucide-react';
import { plainText } from '../../utils/plainText';
import { StatusChange } from '../../utils/status';

interface ReviewQueueProps {
  reviews: Reconciliation[];
  commits?: Commit[];
  users?: User[];
  projectId?: string | null;
  onReviewResolved: (reconciliationId: string, action: 'APPROVE' | 'REJECT') => void;
  onRefreshData?: () => void;
}

export const ReviewQueue: React.FC<ReviewQueueProps> = ({
  reviews,
  commits = [],
  users: _users = [],
  projectId,
  onReviewResolved,
  onRefreshData
}) => {
  const [processingId, setProcessingId] = useState<string | null>(null);
  const [mappingAuthor, setMappingAuthor] = useState<string | null>(null);
  const [selectedUserId, setSelectedUserId] = useState<string>('');
  const [isResolvingAuthor, setIsResolvingAuthor] = useState(false);
  // Real project settings drive the copy (F10): no hardcoded thresholds.
  const [effective, setEffective] = useState<{ trust_level?: string; auto_transition_threshold?: number; review_flag_threshold?: number } | null>(null);

  useEffect(() => {
    if (!projectId) { setEffective(null); return; }
    api.getProjectSettings(projectId)
      .then((res) => setEffective(res?.effective || null))
      .catch(() => setEffective(null));
  }, [projectId]);

  const trustLevel = (effective?.trust_level || 'SHADOW') as 'SHADOW' | 'ASSISTED' | 'AUTONOMOUS';
  const reviewAt = effective?.review_flag_threshold;
  const autoAt = effective?.auto_transition_threshold;
  const trustCopy: Record<string, string> = {
    SHADOW: 'Shadow mode: WIPIT only suggests. A card with a suggestion waits in In Review: accept it here, or reject it to send the card back. Nothing is marked Done without you.',
    ASSISTED: 'Assisted mode: starting work is applied automatically; completion moves wait for you here.',
    AUTONOMOUS: 'Autonomous mode: confident updates on the default branch are applied automatically; everything else waits for you here.',
  };

  const handleAction = async (id: string, action: 'APPROVE' | 'REJECT') => {
    setProcessingId(id);
    try {
      await api.reviewReconciliation(id, action);
      onReviewResolved(id, action);
    } catch (err) {
      alert(`Failed to ${action.toLowerCase()} review: ${err}`);
    } finally {
      setProcessingId(null);
    }
  };

  // ----- Unified inbox (improve02 §9.3): every PROPOSED decision, grouped by kind
  type InboxTab = 'ALL' | 'BOARD' | 'ASSIGNMENTS' | 'AUTHORS' | 'QUESTIONS' | 'TRUST';
  const [tab, setTab] = useState<InboxTab>('ALL');
  const [pending, setPending] = useState<AIDecision[]>([]);
  const [questions, setQuestions] = useState<OpenQuestionItem[]>([]);
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [focusIndex, setFocusIndex] = useState(0);
  const [bulkBusy, setBulkBusy] = useState(false);

  const loadInbox = React.useCallback(async () => {
    if (!projectId) return;
    try {
      await api.getCalibration(projectId).catch(() => undefined);   // refreshes trust proposals
      const [decisions, qs] = await Promise.all([
        api.getDecisions({ project_id: projectId, status: ['PROPOSED'], limit: 500 }),
        api.listOpenQuestions({ project_id: projectId }),
      ]);
      setPending(decisions);
      setQuestions(qs.filter((q) => q.status === 'OPEN'));
    } catch {
      /* inbox stays as last loaded */
    }
  }, [projectId]);

  useEffect(() => { loadInbox(); }, [loadInbox, reviews.length]);

  const byKind = (kind: string) => pending.filter((d) => d.kind === kind);
  const commitDecisions = new Map(byKind('COMMIT_MATCH').map((d) => [d.id, d]));
  const assignments = byKind('ASSIGNMENT');
  const trustProposals = byKind('TRUST_PROPOSAL');

  const resolve = async (decision: AIDecision, action: 'ACCEPT' | 'REJECT') => {
    try {
      await api.resolveDecision(decision.id, { action });
      await loadInbox();
      onRefreshData?.();
    } catch (err) {
      alert(`Could not ${action.toLowerCase()}: ${err instanceof Error ? err.message : err}`);
    }
  };

  // Bulk: only suggestions at/above the auto threshold whose score bucket is calibrated (n>=20) at >=90% agreement.
  const bulkEligible = reviews.filter((r) => {
    const d = r.decision_id ? commitDecisions.get(r.decision_id) : undefined;
    const cal = d?.calibration;
    return autoAt !== undefined && r.confidence_score >= autoAt && !!cal
      && (cal.sample_size ?? 0) >= 20 && (cal.agreement_rate ?? 0) >= 0.9;
  });
  const acceptBulk = async () => {
    setBulkBusy(true);
    try {
      for (const r of bulkEligible) await api.reviewReconciliation(r.id, 'APPROVE');
      onRefreshData?.();
      await loadInbox();
    } finally {
      setBulkBusy(false);
    }
  };

  // Keyboard: J/K move, A accept, R reject (board moves), ignored while typing.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const el = e.target as HTMLElement;
      if (el && (el.tagName === 'INPUT' || el.tagName === 'TEXTAREA' || el.tagName === 'SELECT')) return;
      if (e.ctrlKey || e.metaKey || e.altKey) return;
      if (!(tab === 'ALL' || tab === 'BOARD') || reviews.length === 0) return;
      const key = e.key.toLowerCase();
      if (key === 'j') setFocusIndex((i) => Math.min(i + 1, reviews.length - 1));
      else if (key === 'k') setFocusIndex((i) => Math.max(i - 1, 0));
      else if (key === 'a' && reviews[focusIndex]) handleAction(reviews[focusIndex].id, 'APPROVE');
      else if (key === 'r' && reviews[focusIndex]) handleAction(reviews[focusIndex].id, 'REJECT');
      else return;
      e.preventDefault();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  });

  // Commit authors WIPit couldn't connect to anyone. The server works this out from the commit history and the
  // identities it knows (GitHub-confirmed emails, mapped ones), so it matches what the reconciler does.
  const [unknownAuthors, setUnknownAuthors] = useState<UnmappedAuthor[]>([]);
  const [teammates, setTeammates] = useState<Array<{ user_id: string; name: string; email: string }>>([]);
  const [authorError, setAuthorError] = useState<string | null>(null);

  const loadAuthors = async () => {
    if (!projectId) { setUnknownAuthors([]); setTeammates([]); return; }
    try {
      const [authors, teams] = await Promise.all([api.getUnmappedAuthors(projectId), api.getTeams(projectId)]);
      setUnknownAuthors(authors);
      const seen = new Map<string, { user_id: string; name: string; email: string }>();
      teams.teams.forEach((t) => t.members.forEach((m) => seen.set(m.user_id, { user_id: m.user_id, name: m.name, email: m.email })));
      setTeammates(Array.from(seen.values()));
    } catch (err) {
      setAuthorError(err instanceof Error ? err.message : String(err));
    }
  };
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => { loadAuthors(); }, [projectId, commits.length]);

  // "This is {teammate}": remember the email and credit their earlier commits.
  const mapAuthor = async (email: string, userId: string) => {
    if (!projectId || !userId) return;
    setIsResolvingAuthor(true);
    setAuthorError(null);
    try {
      await api.mapAuthor(projectId, email, userId);
      setMappingAuthor(null);
      setSelectedUserId('');
      await loadAuthors();
      if (onRefreshData) onRefreshData();
    } catch (err) {
      setAuthorError(err instanceof Error ? err.message : String(err));
    } finally {
      setIsResolvingAuthor(false);
    }
  };

  const handleIgnoreAuthor = async (email: string) => {
    if (!projectId) return;
    try {
      await api.ignoreAuthor(projectId, email);
      await loadAuthors();
    } catch (err) {
      setAuthorError(err instanceof Error ? err.message : String(err));
    }
  };

  return (
    <div className="flex-1 overflow-y-auto">
      <div className="px-4 sm:px-7 pt-6 pb-12 w-full max-w-[1600px] mx-auto space-y-6">
      <PageHead
        title="Reviews"
        meta={<>
          {trustCopy[trustLevel]}
          {reviewAt !== undefined && (
            <> Suggestions appear from a match score of {reviewAt.toFixed(2)}{trustLevel !== 'SHADOW' && autoAt !== undefined ? `; automatic moves need ${autoAt.toFixed(2)} or more` : ''}.</>
          )}
        </>}
        figure={((n) => ({ value: n, label: n === 1 ? 'decision waiting on you' : 'decisions waiting on you', tone: n ? 'warn' as const : 'ok' as const }))(reviews.length + assignments.length + unknownAuthors.length + questions.length + trustProposals.length)}
      />

      {/* Inbox tabs */}
      <div className="flex flex-wrap items-center gap-1.5 pb-3 border-b-[3px] border-ink" role="tablist" aria-label="Review inbox">
        {([
          ['ALL', 'All', reviews.length + assignments.length + unknownAuthors.length + questions.length + trustProposals.length],
          ['BOARD', 'Board moves', reviews.length],
          ['ASSIGNMENTS', 'Assignments', assignments.length],
          ['AUTHORS', 'Unmapped authors', unknownAuthors.length],
          ['QUESTIONS', 'Open questions', questions.length],
          ['TRUST', 'Trust proposals', trustProposals.length],
        ] as const).map(([id, label, count]) => (
          <button key={id} role="tab" aria-selected={tab === id} onClick={() => setTab(id)}
            className={`px-3 h-8 rounded-lg text-[13px] font-bold border transition-colors ${tab === id ? 'bg-ink text-white border-ink' : 'bg-white text-slate-700 border-rule hover:border-slate-400'}`}>
            {label} <span className={`ml-1 mono text-[11.5px] font-medium ${tab === id ? 'text-violet-300' : 'text-slate-500'}`}>{count}</span>
          </button>
        ))}
        {(tab === 'ALL' || tab === 'BOARD') && reviews.length > 0 && (
          <span className="ml-auto flex items-center gap-2 text-[11px] text-slate-500">
            <span className="hidden sm:inline">Keys: J/K move · A accept · R reject</span>
            <button onClick={acceptBulk} disabled={bulkBusy || bulkEligible.length === 0}
              title="Only suggestions at or above the auto threshold whose score range you agreed with ≥90% of the time (≥20 decisions)"
              className="px-2.5 py-1 rounded-lg border border-slate-200 bg-white font-semibold text-slate-700 disabled:opacity-40">
              Accept all calibrated ({bulkEligible.length})
            </button>
          </span>
        )}
      </div>

      {(tab === 'ALL' || tab === 'TRUST') && trustProposals.map((d) => (
        <div key={d.id} className="p-4 rounded-2xl bg-white border border-purple-200 shadow-xs flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div className="text-xs">
            <div className="font-semibold text-slate-900">{d.output?.summary}</div>
            <div className="text-slate-500 mt-0.5">WIPIT never changes its own trust level; this takes effect only if you accept. <WhyLink decisionId={d.id} onResolved={loadInbox} /></div>
          </div>
          <div className="flex gap-2 shrink-0">
            <button onClick={() => resolve(d, 'REJECT')} className="px-3 py-1.5 rounded-xl border border-slate-200 text-xs font-semibold text-slate-600">Not now</button>
            <button onClick={() => resolve(d, 'ACCEPT')} className="px-3 py-1.5 rounded-xl bg-purple-600 text-white text-xs font-semibold">Switch to {String(d.output?.to || '').toLowerCase()}</button>
          </div>
        </div>
      ))}

      {(tab === 'ALL' || tab === 'QUESTIONS') && questions.map((q) => (
        <div key={q.id} className={`p-4 rounded-2xl border text-xs space-y-2 ${q.severity === 'BLOCKING' ? 'bg-red-50/50 border-red-200' : 'bg-white border-slate-200'}`}>
          <div className="flex items-start gap-2">
            <span className={`px-1.5 py-0.5 rounded text-[11px] font-semibold ${q.severity === 'BLOCKING' ? 'bg-red-100 text-red-800' : 'bg-amber-100 text-amber-800'}`}>{q.severity}</span>
            <div className="flex-1"><div className="font-semibold text-slate-900">{plainText(q.text)}</div>{q.why_it_matters && <div className="text-slate-500">{plainText(q.why_it_matters)}</div>}</div>
            <WhyLink decisionId={q.decision_id} />
          </div>
          <div className="flex gap-2">
            <input value={answers[q.id] || ''} onChange={(e) => setAnswers((p) => ({ ...p, [q.id]: e.target.value }))}
              placeholder="Answer" className="flex-1 px-2.5 py-1.5 rounded-lg border border-slate-200 bg-white" />
            <button disabled={!(answers[q.id] || '').trim()} onClick={() => api.updateOpenQuestion(q.id, 'ANSWERED', answers[q.id]).then(loadInbox)}
              className="px-2.5 py-1 rounded-lg bg-purple-600 text-white font-semibold disabled:opacity-40">Save</button>
            <button onClick={() => api.updateOpenQuestion(q.id, 'DISMISSED').then(loadInbox)} className="px-2.5 py-1 rounded-lg border border-slate-200 font-semibold text-slate-600">Dismiss</button>
          </div>
        </div>
      ))}

      {(tab === 'ALL' || tab === 'ASSIGNMENTS') && assignments.map((d) => (
        <div key={d.id} className="p-4 rounded-2xl bg-white border border-slate-200 text-xs flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div>
            <div className="font-semibold text-slate-900">{d.output?.summary || 'Suggested owner'} for “{d.output?.title || d.inputs?.task}”</div>
            <div className="text-slate-500 mt-0.5 flex items-center gap-2">
              {d.confidence !== null && d.confidence !== undefined && <span>{confidenceLabel(d.confidence)} ({d.confidence.toFixed(2)})</span>}
              {d.output?.note && <span>{d.output.note}</span>}
              <WhyLink decisionId={d.id} onResolved={loadInbox} />
            </div>
          </div>
          <div className="flex gap-2 shrink-0">
            <button onClick={() => resolve(d, 'REJECT')} className="px-3 py-1.5 rounded-xl border border-slate-200 font-semibold text-slate-600">Reject</button>
            <button onClick={() => resolve(d, 'ACCEPT')} className="px-3 py-1.5 rounded-xl bg-purple-600 text-white font-semibold">Accept</button>
          </div>
        </div>
      ))}

      {/* Unknown Author Prompts Banner (Phase 3.4) */}
      {(tab === 'ALL' || tab === 'AUTHORS') && unknownAuthors.length > 0 && (
        <div className="p-5 rounded-2xl bg-amber-50/70 border border-amber-200 space-y-3">
          <div className="flex items-center gap-2 text-xs font-semibold text-amber-900">
            <Users className="w-4 h-4 text-amber-600" />
            <span>Commits from people WIPit couldn't match ({unknownAuthors.length})</span>
          </div>
          <p className="text-xs text-amber-700 leading-relaxed">
            These commits were made with an email WIPit doesn't know. Tell WIPit who each one is and their earlier commits are credited too.
            To bring someone new onto the project, invite them from the Team page. They need a WIPit account.
          </p>
          {authorError && <p role="alert" className="text-xs text-rose-700">{authorError}</p>}

          <div className="space-y-2 pt-1">
            {unknownAuthors.map(author => (
              <div
                key={author.email}
                className="p-3 bg-white border border-amber-200/80 rounded-xl flex flex-col sm:flex-row sm:items-center justify-between gap-2 shadow-2xs"
              >
                <div>
                  <span className="font-semibold text-xs text-slate-900">{author.name}</span>
                  {author.github_login && <span className="text-[11px] text-slate-500 ml-2">@{author.github_login}</span>}
                  <span className="text-slate-400 font-mono text-[11px] ml-2">&lt;{author.email}&gt;</span>
                  <span className="text-[11px] bg-amber-100 text-amber-800 font-mono px-1.5 py-0.5 rounded ml-2">
                    {author.commits} commit{author.commits > 1 ? 's' : ''}
                  </span>
                </div>

                <div className="flex items-center gap-2 self-end sm:self-auto">
                  {mappingAuthor === author.email ? (
                    <div className="flex items-center gap-1.5">
                      <select
                        value={selectedUserId}
                        onChange={(e) => setSelectedUserId(e.target.value)}
                        className="px-2 py-1 text-xs border border-slate-300 rounded-lg bg-white"
                      >
                        <option value="">Who is this?</option>
                        {teammates.map(u => (
                          <option key={u.user_id} value={u.user_id}>{u.name} ({u.email})</option>
                        ))}
                      </select>
                      <button
                        type="button"
                        onClick={() => mapAuthor(author.email, selectedUserId)}
                        disabled={!selectedUserId || isResolvingAuthor}
                        className="px-2.5 py-1 bg-purple-600 hover:bg-purple-700 text-white text-xs font-semibold rounded-lg disabled:opacity-50"
                      >
                        Save
                      </button>
                      <button
                        type="button"
                        onClick={() => setMappingAuthor(null)}
                        className="p-1 text-slate-400 hover:text-slate-600"
                      >
                        <X className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  ) : (
                    <>
                      <button
                        type="button"
                        onClick={() => setMappingAuthor(author.email)}
                        disabled={isResolvingAuthor}
                        className="px-2.5 py-1 rounded-lg border border-slate-200 bg-white text-slate-700 hover:bg-slate-50 text-xs font-semibold flex items-center gap-1 transition-colors"
                      >
                        <Link2 className="w-3 h-3 text-purple-600" />
                        <span>Pick a teammate</span>
                      </button>

                      {author.suggestions[0] && (
                        <button
                          type="button"
                          onClick={() => mapAuthor(author.email, author.suggestions[0].user_id)}
                          disabled={isResolvingAuthor}
                          className="px-2.5 py-1 rounded-lg bg-purple-600 hover:bg-purple-700 text-white text-xs font-semibold flex items-center gap-1 shadow-2xs transition-colors"
                          title="WIPit thinks this is the same person, based on the name or email"
                        >
                          <Check className="w-3 h-3" />
                          <span>It's {author.suggestions[0].name}</span>
                        </button>
                      )}

                      <button
                        type="button"
                        onClick={() => handleIgnoreAuthor(author.email)}
                        className="p-1.5 text-slate-400 hover:text-slate-600 rounded-lg hover:bg-slate-100 transition-colors"
                        title="Not a teammate (a bot or a one-off contributor)"
                      >
                        <EyeOff className="w-3.5 h-3.5" />
                      </button>
                    </>
                  )}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Review Items List */}
      {!(tab === 'ALL' || tab === 'BOARD') ? null : reviews.length === 0 ? (
        <div className="p-16 rounded-2xl bg-white border border-slate-200 shadow-xs text-center space-y-3">
          <div className="w-12 h-12 rounded-full bg-emerald-50 border border-emerald-200 text-emerald-600 mx-auto flex items-center justify-center">
            <Sparkles className="w-6 h-6" />
          </div>
          <h3 className="text-sm font-semibold text-slate-800">Nothing left to review</h3>
          <p className="text-xs text-slate-500 max-w-sm mx-auto">
            Nothing waiting for you. {trustCopy[trustLevel]}
          </p>
        </div>
      ) : (
        <div className="space-y-4">
          {reviews.map((item, itemIndex) => {
            const isBusy = processingId === item.id;

            return (
              <div
                key={item.id}
                onClick={() => setFocusIndex(itemIndex)}
                className={`p-5 rounded-2xl bg-white border shadow-card hover:shadow-card-hover transition-all space-y-4 ${itemIndex === focusIndex ? 'border-purple-400 ring-2 ring-purple-500/10' : 'border-slate-200'}`}
              >
                {/* Top Row: Task Title & Proposed Status */}
                <div className="flex items-start justify-between gap-4">
                  <div>
                    <span className="text-[11px] font-mono text-slate-400 font-semibold">
                      Target Task
                    </span>
                    <h3 className="font-semibold text-base text-slate-900">
                      {item.task_title || `Task #${item.task_id.slice(0, 8)}`}
                    </h3>
                  </div>

                  <StatusChange item={item} />
                </div>

                {/* Middle Row: AI Semantic Reasoning & Confidence */}
                <div className="p-3.5 rounded-xl bg-purple-50/50 border border-purple-100 space-y-2">
                  <div className="flex items-center justify-between text-xs">
                    <span className="flex items-center space-x-1.5 font-semibold text-purple-900">
                      <Bot className="w-4 h-4 text-purple-600" />
                      <span>Suggested by WIPIT</span>
                      <WhyLink decisionId={item.decision_id} onResolved={() => onRefreshData?.()} />
                    </span>
                    <span className="font-semibold text-purple-700" title="Match score; not yet calibrated against your past decisions">
                      {confidenceLabel(item.confidence_score)} ({item.confidence_score.toFixed(2)})
                    </span>
                  </div>
                  <p className="text-xs text-slate-700 leading-relaxed font-sans">
                    {item.reasoning}
                  </p>
                </div>

                {/* Bottom Row: Git Commit Metadata & Human Decision Actions */}
                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pt-2 border-t border-slate-100 text-xs">
                  <div className="flex items-center space-x-2 text-slate-500 font-mono">
                    <GitCommit className="w-3.5 h-3.5 text-purple-600" />
                    <span className="font-semibold text-slate-800">
                      {item.commit_sha ? item.commit_sha.slice(0, 7) : 'Commit'}
                    </span>
                    <span className="text-slate-300">•</span>
                    <span className="truncate max-w-xs">{item.commit_message || 'Commit update'}</span>
                    {item.commit_author && (
                      <>
                        <span className="text-slate-300">•</span>
                        <span className="text-slate-600 font-sans">{item.commit_author}</span>
                      </>
                    )}
                  </div>

                  {/* Action Buttons */}
                  <div className="flex items-center space-x-2 shrink-0 self-end sm:self-auto">
                    <button
                      onClick={() => handleAction(item.id, 'REJECT')}
                      disabled={isBusy}
                      className="flex items-center space-x-1 px-3 py-1.5 rounded-xl border border-slate-200 hover:bg-red-50 hover:text-red-600 hover:border-red-200 text-slate-600 font-semibold transition-colors disabled:opacity-50"
                    >
                      <X className="w-3.5 h-3.5" />
                      <span>Reject</span>
                    </button>

                    <button
                      onClick={() => handleAction(item.id, 'APPROVE')}
                      disabled={isBusy}
                      className="flex items-center space-x-1 px-4 py-1.5 rounded-xl bg-purple-600 hover:bg-purple-700 text-white font-semibold shadow-xs transition-all active:scale-[0.98] disabled:opacity-50"
                    >
                      <Check className="w-3.5 h-3.5" />
                      <span>{item.new_status === 'DONE' ? 'Accept & mark Done' : 'Accept'}</span>
                    </button>
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      )}
      </div>
    </div>
  );
};
