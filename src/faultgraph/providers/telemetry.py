from typing import Protocol

from faultgraph.domain.enums import DataMode
from faultgraph.domain.models import StrictModel, TimeRange, ToolResult


class ObservationContext(StrictModel):
    """Server-built scope of a telemetry query. Never filled from model output."""

    session_id: str
    scenario_run_id: str
    snapshot_id: str
    data_mode: DataMode
    visible_until_ms: int
    allowed_resource_ids: frozenset[str]


class TelemetryProvider(Protocol):
    """Read-only telemetry. Simulated, replay and real providers share this contract."""

    async def list_resources(self, context: ObservationContext) -> ToolResult: ...

    async def get_metrics(
        self,
        context: ObservationContext,
        resource_id: str,
        metrics: tuple[str, ...],
        time_range: TimeRange,
        period_seconds: int,
    ) -> ToolResult: ...

    async def get_recent_logs(
        self, context: ObservationContext, resource_id: str, time_range: TimeRange, limit: int
    ) -> ToolResult: ...

    async def get_queue_status(self, context: ObservationContext, queue_id: str) -> ToolResult: ...

    async def get_deployments(
        self, context: ObservationContext, resource_id: str, time_range: TimeRange
    ) -> ToolResult: ...
