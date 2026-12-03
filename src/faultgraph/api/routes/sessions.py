from fastapi import APIRouter, Request, Response, status
from pydantic import BaseModel

from faultgraph.api.deps import SESSION_COOKIE, Service, Session
from faultgraph.domain.enums import Profile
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
def create_session(request: Request, response: Response, service: Service) -> SessionResponse:
    """Start an anonymous session. The token lives only in an HttpOnly cookie."""
    settings = request.app.state.settings
    token, session = service.create_session()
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
