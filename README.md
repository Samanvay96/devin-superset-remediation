# Devin Superset Remediator

An event-driven automation that takes GitHub issues labeled `devin-remediate`
on a fork of [`apache/superset`](https://github.com/apache/superset) and hands
each one to an autonomous [Devin](https://docs.devin.ai/api-reference/overview)
session that opens the fix as a pull request. A small dashboard shows status
and aggregate metrics for an engineering audience.

```
GitHub fork (labeled issue)
            │
            │  every 60s
            ▼
  GitHub event poller  ──▶  dispatch_issue()  ──▶  Devin API (create session)
                                     │
                                     ▼
                              SQLite (sessions)
                                     ▲
            ┌────────────────────────┘
            │  every 30s
            │
  Status poller  ──▶  Devin (status)  +  GitHub (find PR on devin/issue-N branch)
            │
            ▼
  /dashboard   /simulate
```

## What's in the box

Six Python modules in `app/`, one dashboard template, and two helper
scripts. Each does exactly one thing.

| Path | Purpose |
|---|---|
| `app/main.py` | FastAPI app: lifespan that starts both pollers, `/simulate`, `/dashboard` |
| `app/github.py` | `list_labeled_issues`, `find_pr_by_branch`, `dispatch_issue`, the prompt template, `DispatchError` |
| `app/pollers.py` | Two async loops (`poll_github_events_forever`, `poll_status_forever`) sharing one `_loop` helper |
| `app/devin.py` | Two functions: `create_session()`, `get_session()`. Plus `is_terminal()` |
| `app/db.py` | One SQLite table, the queries it backs, and the `metrics()` aggregate |
| `app/config.py` | Env settings (`DEVIN_API_KEY`, `DEVIN_ORG_ID`, `GITHUB_TOKEN`, `GITHUB_FORK_REPO`, ...) |
| `app/templates/dashboard.html` | Single page, auto-refreshes every 15s |
| `scripts/seed_issues.py` | Files the catalog onto the fork via PyGithub |
| `scripts/simulate.py` | Fires a synthetic issue at `/simulate` for local testing |

## Prerequisites

- **`DEVIN_API_KEY`** — app.devin.ai → Settings → API Keys.
- **`DEVIN_ORG_ID`** — app.devin.ai → Settings → Service Users.
- **Devin's GitHub integration** — Devin opens the PR itself, so its workspace
  must have push access to the fork. Configure once in Devin's settings.
- **`GITHUB_TOKEN`** — a fine-grained PAT scoped to **only** the fork
  (`Samanvay96/superset` or your equivalent). Required repository permissions:
  - **Issues**: read (orchestrator) + write (only if running `seed_issues.py`)
  - **Pull requests**: read
  - **Metadata**: read (always required for fine-grained PATs)

  A classic PAT with `repo` scope also works but is overly broad — prefer the
  fine-grained option.

## Quick start

```bash
cp .env.example .env
# Fill in DEVIN_API_KEY, DEVIN_ORG_ID, GITHUB_TOKEN.

docker compose up --build
```

Then in another terminal:

```bash
# 1. (one time) Create the 2 catalog issues on the fork
docker compose exec orchestrator python -m scripts.seed_issues

# 2. (optional) Reset SQLite so the GitHub poller picks them up as new
docker compose exec orchestrator rm -f /data/orchestrator.db
docker compose restart orchestrator

# 3. Open the dashboard
open http://localhost:8000/dashboard
```

Once `seed_issues.py` has filed the labeled issues onto the fork, the
GitHub event poller picks them up on its next tick (up to 60s) and
dispatches them to Devin. Within ~30s the status poller flips each row
through `queued → running → suspended/finished` with a PR link.

## How "succeeded" is defined

A row counts as **Succeeded** in the dashboard the moment the status poller
finds a PR on `devin/issue-<N>` (created after the session started) via the
GitHub API — regardless of whether Devin's own session is still `running`.

Devin's session may stay in `suspended/inactivity` long after it's done — the
agent waits for follow-up input, then idles out. Our deliverable is the PR,
not the agent's session closure, so the success counter is gated on the PR
existing. A row only counts as **Failed** if Devin reaches a terminal state
(`finished`, `suspended`, `stopped`, `blocked`, `expired`, or `error`) without
ever producing a PR.

## Observability

`/dashboard` shows six counters: **Total / Active / Succeeded / Failed /
Success rate / Avg time to PR**. Per-session rows link to the GitHub issue,
the opened PR, and the Devin session itself.

`Avg time to PR` is wall-clock from session creation to the PR's GitHub
`created_at`. It deliberately does *not* include Devin's post-PR idle window
before the inactivity timer fires — what matters is time-to-deliverable, not
time-to-session-closure.

## Local development (no Docker)

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env  # edit
uvicorn app.main:app --reload
```
