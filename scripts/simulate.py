"""Fire a synthetic issue at the running orchestrator (no GitHub round-trip).

Useful for showing a session being created without waiting on the GitHub
event poller's interval.

Usage
-----
    # Replay a real issue from the fork by number
    python -m scripts.simulate --issue 42

    # Or supply title/body inline
    python -m scripts.simulate --title "chore: bump foo" \
                               --category deps-bump \
                               --body-file - < body.md
"""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any

import httpx

from app.config import settings


def _fetch_issue(repo: str, number: int) -> dict[str, Any]:
    headers = {"Accept": "application/vnd.github+json"}
    if settings.github_token:
        headers["Authorization"] = f"Bearer {settings.github_token}"
    url = f"https://api.github.com/repos/{repo}/issues/{number}"
    r = httpx.get(url, headers=headers, timeout=20)
    r.raise_for_status()
    return r.json()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--orchestrator", default="http://localhost:8000")
    parser.add_argument("--issue", type=int, help="issue number to replay from the fork")
    parser.add_argument("--repo", default=settings.github_fork_repo)
    parser.add_argument("--title", default=None)
    parser.add_argument("--body", default=None)
    parser.add_argument("--body-file", default=None, help="path or '-' for stdin")
    parser.add_argument("--category", default=None, help="adds 'devin:<category>' label")
    parser.add_argument("--number", type=int, default=99999, help="synthetic issue number")
    args = parser.parse_args()

    labels = [settings.trigger_label]

    if args.issue is not None:
        issue = _fetch_issue(args.repo, args.issue)
        number = issue["number"]
        title = issue["title"]
        body = issue.get("body") or ""
        url = issue["html_url"]
        for l in issue.get("labels", []):
            n = l.get("name")
            if n and n not in labels:
                labels.append(n)
    else:
        if args.body_file:
            body = sys.stdin.read() if args.body_file == "-" else open(args.body_file).read()
        else:
            body = args.body or ""
        title = args.title or "synthetic remediation request"
        number = args.number
        url = None
        if args.category:
            labels.append(f"devin:{args.category}")

    payload = {"number": number, "title": title, "body": body, "url": url, "labels": labels}
    r = httpx.post(f"{args.orchestrator}/simulate", json=payload, timeout=60)
    print(f"HTTP {r.status_code}")
    print(json.dumps(r.json(), indent=2))
    return 0 if r.status_code < 300 else 1


if __name__ == "__main__":
    raise SystemExit(main())
