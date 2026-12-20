# Branch protection: settings to enable later

Nothing on this page is active. Enable it in GitHub under **Settings > Rules > Rulesets**
once the pilot workflow has been tried with a few pull requests.

## Before you start

- **Plan:** on a free personal account, rules and required code owner reviews are not enforced
  in a *private* repository. GitHub Pro is needed (students can apply through GitHub Education).
  Check the current terms on GitHub before relying on this.
- **Accounts:** you cannot approve your own pull request. To demonstrate real approvals, the
  roles need at least two GitHub accounts. `@org/team` owners work only in an organization.

## `permit/shared`, `permit-occupancy/shared`, `operations/shared` (ISO 19650: Shared)

| Setting | Value | Why |
|---|---|---|
| Require a pull request before merging | on | Work enters Shared only through a visible request |
| Required approvals | 1 | Check by the lead appointed party |
| Require status checks to pass | `check` (workflow *CDE checks*) | Automated check before sharing |
| Block force pushes, restrict deletions | on | Keeps the audit trail |

The workflow runs only when a model folder or `requirements/` changes. If the status check is
required, a pull request that changes only `docs/` would wait for it forever. Remove the
`paths:` filter from the workflow when you make the check required.

## `main` (ISO 19650: Published)

| Setting | Value | Why |
|---|---|---|
| Require a pull request before merging | on | Publishing is a formal step |
| Required approvals | 2 | Inspection firm and local authority |
| Require review from Code Owners | on | Uses CODEOWNERS |
| Dismiss stale approvals when new commits are pushed | on | An approval covers one exact state |
| Require conversation resolution | on | Comments are answered before publishing |
| Require status checks to pass | `check` | As above |
| Block force pushes, restrict deletions | on | Published information cannot be rewritten |

## Tags (milestones)

Add a tag ruleset for `M*`: restrict updates and deletions, so a milestone cannot be moved.

## Limits to discuss in the thesis

- If a line in CODEOWNERS lists several owners, approval by **any one** of them is enough.
  GitHub cannot express "inspection firm **and then** local authority". The required order stays
  in `responsibility_matrix.csv` and has to be followed by people.
- GitHub does not restrict who may *read* a branch. ISO 19650 expects work in progress to be
  visible only to its own task team; here everyone with access to the repository can see it.
