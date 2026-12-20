/**
 * Whether a person's role can take a task of the given role.
 * Mirrors `_compatible` in backend/app/core/planning/scheduler.py: keep the two in sync.
 */
export function roleFits(memberRole?: string | null, taskRole?: string | null): boolean {
  const task = (taskRole || 'FULLSTACK').toUpperCase();
  const member = (memberRole || 'FULLSTACK').toUpperCase();
  if (task === member) return true;
  if (member === 'FULLSTACK' && ['FRONTEND', 'BACKEND', 'FULLSTACK'].includes(task)) return true;
  if (task === 'FULLSTACK' && ['FRONTEND', 'BACKEND'].includes(member)) return true;
  return false;
}
