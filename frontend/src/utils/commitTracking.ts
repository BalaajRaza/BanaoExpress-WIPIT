import { User } from '../types';

/**
 * WIPit credits commits by the email they were made with. A person is "set up" once GitHub is connected or they
 * have confirmed at least one commit email themselves; until then their work may go uncredited.
 */
export function commitTrackingReady(user: User | null | undefined): boolean {
  if (!user) return true;
  if (user.github_login) return true;
  return (user.identities || []).some(
    (i) => i.identity_type === 'EMAIL' && (i.source === 'USER_CLAIMED' || i.source === 'GITHUB_VERIFIED'),
  );
}

/** Ask the account menu to open the GitHub and commit emails dialog (it lives in the header). */
export const OPEN_GITHUB_SETUP = 'wipit:open-github-setup';
export function openGithubSetup(): void {
  window.dispatchEvent(new Event(OPEN_GITHUB_SETUP));
}

// "Not now" hides the reminder for a while, a little longer each time, so it never nags but doesn't vanish.
const SNOOZE_DAYS = [1, 3, 7, 14];
const key = (userId: string) => `wipit_tracking_snooze_${userId}`;

function readSnooze(userId: string): { until: number; count: number } {
  try {
    const raw = JSON.parse(localStorage.getItem(key(userId)) || 'null');
    if (raw && typeof raw.until === 'number' && typeof raw.count === 'number') return raw;
  } catch { /* ignore */ }
  return { until: 0, count: 0 };
}

export function reminderSnoozed(userId: string): boolean {
  return Date.now() < readSnooze(userId).until;
}

export function snoozeReminder(userId: string): number {
  const { count } = readSnooze(userId);
  const days = SNOOZE_DAYS[Math.min(count, SNOOZE_DAYS.length - 1)];
  try {
    localStorage.setItem(key(userId), JSON.stringify({ until: Date.now() + days * 86_400_000, count: count + 1 }));
  } catch { /* storage full or blocked: the reminder simply comes back next visit */ }
  return days;
}
