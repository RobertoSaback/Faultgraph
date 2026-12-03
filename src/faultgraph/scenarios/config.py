from typing import Self

from pydantic import Field, model_validator

from faultgraph.domain.models import StrictModel


class ScenarioConfig(StrictModel):
    """The bounded controls of a Scenario Run.

    Every field has hard limits, so no combination can make a simulation unbounded.
    """

    incoming_requests_per_min: int = Field(default=100, ge=0, le=1000)
    execution_duration_s: int = Field(default=2, ge=1, le=60)
    worker_timeout_s: int = Field(default=30, ge=1, le=60)
    worker_concurrency: int = Field(default=5, ge=1, le=20)
    payload_failure_percent: int = Field(default=0, ge=0, le=100)
    allow_dynamodb_write: bool = True
    downstream_failure_percent: int = Field(default=0, ge=0, le=100)
    max_receive_count: int = Field(default=3, ge=1, le=5)
    visibility_timeout_s: int = Field(default=60, ge=5, le=600)
    virtual_duration_s: int = Field(default=300, ge=60, le=600)
    seed: int = Field(default=42, ge=0, le=2**31 - 1)

    @model_validator(mode="after")
    def _visibility_covers_the_timeout(self) -> Self:
        # A shorter visibility timeout would redeliver a message while its attempt is still
        # running. The simulator does not model that, so the combination is refused.
        if self.visibility_timeout_s < self.worker_timeout_s:
            raise ValueError("visibility_timeout_s must be at least worker_timeout_s")
        return self


class Deployment(StrictModel):
    """A deployment recorded during a Scenario Run."""

    virtual_offset_ms: int = Field(ge=0)
    resource_id: str
    version: str


class TelemetryGaps(StrictModel):
    """Telemetry that a Scenario Run withholds, as a real outage of a source would."""

    logs_unavailable_for: tuple[str, ...] = ()
    deployments_unavailable: bool = False
    metrics_unavailable: tuple[tuple[str, str], ...] = ()

    @property
    def is_empty(self) -> bool:
        return not (
            self.logs_unavailable_for or self.deployments_unavailable or self.metrics_unavailable
        )
