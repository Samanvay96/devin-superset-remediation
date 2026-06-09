"""SQLite persistence for orchestrator sessions.

One row per Devin session we kicked off. The dashboard reads from here.
"""

from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Iterator

from .config import settings

SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    devin_session_id TEXT UNIQUE NOT NULL,
    devin_session_url TEXT,
    github_issue_number INTEGER,
    github_issue_title TEXT,
    github_issue_url TEXT,
    status TEXT NOT NULL,
    pr_url TEXT,
    pr_opened_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    finished_at TEXT
);
"""


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


def init() -> None:
    db_dir = os.path.dirname(settings.database_path)
    if db_dir:
        os.makedirs(db_dir, exist_ok=True)
    with connect() as conn:
        conn.executescript(SCHEMA)
        # Backfill display status for rows persisted before the poller learned
        # to map (pr_url, devin_terminal) → succeeded/failed. Idempotent.
        conn.execute(
            "UPDATE sessions SET status = 'succeeded' "
            "WHERE finished_at IS NOT NULL AND pr_url IS NOT NULL "
            "AND status NOT IN ('succeeded', 'failed')"
        )
        conn.execute(
            "UPDATE sessions SET status = 'failed' "
            "WHERE finished_at IS NOT NULL AND pr_url IS NULL "
            "AND status NOT IN ('succeeded', 'failed')"
        )


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    conn = sqlite3.connect(settings.database_path, isolation_level=None)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
    finally:
        conn.close()


def insert_session(
    *,
    devin_session_id: str,
    devin_session_url: str | None,
    issue_number: int | None,
    issue_title: str | None,
    issue_url: str | None,
    status: str,
) -> int:
    now = _utcnow()
    with connect() as conn:
        cur = conn.execute(
            """
            INSERT INTO sessions
                (devin_session_id, devin_session_url, github_issue_number,
                 github_issue_title, github_issue_url, status,
                 created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                devin_session_id,
                devin_session_url,
                issue_number,
                issue_title,
                issue_url,
                status,
                now,
                now,
            ),
        )
        return cur.lastrowid


def update_session_status(
    *,
    devin_session_id: str,
    status: str,
    pr_url: str | None = None,
    pr_opened_at: str | None = None,
    is_terminal: bool = False,
) -> None:
    now = _utcnow()
    with connect() as conn:
        conn.execute(
            """
            UPDATE sessions
            SET status = ?,
                pr_url = COALESCE(?, pr_url),
                pr_opened_at = COALESCE(?, pr_opened_at),
                updated_at = ?,
                finished_at = CASE WHEN ? = 1 AND finished_at IS NULL THEN ? ELSE finished_at END
            WHERE devin_session_id = ?
            """,
            (
                status,
                pr_url,
                pr_opened_at,
                now,
                1 if is_terminal else 0,
                now,
                devin_session_id,
            ),
        )


def list_sessions(limit: int = 100) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute(
            "SELECT * FROM sessions ORDER BY created_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [dict(r) for r in rows]


def list_active_sessions() -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute(
            "SELECT devin_session_id, github_issue_number, created_at "
            "FROM sessions WHERE finished_at IS NULL"
        ).fetchall()
        return [dict(r) for r in rows]


def list_known_issue_numbers() -> set[int]:
    """Set of GitHub issue numbers we've ever dispatched, terminal or not.

    Used by the GitHub poller to dedupe: if we've seen an issue, don't
    redispatch it on the next tick even though it still has the trigger label.
    """
    with connect() as conn:
        rows = conn.execute(
            "SELECT DISTINCT github_issue_number FROM sessions "
            "WHERE github_issue_number IS NOT NULL"
        ).fetchall()
        return {r["github_issue_number"] for r in rows}


def metrics() -> dict[str, Any]:
    """Aggregate counts that answer 'is this working?'.

    `avg_time_to_pr_seconds` excludes Devin's post-PR idle-then-suspend window
    by measuring from session creation to the PR's GitHub `created_at`.
    """
    with connect() as conn:
        r = conn.execute(
            """
            SELECT
                COUNT(*) AS total,
                SUM(CASE WHEN finished_at IS NULL THEN 1 ELSE 0 END) AS active,
                SUM(CASE WHEN finished_at IS NOT NULL AND pr_url IS NOT NULL THEN 1 ELSE 0 END) AS succeeded,
                SUM(CASE WHEN finished_at IS NOT NULL AND pr_url IS NULL THEN 1 ELSE 0 END) AS failed,
                AVG(CASE WHEN pr_opened_at IS NOT NULL
                         THEN (julianday(pr_opened_at) - julianday(created_at)) * 86400 END) AS avg_s
            FROM sessions
            """
        ).fetchone()
    s, f = r["succeeded"] or 0, r["failed"] or 0
    return {
        "total": r["total"],
        "active": r["active"] or 0,
        "succeeded": s,
        "failed": f,
        "success_rate": (s / (s + f)) if (s + f) else None,
        "avg_time_to_pr_seconds": float(r["avg_s"]) if r["avg_s"] is not None else None,
    }
