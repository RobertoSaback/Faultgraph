import sqlite3
from typing import Literal

from fastapi import APIRouter, Request, Response, status
from pydantic import BaseModel

from faultgraph import __version__
from faultgraph.application.scenario_runs import wall_clock_ms
from faultgraph.storage import db, investigation_store

router = APIRouter(prefix="/health", tags=["health"])


class Liveness(BaseModel):
    status: Literal["ok"] = "ok"
    version: str


class Readiness(BaseModel):
    status: Literal["ready", "not_ready"]
    profile: str
    components: dict[str, Literal["ok", "failed"]]


@router.get("/live")
def live() -> Liveness:
    return Liveness(version=__version__)


@router.get("/ready")
def ready(request: Request, response: Response) -> Readiness:
    settings = request.app.state.settings
    database: Literal["ok", "failed"] = "failed"
    worker: Literal["ok", "failed"] = "failed"
    try:
        conn = db.connect(settings.db_path)
        try:
            if db.schema_version(conn) == db.expected_version():
                database = "ok"
                if investigation_store.worker_alive(conn, wall_clock_ms()):
                    worker = "ok"
        finally:
            conn.close()
    except (sqlite3.Error, OSError):
        pass
    index: Literal["ok", "failed"] = "ok" if request.app.state.bundle is not None else "failed"
    is_ready = database == "ok" and index == "ok"
    if not is_ready:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return Readiness(
        status="ready" if is_ready else "not_ready",
        profile=settings.profile.value,
        # Without a worker, Investigations queue up but everything else works, so it is
        # reported here and does not decide readiness.
        components={"database": database, "index": index, "worker": worker},
    )
