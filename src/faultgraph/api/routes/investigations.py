import asyncio
import json
from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from faultgraph.agent.schemas import Answer, GateDecision, TraceStep, Usage
from faultgraph.api.admission import busy
from faultgraph.api.deps import Session
from faultgraph.application.investigation_jobs import InvestigationService, public_answer
from faultgraph.domain.errors import (
    ConflictError,
    NotFoundError,
    QuotaExceededError,
    SaturatedError,
)
from faultgraph.domain.models import Evidence
from faultgraph.storage.investigation_store import InvestigationEvent, InvestigationRow

router = APIRouter(prefix="/investigations", tags=["investigations"])

STREAM_POLL_SECONDS = 0.5
STREAM_KEEPALIVE_SECONDS = 15.0
STREAM_MAX_SECONDS = 600.0
MAX_STREAMS_PER_SESSION = 3


def investigation_service(request: Request) -> InvestigationService:
    service: InvestigationService = request.app.state.investigations
    return service


Service = Annotated[InvestigationService, Depends(investigation_service)]


class CreateBody(BaseModel):
    question: str = Field(min_length=1, max_length=1000)
    scenario_run_id: str | None = Field(default=None, max_length=64)


class InvestigationView(BaseModel):
    investigation_id: str
    status: str
    is_terminal: bool
    question: str
    scenario_run_id: str | None
    visible_until_ms: int | None
    index_version: str | None
    cancel_requested: bool
    created_at_ms: int
    started_at_ms: int | None
    finished_at_ms: int | None
    status_url: str
    events_url: str
    answer: Answer | None = None


class TraceView(BaseModel):
    investigation_id: str
    status: str
    trace: tuple[TraceStep, ...]
    gate: GateDecision | None
    usage: Usage | None


class EventsView(BaseModel):
    status: str
    is_terminal: bool
    events: tuple[InvestigationEvent, ...]
    next_after_seq: int


def _view(row: InvestigationRow, with_answer: bool = True) -> InvestigationView:
    base = f"/api/v1/investigations/{row.investigation_id}"
    return InvestigationView(
        investigation_id=row.investigation_id,
        status=row.status.value,
        is_terminal=row.status.is_terminal,
        question=row.question,
        scenario_run_id=row.scenario_run_id,
        visible_until_ms=row.visible_until_ms,
        index_version=row.index_version,
        cancel_requested=row.cancel_requested,
        created_at_ms=row.created_at_wall_ms,
        started_at_ms=row.started_at_wall_ms,
        finished_at_ms=row.finished_at_wall_ms,
        status_url=base,
        events_url=f"{base}/events/stream",
        answer=Answer.model_validate(public_answer(row))
        if with_answer and row.result is not None
        else None,
    )


def _translate(exc: Exception) -> HTTPException:
    if isinstance(exc, NotFoundError):
        return HTTPException(status.HTTP_404_NOT_FOUND, str(exc))
    if isinstance(exc, QuotaExceededError):
        return HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, str(exc))
    if isinstance(exc, SaturatedError):
        return HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc))
    return HTTPException(status.HTTP_409_CONFLICT, str(exc))


@router.post("", status_code=status.HTTP_202_ACCEPTED)
def create_investigation(
    body: CreateBody,
    service: Service,
    session: Session,
    idempotency_key: Annotated[str | None, Header(max_length=128)] = None,
) -> InvestigationView:
    """Queue an Investigation. The answer arrives later; a worker writes it."""
    try:
        row, _ = service.create(session, body.question, body.scenario_run_id, idempotency_key)
    except (NotFoundError, ConflictError, QuotaExceededError, SaturatedError) as exc:
        raise _translate(exc) from exc
    return _view(row)


@router.get("")
def list_investigations(service: Service, session: Session) -> tuple[InvestigationView, ...]:
    return tuple(_view(row, with_answer=False) for row in service.list_recent(session))


@router.get("/{investigation_id}")
def get_investigation(
    investigation_id: str, service: Service, session: Session
) -> InvestigationView:
    try:
        return _view(service.get(session, investigation_id))
    except NotFoundError as exc:
        raise _translate(exc) from exc


@router.get("/{investigation_id}/trace")
def get_trace(investigation_id: str, service: Service, session: Session) -> TraceView:
    """The decisions of each step. Never model reasoning, prompts or private data."""
    try:
        row = service.get(session, investigation_id)
    except NotFoundError as exc:
        raise _translate(exc) from exc
    result = row.result or {}
    return TraceView.model_validate(
        {
            "investigation_id": row.investigation_id,
            "status": row.status.value,
            "trace": result.get("trace", []),
            "gate": result.get("gate"),
            "usage": result.get("usage"),
        }
    )


@router.get("/{investigation_id}/evidence/{evidence_id}")
def get_evidence(
    investigation_id: str, evidence_id: str, service: Service, session: Session
) -> Evidence:
    try:
        return Evidence.model_validate(service.evidence(session, investigation_id, evidence_id))
    except NotFoundError as exc:
        raise _translate(exc) from exc


@router.post("/{investigation_id}/cancel")
def cancel_investigation(
    investigation_id: str, service: Service, session: Session
) -> InvestigationView:
    """Cooperative and idempotent. A model call already made is not refunded."""
    try:
        return _view(service.cancel(session, investigation_id))
    except NotFoundError as exc:
        raise _translate(exc) from exc


@router.get("/{investigation_id}/events")
def poll_events(
    investigation_id: str,
    service: Service,
    session: Session,
    after_seq: Annotated[int, Query(ge=-1)] = -1,
    limit: Annotated[int, Query(ge=1, le=500)] = 200,
) -> EventsView:
    """Polling fallback for the event stream."""
    try:
        row, events = service.events(session, investigation_id, after_seq, limit)
    except NotFoundError as exc:
        raise _translate(exc) from exc
    return EventsView(
        status=row.status.value,
        is_terminal=row.status.is_terminal,
        events=tuple(events),
        next_after_seq=events[-1].seq if events else after_seq,
    )


def _frame(investigation_id: str, event: InvestigationEvent) -> str:
    data = {
        "schema_version": 1,
        "investigation_id": investigation_id,
        "seq": event.seq,
        "occurred_at": event.occurred_at,
        **event.payload,
    }
    return f"id: {event.seq}\nevent: {event.event_type}\ndata: {json.dumps(data)}\n\n"


@router.get("/{investigation_id}/events/stream")
async def stream_events(
    investigation_id: str,
    request: Request,
    service: Service,
    session: Session,
    after_seq: Annotated[int, Query(ge=-1)] = -1,
    last_event_id: Annotated[str | None, Header()] = None,
) -> StreamingResponse:
    """Server-sent events: a projection of the stored events, resumable by sequence.

    The stream never starts or restarts an Investigation. It ends after the terminal
    event; a client that reconnects sends `Last-Event-ID` and receives only what it missed.
    """
    try:
        service.get(session, investigation_id)
    except NotFoundError as exc:
        raise _translate(exc) from exc
    cursor = after_seq
    if last_event_id is not None and last_event_id.isdigit():
        cursor = max(cursor, int(last_event_id))

    streams: dict[str, int] = request.app.state.streams
    if streams.get(session.session_id, 0) >= MAX_STREAMS_PER_SESSION:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "too many open event streams")
    # Each open stream polls the database. Past the global cap a client falls back to
    # polling `/events`, which holds nothing open.
    if sum(streams.values()) >= request.app.state.settings.max_event_streams:
        raise busy("too many event streams are open; poll /events instead")

    async def frames() -> AsyncIterator[str]:
        nonlocal cursor
        streams[session.session_id] = streams.get(session.session_id, 0) + 1
        loop = asyncio.get_running_loop()
        started = last_sent = loop.time()
        try:
            yield "retry: 2000\n\n"
            while loop.time() - started < STREAM_MAX_SECONDS:
                row, events = await asyncio.to_thread(
                    service.events, session, investigation_id, cursor
                )
                for event in events:
                    cursor = event.seq
                    yield _frame(investigation_id, event)
                    last_sent = loop.time()
                if row.status.is_terminal and not events:
                    return
                if await request.is_disconnected():
                    return
                if not events:
                    if loop.time() - last_sent >= STREAM_KEEPALIVE_SECONDS:
                        yield ": keep-alive\n\n"
                        last_sent = loop.time()
                    await asyncio.sleep(STREAM_POLL_SECONDS)
        finally:
            streams[session.session_id] -= 1

    return StreamingResponse(
        frames(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
