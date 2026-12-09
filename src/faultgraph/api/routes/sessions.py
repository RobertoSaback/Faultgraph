from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel

from faultgraph.api.admission import Admission, admission
from faultgraph.api.deps import SESSION_COOKIE, Service, Session
from faultgraph.application.session_data import Cleared, ClearScope, clear_session_data
from faultgraph.domain.enums import Profile
from faultgraph.domain.errors import ConflictError, QuotaExceededError
from faultgraph.storage.scenario_store import SessionRow

router = APIRouter(tags=["sessions"])


class SessionResponse(BaseModel):
    expires_at_ms: int
    profile: str
    data_mode: str
    limits: dict[str, int]


def _body(request: Request, session: SessionRow) -> SessionResponse:
    settings = request.app.state.settings
    expires_at_ms = session.expires_at_ms
    left = request.app.state.investigations.quota(session)
    return SessionResponse(
        expires_at_ms=expires_at_ms,
        profile=settings.profile.value,
        data_mode=settings.data_mode.value,
        limits={
            "scenario_runs_per_day": settings.max_scenario_runs_per_session_per_day,
            "investigations_per_day": settings.max_investigations_per_session_per_day,
            **left,
        },
    )


@router.post("/sessions", status_code=status.HTTP_201_CREATED)
def create_session(
    request: Request,
    response: Response,
    service: Service,
    gate: Annotated[Admission, Depends(admission)],
) -> SessionResponse:
    """Start an anonymous session, or return the one the cookie already names.

    The token lives only in an HttpOnly cookie. A page can call this on every load:
    a visitor who has a session keeps it.
    """
    settings = request.app.state.settings
    current = request.cookies.get(SESSION_COOKIE)
    existing = service.resolve_session(current) if current else None
    if existing is not None:
        response.status_code = status.HTTP_200_OK
        return _body(request, existing)
    gate.check(gate.sessions, request, "new sessions")
    try:
        token, session = service.create_session()
    except QuotaExceededError as exc:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, str(exc)) from exc
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=settings.session_ttl_seconds,
        httponly=True,
        samesite="lax",
        secure=settings.profile is not Profile.LOCAL,
        path="/api",
    )
    return _body(request, session)


@router.get("/session")
def get_session(request: Request, session: Session) -> SessionResponse:
    return _body(request, session)


class ClearBody(BaseModel):
    scope: ClearScope


@router.post("/session/clear")
def clear_session(request: Request, body: ClearBody, session: Session) -> Cleared:
    """Delete this session's Investigations, its Scenario Runs, or both.

    Answers 409 while an Investigation of the session is still queued or running.
    """
    try:
        return clear_session_data(request.app.state.settings, session.session_id, body.scope)
    except ConflictError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
