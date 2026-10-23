import Console from "../components/Console";
import { getRecentChains, listApprovals, listProposals, isFixtureMode } from "../lib/api";

// Always render against the latest SOC state (or fixtures when no backend is set).
export const dynamic = "force-dynamic";

export default async function Page() {
  const [chains, approvals, proposals] = await Promise.all([getRecentChains(), listApprovals(), listProposals()]);
  return <Console chains={chains} approvals={approvals} proposals={proposals} fixtureMode={isFixtureMode} />;
}
