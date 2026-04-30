/**
 * MySubmissions — Developer's view of their own onboarding requests.
 *
 * Backend (alembic 045) scopes GET /api/onboarding to submitted_by =
 * user.email when the caller is a `developer`, so the data hook used by
 * the underlying OnboardingApprovals page already returns only the right
 * rows. We pre-select the 'my-submissions' filter so the developer
 * lands on a clean, single-purpose queue.
 */
import OnboardingApprovals from './OnboardingApprovals';

export default function MySubmissions() {
  return (
    <OnboardingApprovals
      defaultFilter="my-submissions"
      hideTabs
      title="My submissions"
    />
  );
}
