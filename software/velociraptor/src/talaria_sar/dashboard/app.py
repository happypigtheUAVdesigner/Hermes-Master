"""The dashboard's web server (FastAPI).

    GET  /               the page (static/index.html)
    GET  /api/state      everything to draw, as JSON (the page asks once a second)
    POST /api/decision   the operator's answer, an OperatorDecision as JSON

The server never flies anything itself: a decision is handed to the mission
controller through ``submit``, which queues it for the mission's next tick.

LOCAL USE ONLY. There is no login. Anyone who can reach the port can press
Accept, Reject or Return home, so it listens on 127.0.0.1 (this laptop only)
unless told otherwise. A field deployment needs authentication first.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse

from talaria_sar.dashboard.state import DashboardState
from talaria_sar.datatypes import OperatorDecision

STATIC_DIR = Path(__file__).resolve().parent / "static"


def create_app(state: DashboardState, submit: Callable[[OperatorDecision], None] | None) -> FastAPI:
    """Build the web app. ``submit`` = where decisions go (None = view-only dashboard)."""
    app = FastAPI(title=state.title, docs_url=None, redoc_url=None)

    @app.get("/")
    def page() -> FileResponse:
        # no-store: always send the current page, never a stale copy from the browser's cache.
        return FileResponse(
            STATIC_DIR / "index.html",
            media_type="text/html",
            headers={"Cache-Control": "no-store"},
        )

    @app.get("/api/state")
    def current_state(grid_version: int = -1) -> dict:
        return state.snapshot(grid_version)

    @app.post("/api/decision")
    def decide(decision: OperatorDecision) -> dict:
        if submit is None:
            raise HTTPException(status_code=403, detail="this dashboard is view-only")
        submit(decision)
        state.on_event(
            f"Operator pressed {decision.action.value.replace('_', ' ').upper()}"
            + (f" for {decision.candidate_id}" if decision.candidate_id else ""),
            "operator",
        )
        return {"accepted": True}

    return app
