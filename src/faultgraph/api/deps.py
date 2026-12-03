from typing import Annotated

from fastapi import Cookie, Depends, HTTPException, Request, status

from faultgraph.application.scenario_runs import ScenarioService
from faultgraph.storage.scenario_store import SessionRow

SESSION_COOKIE = "fg_session"


def scenario_service(request: Request) -> ScenarioService:
    service: ScenarioService = request.app.state.scenarios
    return service


def current_session(
    service: Annotated[ScenarioService, Depends(scenario_service)],
    fg_session: Annotated[str | None, Cookie()] = None,
) -> SessionRow:
    session = service.resolve_session(fg_session) if fg_session else None
    if session is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "no valid session")
    return session


Service = Annotated[ScenarioService, Depends(scenario_service)]
Session = Annotated[SessionRow, Depends(current_session)]
