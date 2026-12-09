from dataclasses import asdict
from typing import Annotated, Any, Literal, Self

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field, model_validator

from faultgraph.api.admission import Admission, admission
from faultgraph.api.deps import Service, Session
from faultgraph.application.scenario_runs import ControlAction, ScenarioRunView
from faultgraph.domain.errors import ConflictError, NotFoundError, QuotaExceededError
from faultgraph.scenarios.clock import ALLOWED_SPEEDS
from faultgraph.scenarios.config import ScenarioConfig
from faultgraph.scenarios.replay import ReplayManifest
from faultgraph.scenarios.topology import EDGES, RESOURCE_IDS, RESOURCES, Resource

router = APIRouter(prefix="/scenarios", tags=["scenarios"])


class PresetSummary(BaseModel):
    """The public face of a preset. Its configuration is never listed."""

    preset_id: str
    version: int
    title: str
    description: str


class CatalogueResponse(BaseModel):
    presets: tuple[PresetSummary, ...]
    replays: tuple[ReplayManifest, ...] = ()
    config_schema: dict[str, Any]
    allowed_speeds: tuple[int, ...]


class CreateRunBody(BaseModel):
    preset_id: str | None = Field(default=None, max_length=64)
    config: ScenarioConfig | None = None
    replay_id: str | None = Field(default=None, max_length=64)

    @model_validator(mode="after")
    def _exactly_one(self) -> Self:
        given = [v for v in (self.preset_id, self.config, self.replay_id) if v is not None]
        if len(given) != 1:
            raise ValueError("give exactly one of preset_id, config or replay_id")
        return self


class ControlBody(BaseModel):
    action: ControlAction
    expected_revision: int = Field(ge=0)
    speed: int | None = None
    advance_ms: int | None = Field(default=None, ge=1, le=600_000)


class EventView(BaseModel):
    seq: int
    virtual_offset_ms: int
    event_type: str
    resource_id: str
    channel: str
    severity: str
    correlation_id: str | None
    payload: dict[str, Any]


class EventsResponse(BaseModel):
    run: ScenarioRunView
    events: tuple[EventView, ...]
    next_after_seq: int


class Series(BaseModel):
    resource_id: str
    metric: str
    statistic: str
    unit: str
    # (virtual offset in ms, value). A null value means no sample, which is not zero.
    points: tuple[tuple[int, float | None], ...]


class SeriesResponse(BaseModel):
    run: ScenarioRunView
    period_s: int
    series: tuple[Series, ...]


class MetricsResponse(BaseModel):
    run: ScenarioRunView
    resource_id: str
    metric: str
    points: tuple[dict[str, Any], ...]


class TopologyResponse(BaseModel):
    source: str = "configured inventory"
    resources: tuple[Resource, ...]
    edges: tuple[tuple[str, str], ...]


def _translate(exc: Exception) -> HTTPException:
    if isinstance(exc, NotFoundError):
        return HTTPException(status.HTTP_404_NOT_FOUND, str(exc))
    if isinstance(exc, QuotaExceededError):
        return HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, str(exc))
    return HTTPException(status.HTTP_409_CONFLICT, str(exc))


@router.get("/presets")
def list_presets(service: Service) -> CatalogueResponse:
    return CatalogueResponse(
        presets=tuple(
            PresetSummary(
                preset_id=p.preset_id, version=p.version, title=p.title, description=p.description
            )
            for p in service.presets
        ),
        replays=service.replays,
        config_schema=ScenarioConfig.model_json_schema(),
        allowed_speeds=ALLOWED_SPEEDS,
    )


@router.get("/topology")
def topology() -> TopologyResponse:
    return TopologyResponse(resources=RESOURCES, edges=EDGES)


@router.post("/runs", status_code=status.HTTP_201_CREATED)
def create_run(
    request: Request,
    body: CreateRunBody,
    service: Service,
    session: Session,
    gate: Annotated[Admission, Depends(admission)],
) -> ScenarioRunView:
    # Sessions cost nothing to create, so the per-session limit alone does not bound one
    # client. Each run stores its whole telemetry: up to about 13 MB for the largest.
    gate.check(gate.scenario_runs, request, "scenario runs")
    try:
        if body.replay_id is not None:
            return service.create_replay_run(session, body.replay_id)
        return service.create_run(session, body.preset_id, body.config)
    except (NotFoundError, ConflictError, QuotaExceededError) as exc:
        raise _translate(exc) from exc


@router.get("/runs/{run_id}")
def get_run(run_id: str, service: Service, session: Session) -> ScenarioRunView:
    try:
        return service.get_run(session, run_id)
    except NotFoundError as exc:
        raise _translate(exc) from exc


@router.post("/runs/{run_id}/control")
def control_run(
    run_id: str, body: ControlBody, service: Service, session: Session
) -> ScenarioRunView:
    try:
        return service.control(
            session, run_id, body.action, body.expected_revision, body.speed, body.advance_ms
        )
    except (NotFoundError, ConflictError, QuotaExceededError) as exc:
        raise _translate(exc) from exc


@router.get("/runs/{run_id}/events")
def list_events(
    run_id: str,
    service: Service,
    session: Session,
    after_seq: Annotated[int, Query(ge=-1)] = -1,
    limit: Annotated[int, Query(ge=1, le=500)] = 200,
    latest: Annotated[int | None, Query(ge=1, le=200)] = None,
    severity: Annotated[list[Literal["info", "warning", "error"]] | None, Query()] = None,
    resource_id: Annotated[str | None, Query(max_length=64)] = None,
) -> EventsResponse:
    """Page forward with `after_seq`, or ask for the `latest` N, optionally filtered."""
    try:
        if latest is not None:
            view, events = service.latest_events(
                session, run_id, latest, tuple(severity or ()), resource_id
            )
        else:
            view, events = service.events(session, run_id, after_seq, limit)
    except NotFoundError as exc:
        raise _translate(exc) from exc
    return EventsResponse(
        run=view,
        events=tuple(EventView.model_validate(asdict(event)) for event in events),
        next_after_seq=events[-1].seq if events else after_seq,
    )


@router.get("/runs/{run_id}/series")
def list_series(run_id: str, service: Service, session: Session) -> SeriesResponse:
    """Every metric of the run up to its clock, in one response."""
    try:
        view, points = service.all_metrics(session, run_id)
    except NotFoundError as exc:
        raise _translate(exc) from exc
    grouped: dict[tuple[str, str, str, str], list[tuple[int, float | None]]] = {}
    for point in points:
        key = (point.resource_id, point.metric, point.statistic, point.unit)
        grouped.setdefault(key, []).append((point.virtual_offset_ms, point.value))
    return SeriesResponse(
        run=view,
        period_s=view.metric_period_s,
        series=tuple(
            Series(resource_id=r, metric=m, statistic=s, unit=u, points=tuple(values))
            for (r, m, s, u), values in grouped.items()
        ),
    )


@router.get("/runs/{run_id}/metrics")
def list_metrics(
    run_id: str,
    service: Service,
    session: Session,
    resource_id: Annotated[str, Query(max_length=64)],
    metric: Annotated[str, Query(max_length=64)],
) -> MetricsResponse:
    if resource_id not in RESOURCE_IDS:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "unknown resource")
    try:
        view, points = service.metrics(session, run_id, resource_id, metric)
    except NotFoundError as exc:
        raise _translate(exc) from exc
    return MetricsResponse(
        run=view,
        resource_id=resource_id,
        metric=metric,
        points=tuple(asdict(point) for point in points),
    )
