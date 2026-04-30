/**
 * BUQueue — BU Owner's review queue.
 *
 * Backend (alembic 045) scopes GET /api/onboarding to bu_name =
 * user.bu_name when the caller is a pinned `bu_head`, and
 * /api/onboarding/{id}/bu-approve refuses cross-BU approvals. So the
 * data + actions are already BU-isolated by the time they reach this
 * page; we just lock the filter to the BU-pending tab.
 */
import OnboardingApprovals from './OnboardingApprovals';

export default function BUQueue() {
  return (
    <OnboardingApprovals
      defaultFilter="pending_bu"
      hideTabs
      title="BU Approval Queue"
    />
  );
}
