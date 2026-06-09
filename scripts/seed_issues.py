"""Seed remediation issues on the fork.

The catalog (titles + bodies) lives inline in this file — single source of
truth at runtime. ISSUES.md is documentation of the same.

Usage
-----
    python -m scripts.seed_issues --dry-run      # print, don't create
    python -m scripts.seed_issues                # create on github_fork_repo
"""

from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass

from github import Github  # PyGithub

from app.config import settings


@dataclass
class IssueSpec:
    title: str
    body: str

    @property
    def labels(self) -> list[str]:
        return [settings.trigger_label]


ISSUES: list[IssueSpec] = [
    IssueSpec(
        title="refactor: convert one small JS module to TypeScript (no `any`)",
        body=(
            "Per `CLAUDE.md` we are migrating off JavaScript. Pick **one** small `.js` or `.jsx` "
            "file under `superset-frontend/src/` (< 100 lines, no default export of a class) and "
            "convert it to TypeScript.\n\n"
            "## Constraints\n"
            "- No `any` types. Reuse types from `@superset-ui/core` where they exist.\n"
            "- Update all import sites if the extension changes.\n"
            "- Existing tests must still pass: `npm run test -- <file>`.\n\n"
            "## Acceptance\n"
            "- New `.ts`/`.tsx` file with proper types.\n"
            "- `npm run type` passes.\n"
            "- `pre-commit run --all-files` passes.\n"
        ),
    ),
    IssueSpec(
        title="chore: add type hints to one small Python module",
        body=(
            "Per `CLAUDE.md` all new Python code needs proper typing and must pass mypy. "
            "Backfill type hints on **one** small module under `superset/` (< 200 lines) that "
            "currently has untyped functions.\n\n"
            "## Constraints\n"
            "- Use `from __future__ import annotations` if not present.\n"
            "- Prefer SQLAlchemy 2.x typed `Mapped[...]` style if touching ORM models.\n"
            "- Don't change runtime behavior — hints only.\n\n"
            "## Acceptance\n"
            "- `pre-commit run mypy` passes for the module.\n"
            "- `pre-commit run --all-files` passes.\n"
        ),
    ),
]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--repo", default=settings.github_fork_repo)
    args = parser.parse_args()

    if args.dry_run:
        for i, spec in enumerate(ISSUES, 1):
            print(f"--- ISSUE {i} ---")
            print(f"title:  {spec.title}")
            print(f"labels: {spec.labels}")
            print()
            print(spec.body)
            print()
        return 0

    if not settings.github_token:
        print("GITHUB_TOKEN is required to seed issues (set in .env)", file=sys.stderr)
        return 2

    gh = Github(settings.github_token)
    repo = gh.get_repo(args.repo)

    existing = {i.title for i in repo.get_issues(state="open")}
    created = 0
    for spec in ISSUES:
        if spec.title in existing:
            print(f"skip (exists): {spec.title}")
            continue
        for label in spec.labels:
            try:
                repo.get_label(label)
            except Exception:
                repo.create_label(name=label, color="ededed")
        issue = repo.create_issue(title=spec.title, body=spec.body, labels=spec.labels)
        print(f"created #{issue.number}: {spec.title}")
        created += 1
    print(f"\ndone: {created} new issue(s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
