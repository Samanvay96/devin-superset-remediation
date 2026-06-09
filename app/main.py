"""FastAPI entrypoint: lifespan, routes, dashboard rendering."""

from __future__ import annotations

import asyncio
import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.templating import Jinja2Templates

from . import db
from .config import settings
from .github import DispatchError, dispatch_issue
from .pollers import poll_github_events_forever, poll_status_forever

logging.basicConfig(
    level=getattr(logging, settings.log_level.upper(), logging.INFO),
    format="%(asctime)s %(levelname)s %(name)s | %(message)s",
)
log = logging.getLogger("orchestrator")

TEMPLATES_DIR = os.path.join(os.path.dirname(__file__), "templates")
templates = Jinja2Templates(directory=TEMPLATES_DIR)


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init()
    stop = asyncio.Event()
    status_task = asyncio.create_task(poll_status_forever(stop))
    github_task = asyncio.create_task(poll_github_events_forever(stop))
    log.info("orchestrator ready (fork=%s)", settings.github_fork_repo)
    try:
        yield
    finally:
        stop.set()
        await asyncio.gather(status_task, github_task, return_exceptions=True)


app = FastAPI(title="Devin Superset Remediator", lifespan=lifespan)


@app.post("/simulate")
async def simulate(request: Request) -> JSONResponse:
    """Fire a synthetic issue.

    Body shape: {"number": int, "title": str, "body": str,
                 "labels": [str], "url": str | null}
    """
    payload = await request.json()
    try:
        result = await dispatch_issue(
            number=payload.get("number"),
            title=payload.get("title") or "",
            body=payload.get("body") or "",
            url=payload.get("url"),
            labels=payload.get("labels") or [settings.trigger_label],
        )
    except DispatchError as e:
        raise HTTPException(status_code=e.status_code, detail=str(e))
    return JSONResponse(result)


@app.get("/dashboard", response_class=HTMLResponse)
async def dashboard(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(
        "dashboard.html",
        {
            "request": request,
            "fork": settings.github_fork_repo,
            "metrics": db.metrics(),
            "sessions": db.list_sessions(),
        },
    )
