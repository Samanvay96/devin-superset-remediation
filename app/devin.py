"""Devin API client (v3, organization-scoped).

  POST {base}/organizations/{org_id}/sessions               create
  GET  {base}/organizations/{org_id}/sessions/{session_id}  status

See https://docs.devin.ai/api-reference/authentication
"""

from __future__ import annotations

import logging
from typing import Any

import httpx

from .config import settings

log = logging.getLogger(__name__)


class DevinError(Exception):
    pass


def _headers() -> dict[str, str]:
    if not settings.devin_api_key:
        raise DevinError("DEVIN_API_KEY is not configured")
    return {
        "Authorization": f"Bearer {settings.devin_api_key}",
        "Content-Type": "application/json",
    }


def _org_path(*parts: str) -> str:
    if not settings.devin_org_id:
        raise DevinError("DEVIN_ORG_ID is not configured")
    base = settings.devin_api_base.rstrip("/")
    return "/".join([base, "organizations", settings.devin_org_id, *parts])


async def create_session(
    prompt: str,
    *,
    max_acu: int | None = None,
    title: str | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {"prompt": prompt, "idempotent": True}
    if max_acu is not None:
        payload["max_acu"] = max_acu
    if title is not None:
        payload["title"] = title
    async with httpx.AsyncClient(timeout=30) as client:
        r = await client.post(_org_path("sessions"), headers=_headers(), json=payload)
    if r.status_code >= 400:
        log.error("Devin create_session failed: %s %s", r.status_code, r.text)
        raise DevinError(f"create_session {r.status_code}: {r.text}")
    return r.json()


async def get_session(session_id: str) -> dict[str, Any]:
    async with httpx.AsyncClient(timeout=30) as client:
        r = await client.get(_org_path("sessions", session_id), headers=_headers())
    if r.status_code >= 400:
        log.error("Devin get_session failed: %s %s", r.status_code, r.text)
        raise DevinError(f"get_session {r.status_code}: {r.text}")
    return r.json()


TERMINAL_STATUSES = {"finished", "blocked", "stopped", "expired", "error", "suspended"}


def is_terminal(status: str | None) -> bool:
    return (status or "").lower() in TERMINAL_STATUSES
