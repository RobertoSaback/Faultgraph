from typing import Literal

from faultgraph.domain.errors import ConflictError
from faultgraph.domain.models import StrictModel
from faultgraph.domain.settings import Settings
from faultgraph.storage import db, investigation_store, scenario_store

ClearScope = Literal["investigations", "scenario_runs", "all"]


class Cleared(StrictModel):
    investigations: int
    scenario_runs: int


def clear_session_data(settings: Settings, session_id: str, scope: ClearScope) -> Cleared:
    """Delete what a session stored: its questions, answers and traces, its runs, or both.

    Refused while an Investigation of the session is queued or running, because the worker
    is still writing to it and may be reading the run. Daily limits are not given back.
    """
    conn = db.connect(settings.db_path)
    try:
        conn.execute("BEGIN IMMEDIATE")
        try:
            if investigation_store.has_active(conn, session_id):
                raise ConflictError(
                    "an investigation is still in progress; wait for it or cancel it first"
                )
            investigations = runs = 0
            if scope in ("investigations", "all"):
                investigations = investigation_store.clear_for_session(conn, session_id)
            if scope in ("scenario_runs", "all"):
                runs = scenario_store.clear_runs(conn, session_id)
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise
    finally:
        conn.close()
    return Cleared(investigations=investigations, scenario_runs=runs)
