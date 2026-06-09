# Remediation Catalog

`scripts/seed_issues.py` files two issues on the fork. Each maps to an
active refactor called out in Superset's `CLAUDE.md` and is small enough for
Devin to drive end-to-end: clone → branch → fix → run pre-commit → push →
open PR.

Each issue carries the **`devin-remediate`** label. That label is the only
signal the orchestrator needs — `_github_tick` in `app/pollers.py` queries
issues filtered by it and dispatches any it hasn't seen before.

| # | Title                                                            |
|---|------------------------------------------------------------------|
| 1 | `refactor: convert one small JS module to TypeScript (no `any`)` |
| 2 | `chore: add type hints to one small Python module`               |

## Why these two

Each issue clears three filters:

- **Mechanical acceptance check.** Every fix has a green/red signal Devin
  can self-verify (`pre-commit run`, `npm run type`). That's what makes the
  autonomous part safe.
- **Bounded blast radius.** "One file." A wrong attempt is cheap to discard.
- **Backend + frontend coverage.** Python typing (`type-hints`) and a TS
  conversion (`js-to-ts`) — two distinct domains, one orchestrator.

## Why not more

The orchestrator is N-agnostic — two issues exercise every code path that
twenty would. Three legal categories exist (vulnerabilities, deps, code
quality); we cover code quality here. Dependency upgrades are a solved
problem with Dependabot, so running them through Devin would compete with
an existing GitHub-native tool. Security vulnerabilities are the natural
extension — they need a scanner (Trivy, Snyk, CodeQL) feeding the queue, which
is the strongest next step for this system.

## Extending the catalog

Add a new `IssueSpec(title=..., body=...)` to `ISSUES` in
`scripts/seed_issues.py`. No other code change required — the orchestrator
treats issues as opaque payloads after the label filter.
