/**
 * CIOQueue — CIO's final-approval queue.
 *
 * GET /api/onboarding returns org-wide rows for cio + admin. We lock
 * the filter to PENDING_CIO_APPROVAL so the CIO lands on the work
 * that's actually waiting on them.
 */
import OnboardingApprovals from './OnboardingApprovals';

export default function CIOQueue() {
  return (
    <OnboardingApprovals
      defaultFilter="pending_cio"
      hideTabs
      title="CIO Approval Queue"
    />
  );
}
