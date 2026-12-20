import React from 'react';
import { ArrowRight } from 'lucide-react';
import { Reconciliation } from '../types';

const LABELS: Record<string, string> = { TO_DO: 'To Do', IN_REVIEW: 'In Review', DONE: 'Done' };

/** A status as people read it ("In Review", never "IN_REVIEW"). */
export const statusLabel = (status?: string | null): string =>
  status ? LABELS[status] ?? status.replace(/_/g, ' ').toLowerCase() : '';

/** Where a commit match stands. Only 'APPLIED' and 'APPROVED' actually happened. */
export type ReviewState = 'WAITING' | 'REJECTED' | 'APPROVED' | 'APPLIED';

export const reviewState = (r: Pick<Reconciliation, 'is_approved' | 'is_auto_applied'>): ReviewState => {
  if (r.is_auto_applied) return 'APPLIED';
  if (r.is_approved === true) return 'APPROVED';
  if (r.is_approved === false) return 'REJECTED';
  return 'WAITING';
};

export const REVIEW_STATE_LABEL: Record<ReviewState, string> = {
  WAITING: 'Waiting for approval',
  REJECTED: 'Rejected',
  APPROVED: 'Approved',
  APPLIED: 'Done by WIPit',
};

interface Props {
  item: Pick<Reconciliation, 'previous_status' | 'new_status' | 'is_approved' | 'is_auto_applied'>;
}

/**
 * The move behind a commit match. A suggestion that is waiting (or was rejected) is worded as a suggestion, so it
 * never reads as if the card had moved there.
 */
export const StatusChange: React.FC<Props> = ({ item }) => {
  const state = reviewState(item);
  const to = (
    <span className={`px-2 py-0.5 rounded border ${state === 'REJECTED'
      ? 'bg-slate-50 text-slate-500 border-slate-200 line-through'
      : 'bg-purple-50 text-purple-700 border-purple-200'}`}>
      {statusLabel(item.new_status)}
    </span>
  );
  return (
    <span className="flex items-center space-x-1.5 text-[11px] font-semibold shrink-0">
      {state === 'WAITING' || state === 'REJECTED' ? (
        <>
          <span className="text-slate-500">Suggested:</span>
          {to}
        </>
      ) : (
        <>
          <span className="px-2 py-0.5 rounded bg-slate-100 text-slate-700 border border-slate-200">
            {statusLabel(item.previous_status)}
          </span>
          <ArrowRight className="w-3 h-3 text-purple-600" />
          {to}
        </>
      )}
    </span>
  );
};
