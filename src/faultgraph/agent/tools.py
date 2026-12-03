"""The only way the investigator reaches telemetry: a closed, validated tool set."""

import asyncio
from collections.abc import Mapping
from datetime import timedelta

from faultgraph.agent.schemas import InvestigationRequest, ResourceInfo, ToolRequest
from faultgraph.domain.enums import ToolStatus
from faultgraph.domain.models import TimeRange, ToolResult
from faultgraph.providers.telemetry import TelemetryProvider

TOOL_TIMEOUT_SECONDS = 5.0
MAX_METRICS_PER_CALL = 5
MAX_LOG_LINES = 50
METRIC_PERIOD_SECONDS = 10


def _refused(request: ToolRequest, code: str) -> ToolResult:
    return ToolResult(
        tool_name=request.tool, status=ToolStatus.DENIED, latency_ms=0, error_code=code
    )


async def run_tool(
    telemetry: TelemetryProvider,
    catalog: Mapping[str, ResourceInfo],
    investigation: InvestigationRequest,
    request: ToolRequest,
) -> ToolResult:
    """Validate a request against the catalogue and the authorised scope, then run it.

    The resource scope, the time window and the clock come from the server-built
    context. Nothing a model writes can widen them.
    """
    context = investigation.context
    if context is None:
        return _refused(request, "NO_SCENARIO_RUN")
    window = TimeRange(
        start=investigation.as_of - timedelta(seconds=investigation.window_seconds),
        end=investigation.as_of,
    )
    resource = request.resource_id
    if request.tool != "list_resources":
        if resource is None or resource not in catalog:
            return _refused(request, "UNKNOWN_RESOURCE")
        if resource not in context.allowed_resource_ids:
            return _refused(request, "NOT_AUTHORIZED")
    try:
        async with asyncio.timeout(TOOL_TIMEOUT_SECONDS):
            if request.tool == "list_resources":
                return await telemetry.list_resources(context)
            assert resource is not None
            if request.tool == "get_metrics":
                allowed = [m for m in request.metrics if m in catalog[resource].metrics]
                if not allowed:
                    return _refused(request, "UNKNOWN_METRIC")
                return await telemetry.get_metrics(
                    context,
                    resource,
                    tuple(allowed[:MAX_METRICS_PER_CALL]),
                    window,
                    METRIC_PERIOD_SECONDS,
                )
            if request.tool == "get_recent_logs":
                return await telemetry.get_recent_logs(context, resource, window, MAX_LOG_LINES)
            if request.tool == "get_queue_status":
                if catalog[resource].service != "sqs":
                    return _refused(request, "NOT_A_QUEUE")
                return await telemetry.get_queue_status(context, resource)
            return await telemetry.get_deployments(context, resource, window)
    except TimeoutError:
        code = "TIMEOUT"
    except Exception:
        # A failing tool is reported as a failure, never as an empty result.
        code = "TOOL_FAILED"
    return ToolResult(
        tool_name=request.tool,
        status=ToolStatus.ERROR,
        missing=(f"{request.tool} failed for {resource}",),
        latency_ms=int(TOOL_TIMEOUT_SECONDS * 1000) if code == "TIMEOUT" else 0,
        error_code=code,
    )
