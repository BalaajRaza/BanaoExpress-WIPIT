import React, { useState } from 'react';
import { GitBranch } from 'lucide-react';
import { User } from '../../types';
import { commitTrackingReady, openGithubSetup, reminderSnoozed, snoozeReminder } from '../../utils/commitTracking';

/**
 * A quiet strip under the top bar for people whose commits WIPit can't yet tie to them. It never blocks anything:
 * "Not now" hides it for a day, then 3, 7 and 14 days, and it disappears for good once GitHub is connected or an
 * email is confirmed.
 */
export const CommitTrackingNudge: React.FC<{ user: User | null }> = ({ user }) => {
  const [hidden, setHidden] = useState(false);
  if (!user || hidden || commitTrackingReady(user) || reminderSnoozed(user.id)) return null;

  return (
    <div role="region" aria-label="Commit tracking"
      className="flex items-center gap-3 px-4 py-2 bg-purple-50 border-b border-purple-100 text-xs text-purple-900">
      <GitBranch className="w-4 h-4 shrink-0 text-purple-600" />
      <p className="flex-1 min-w-0">
        <span className="font-semibold">Make sure your commits count.</span>{' '}
        <span className="text-purple-800/80">
          WIPit links commits to you by email. Connect GitHub or confirm the email you commit with.
        </span>
      </p>
      <button type="button" onClick={openGithubSetup}
        className="shrink-0 px-3 py-1.5 rounded-lg bg-purple-600 hover:bg-purple-700 text-white font-semibold">
        Set up
      </button>
      <button type="button" onClick={() => { snoozeReminder(user.id); setHidden(true); }}
        className="shrink-0 px-2 py-1.5 rounded-lg text-purple-700 hover:bg-purple-100 font-medium">
        Not now
      </button>
    </div>
  );
};
