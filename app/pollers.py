"""Two periodic loops, one shared shape.

- poll_github_events_forever — finds new labeled issues on the fork and dispatches them
- poll_status_forever — refreshes the status of each in-flight Devin session

Both run as asyncio tasks under FastAPI's lifespan. They share `_loop`, which
encodes the common "tick, sleep, wake on shutdown" pattern.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Awaitable, Callable

from . import db, devin
from .config import settings
from .github import dispatch_issue, find_pr_by_branch, list_labeled_issues, DispatchError

log = logging.getLogger(__name__)


async def _loop(
    name: str,
    tick: Callable[[], Awaitable[None]],
    interval_seconds: int,
    stop: asyncio.Event,
) -> None:
    log.info("%s started (interval=%ss)", name, interval_seconds)
    while not stop.is_set():
        try:
            await tick()
        except Exception:  # noqa: BLE001
            log.exception("%s tick failed", name)
        try:
            await asyncio.wait_for(stop.wait(), timeout=interval_seconds)
        except asyncio.TimeoutError:
            pass
    log.info("%s stopped", name)


# ---------------------------------------------------------------------------
# GitHub event poller — discovers new work
# ---------------------------------------------------------------------------


async def poll_github_events_forever(stop: asyncio.Event) -> None:
    if not settings.github_token:
        log.warning("github event poller disabled: GITHUB_TOKEN not set")
        return
    await _loop(
        "github event poller",
        _github_tick,
        settings.github_poll_interval_seconds,
        stop,
    )


async def _github_tick() -> None:
    issues = await list_labeled_issues()
    known = db.list_known_issue_numbers()
    new = 0
    for issue in issues:
        n = issue.get("number")
        if n is None or n in known:
            continue
        labels = [l.get("name") for l in issue.get("labels") or []]
        log.info("github poller picked up issue #%s: %s", n, issue.get("title"))
        try:
            await dispatch_issue(
                number=n,
                title=issue.get("title") or "",
                body=issue.get("body") or "",
                url=issue.get("html_url"),
                labels=labels,
            )
            new += 1
        except DispatchError as e:
            log.warning("dispatch failed for issue #%s: %s", n, e)
    if new:
        log.info("github poller dispatched %d new issue(s)", new)


# ---------------------------------------------------------------------------
# Devin status poller — tracks in-flight sessions
# ---------------------------------------------------------------------------


async def poll_status_forever(stop: asyncio.Event) -> None:
    await _loop(
        "status poller",
        _status_tick,
        settings.poll_interval_seconds,
        stop,
    )


async def _status_tick() -> None:
    rows = db.list_active_sessions()
    for row in rows:
        sid = row["devin_session_id"]
        issue_number = row["github_issue_number"]
        try:
            resp = await devin.get_session(sid)
        except devin.DevinError as e:
            log.warning("get_session(%s) failed: %s", sid, e)
            continue

        devin_status = (resp.get("status_enum") or resp.get("status") or "unknown").lower()
        # Always check GitHub for the PR — Devin's session can stay "running"
        # for hours after the PR is open (inactivity timer hasn't fired yet).
        # Our deliverable is the PR, not session closure: PR existing IS terminal.
        pr_url: str | None = None
        pr_opened_at: str | None = None
        if issue_number is not None:
            pr = await find_pr_by_branch(issue_number, created_after=row["created_at"])
            if pr:
                pr_url = pr["url"]
                pr_opened_at = pr["created_at"]
        devin_terminal = devin.is_terminal(devin_status)
        terminal = devin_terminal or pr_url is not None

        # The dashboard's source of truth is the PR, so the row's displayed
        # status should match: PR shipped → succeeded; Devin gave up without a
        # PR → failed; otherwise reflect Devin's progress as-is.
        if pr_url is not None:
            display_status = "succeeded"
        elif devin_terminal:
            display_status = "failed"
        else:
            display_status = devin_status

        db.update_session_status(
            devin_session_id=sid,
            status=display_status,
            pr_url=pr_url,
            pr_opened_at=pr_opened_at,
            is_terminal=terminal,
        )
