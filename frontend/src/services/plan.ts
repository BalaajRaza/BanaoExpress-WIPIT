/**
 * The pricing tier a visitor picked on the landing page. It is carried through sign-up in sessionStorage (same
 * lifetime as the session) so onboarding can read it after sign-in. Nothing here bills or enforces limits.
 */
export type PlanId = 'free' | 'team' | 'business' | 'enterprise';

export const PLAN_LABEL: Record<PlanId, string> = {
  free: 'Free',
  team: 'Team (Pro)',
  business: 'Business',
  enterprise: 'Enterprise',
};

const KEY = 'wipit_selected_plan';

export function isPlanId(value: unknown): value is PlanId {
  return value === 'free' || value === 'team' || value === 'business' || value === 'enterprise';
}

export const selectedPlan = {
  get(): PlanId | null {
    try {
      const v = window.sessionStorage.getItem(KEY);
      return isPlanId(v) ? v : null;
    } catch {
      return null;
    }
  },
  set(plan: PlanId): void {
    try {
      window.sessionStorage.setItem(KEY, plan);
    } catch {
      /* storage unavailable: the choice lasts for this page only */
    }
  },
  clear(): void {
    try {
      window.sessionStorage.removeItem(KEY);
    } catch {
      /* ignore */
    }
  },
};
