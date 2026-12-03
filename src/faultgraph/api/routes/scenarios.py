from dataclasses import asdict
from typing import Annotated, Any, Self

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel, Field, model_validator

from faultgraph.api.deps import Service, Session
from faultgraph.application.scenario_runs import ControlAction, ScenarioRunView
from faultgraph.domain.errors import ConflictError, NotFoundError, QuotaExceededError
from faultgraph.scenarios.clock import ALLOWED_SPEEDS
from faultgraph.scenarios.config import ScenarioConfig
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
    config_schema: dict[str, Any]
    allowed_speeds: tuple[int, ...]


class CreateRunBody(BaseModel):
    preset_id: str | None = Field(default=None, max_length=64)
    config: ScenarioConfig | None = None

    @model_validator(mode="after")
    def _exactly_one(self) -> Self:
        if (self.preset_id is None) == (self.config is None):
            raise ValueError("give exactly one of preset_id or config")
        return self


class ControlBody(BaseModel):
    action: ControlAction
    expected_revision: int = Field(ge=0)
    speed: int | None = None
    advance_ms: int | None = Field(default=None, ge=1, le=600_000)


class EventsResponse(BaseModel):
    run: ScenarioRunView
    events: tuple[dict[str, Any], ...]
    next_after_seq: int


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
        config_schema=ScenarioConfig.model_json_schema(),
        allowed_speeds=ALLOWED_SPEEDS,
    )


@router.get("/topology")
def topology() -> TopologyResponse:
    return TopologyResponse(resources=RESOURCES, edges=EDGES)


@router.post("/runs", status_code=status.HTTP_201_CREATED)
def create_run(body: CreateRunBody, service: Service, session: Session) -> ScenarioRunView:
    try:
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
) -> EventsResponse:
    try:
        view, events = service.events(session, run_id, after_seq, limit)
    except NotFoundError as exc:
        raise _translate(exc) from exc
    return EventsResponse(
        run=view,
        events=tuple(asdict(event) for event in events),
        next_after_seq=events[-1].seq if events else after_seq,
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
