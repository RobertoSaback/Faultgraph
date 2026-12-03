from typing import Protocol

from pydantic import Field

from faultgraph.domain.models import StrictModel


class ScenarioConfig(StrictModel):
    """Bounded controls of a Scenario Run. Limits follow the Custom Incident Builder."""

    incoming_requests_per_min: int = Field(default=100, ge=0, le=1000)
    execution_duration_s: int = Field(default=2, ge=1, le=60)
    worker_timeout_s: int = Field(default=30, ge=1, le=60)
    worker_concurrency: int = Field(default=5, ge=1, le=20)
    virtual_duration_s: int = Field(default=300, ge=60, le=600)


class ObservableEvent(StrictModel):
    seq: int = Field(ge=0)
    virtual_offset_ms: int = Field(ge=0)
    event_type: str
    resource_id: str
    payload: dict[str, str | int | float | bool | None] = Field(default_factory=dict)


class SimulationResult(StrictModel):
    events: tuple[ObservableEvent, ...]


class ScenarioEngine(Protocol):
    """Deterministic simulator: equal config and seed give equal events."""

    def simulate(self, config: ScenarioConfig, seed: int, max_events: int) -> SimulationResult: ...
