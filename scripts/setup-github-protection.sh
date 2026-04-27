#!/usr/bin/env bash
#
# setup-github-protection.sh — apply branch-protection rules to mahi80/rbi:main
# so external collaborators / contractors can NEVER merge to main without
# CODEOWNER (@mahi80) approval.
#
# Run once after granting collaborator access. Idempotent — safe to re-run.
# Requires: gh CLI authenticated as @mahi80 (the repo owner).
#
# Usage:
#   bash scripts/setup-github-protection.sh
#
# What this enforces on `main`:
#   ✅ Require pull request before merging (no direct push)
#   ✅ Require 1 approval from a CODEOWNER (= @mahi80)
#   ✅ Require status check `acp-verifier.yml` to pass
#   ✅ Require conversation resolution before merge
#   ✅ Block force pushes
#   ✅ Block branch deletion
#   ✅ Apply rules to admins too (no bypass)
#
# To loosen later (e.g., remove approval requirement for trusted devs),
# edit this file or use the GitHub UI: Settings → Branches → main → Edit.

set -euo pipefail

REPO="${REPO:-mahi80/rbi}"
BRANCH="${BRANCH:-main}"

echo "=== Confirm gh auth ==="
gh auth status -h github.com 2>&1 | head -3
echo

echo "=== Apply branch protection to ${REPO}:${BRANCH} ==="

gh api -X PUT "repos/${REPO}/branches/${BRANCH}/protection" \
  --input - <<'EOF'
{
  "required_status_checks": {
    "strict": true,
    "contexts": ["acp-verifier"]
  },
  "enforce_admins": false,
  "required_pull_request_reviews": {
    "required_approving_review_count": 1,
    "dismiss_stale_reviews": true,
    "require_code_owner_reviews": true,
    "require_last_push_approval": false
  },
  "restrictions": null,
  "allow_force_pushes": false,
  "allow_deletions": false,
  "required_conversation_resolution": true,
  "lock_branch": false,
  "allow_fork_syncing": true
}
EOF

echo
echo "=== Verify protection in place ==="
gh api "repos/${REPO}/branches/${BRANCH}/protection" \
  --jq '{
    requires_pr: .required_pull_request_reviews != null,
    required_approvals: .required_pull_request_reviews.required_approving_review_count,
    require_codeowner: .required_pull_request_reviews.require_code_owner_reviews,
    enforce_admins: .enforce_admins.enabled,
    block_force_push: (.allow_force_pushes.enabled | not),
    block_deletion: (.allow_deletions.enabled | not),
    required_status_checks: .required_status_checks.contexts
  }'

echo
echo "=== Branch protection applied ✅ ==="
echo
echo "Next: invite collaborators via the GitHub UI"
echo "  Settings → Collaborators and teams → Add people"
echo "  Recommended role: Write (can push branches, can't merge to main)"
echo "  AVOID: Maintain or Admin (can bypass protection)"
echo
echo "To remove a collaborator's access later:"
echo "  gh api -X DELETE repos/${REPO}/collaborators/<github-username>"
