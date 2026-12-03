# Ack workflow event policy

## Audit decision

Reviewed `ansible/molecule` for AAP-103650. The affected event entry point is
`.github/workflows/ack.yml`. Retain `pull_request_target` for this workflow.
An administrator must explicitly approve an Actions event policy scoped to this
workflow file. Approval has **not** been verified by this local audit.

The ack automation labels pull requests, verifies required labels, updates release
drafts, adds items to the DevTools project, and enables auto-merge for selected
bots. Fork pull requests need privileged metadata operations. Changing the trigger
to `pull_request` would remove write permissions and secrets for forks and break
that automation. Keep ordinary build and test jobs on their existing triggers.

## Trust and permissions

The implementation is in `ansible/team-devtools/.github/workflows/ack.yml@main`.
Its checkout must use the caller repository's default branch and disable persisted
credentials. It must never check out a PR head or merge ref, execute PR-provided
scripts, or download and execute PR artifacts. Actions are pinned to commit SHAs.
PR metadata must be passed to shell commands through environment variables.

The shared job needs `checks: write`, `contents: write`, and
`pull-requests: write` for checks, release drafts, labels, and bot merge operations.
The optional bot token grants project access and auto-merge capability. Review its
repository and project scope separately. A reusable workflow cannot elevate the
permissions granted by its caller. This exception does not authorize other files.

## Rollout and verification

1. Merge the shared workflow hardening in team-devtools before relying on it here.
2. Have an organization or enterprise administrator approve the workflow-specific
   event policy and record the policy reference in AAP-103650.
3. Open a fork PR and verify ack runs, labels are checked, and label changes rerun
   the check. Confirm logs show a default-branch checkout and no fork execution.
4. Verify merge-queue checks where configured, issue project enrollment where
   configured, and auto-merge for an eligible bot PR with the optional token.
5. Record results and PR links in AAP-103650 and remaining policy dependencies in
   ANSTRAT-2624. Coordinate shared workflow changes with the Portal team because
   `ansible/ansible-backstage-plugins` also consumes ack.

Live fork, merge-queue, bot-token, and administrator-policy verification remains
pending; local validation cannot establish those results.

[GitHub trigger security guidance](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#pull_request_target)
