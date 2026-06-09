"""GitHub-facing operations + the Devin prompt template + dispatch_issue."""

from __future__ import annotations

import logging
from typing import Any

import httpx

from . import db, devin
from .config import settings

log = logging.getLogger(__name__)


_PROMPT_TEMPLATE = """\
You are remediating GitHub issue #{issue_number} in {repo}.

ISSUE TITLE
-----------
{title}

ISSUE BODY
----------
{body}

REPOSITORY
----------
- Repo: https://github.com/{repo}
- Base branch: {base_branch}
- Work branch: devin/issue-{issue_number}

WORKFLOW
--------
1. Clone https://github.com/{repo} and check out a new branch `devin/issue-{issue_number}` off `{base_branch}`.
2. Implement the change described in the issue body. Stay narrowly scoped: do not refactor unrelated files.
3. Follow the rules in the repo's `CLAUDE.md`.
4. Run `pre-commit run --files <the files you changed>` and fix any failures in YOUR files.
   If a hook also fails on files you did NOT touch, that is pre-existing master tech debt — do
   NOT fix it, but note the affected files briefly in your PR description so a human can triage.
5. Commit with a Conventional Commits message (e.g. `fix(scope): description (#{issue_number})`).
6. Push the branch and open a pull request against `{base_branch}` in `{repo}`. Include `Closes #{issue_number}` in the PR body.
"""


class DispatchError(Exception):
    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.status_code = status_code


async def _gh_get(path: str, params: dict[str, Any]) -> Any:
    """GET against api.github.com with auth. Returns parsed JSON, or None on auth-miss/HTTP error."""
    if not settings.github_token:
        return None
    headers = {
        "Authorization": f"Bearer {settings.github_token}",
        "Accept": "application/vnd.github+json",
    }
    async with httpx.AsyncClient(timeout=20) as client:
        r = await client.get(f"https://api.github.com{path}", params=params, headers=headers)
    if r.status_code >= 400:
        log.warning("github %s failed: %s %s", path, r.status_code, r.text[:200])
        return None
    return r.json()


async def list_labeled_issues() -> list[dict[str, Any]]:
    """Open issues on the fork carrying the trigger label (PRs filtered out)."""
    data = await _gh_get(
        f"/repos/{settings.github_fork_repo}/issues",
        {"labels": settings.trigger_label, "state": "open", "per_page": 100},
    )
    return [i for i in (data or []) if "pull_request" not in i]


async def find_pr_by_branch(
    issue_number: int, created_after: str | None = None
) -> dict[str, Any] | None:
    """PR opened on `devin/issue-<N>`: returns {"url", "created_at"} or None.

    GitHub keeps PR records after the branch is deleted (and `state=all`
    returns closed ones), so re-runs against a reused branch name would
    otherwise match a stale PR from a prior session. `created_after` (the
    session's own `created_at`) gates this: only PRs opened after that
    timestamp count.
    """
    owner = settings.github_fork_repo.split("/", 1)[0]
    data = await _gh_get(
        f"/repos/{settings.github_fork_repo}/pulls",
        {"state": "all", "per_page": 10, "head": f"{owner}:devin/issue-{issue_number}"},
    )
    if not data:
        return None
    for pr in data:
        pr_created = pr.get("created_at")
        if created_after and pr_created and pr_created < created_after:
            continue
        return {"url": pr.get("html_url"), "created_at": pr_created}
    return None


async def dispatch_issue(
    *,
    number: int | None,
    title: str,
    body: str,
    url: str | None,
    labels: list[str],
) -> dict[str, Any]:
    """Turn a labeled GitHub issue into a Devin session and a DB row."""
    if number is None:
        raise DispatchError("missing issue number", 400)

    prompt = _PROMPT_TEMPLATE.format(
        issue_number=number,
        title=title.strip(),
        body=body.strip(),
        repo=settings.github_fork_repo,
        base_branch=settings.github_base_branch,
    )

    try:
        resp = await devin.create_session(
            prompt,
            max_acu=settings.max_acu,
            title=f"superset#{number}: {title[:60]}",
        )
    except devin.DevinError as e:
        log.error("create_session failed for issue #%s: %s", number, e)
        raise DispatchError(str(e), 502) from e

    devin_session_id = resp.get("session_id") or resp.get("id")
    devin_session_url = resp.get("url")
    if not devin_session_id:
        raise DispatchError("devin response missing session_id", 502)

    db.insert_session(
        devin_session_id=devin_session_id,
        devin_session_url=devin_session_url,
        issue_number=number,
        issue_title=title,
        issue_url=url,
        status="queued",
    )
    log.info("dispatched issue #%s to devin (session=%s)", number, devin_session_id)
    return {
        "ok": True,
        "issue_number": number,
        "devin_session_id": devin_session_id,
        "devin_session_url": devin_session_url,
    }
