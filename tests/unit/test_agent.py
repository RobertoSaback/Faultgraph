from datetime import UTC, datetime

import pytest

from faultgraph.agent.gate import evaluate
from faultgraph.agent.knowledge import search_variants
from faultgraph.agent.planner import build_plan, fallback_rewrite, normalise_rewrite
from faultgraph.agent.schemas import (
    InvestigationRequest,
    ResourceInfo,
    RewritePlan,
    ToolRequest,
)
from faultgraph.agent.signals import derive_signals
from faultgraph.agent.tools import run_tool
from faultgraph.agent.verify import numbers_in
from faultgraph.domain.enums import DataMode, EvidenceKind, EvidenceOrigin, ToolStatus
from faultgraph.domain.models import Evidence, TimeRange, ToolResult
from faultgraph.providers.telemetry import ObservationContext
from faultgraph.retrieval.contracts import RankedCandidate, RetrievalConfig, RetrievalResult

NOW = datetime(2026, 12, 3, tzinfo=UTC)
CATALOG = {
    "order-queue": ResourceInfo(resource_id="order-queue", service="sqs", metrics=("Visible",)),
    "order-dlq": ResourceInfo(resource_id="order-dlq", service="sqs"),
    "order-worker": ResourceInfo(resource_id="order-worker", service="lambda", metrics=("Errors",)),
}


def _metric(resource: str, metric: str, statistic: str, values: list[float | None]) -> Evidence:
    return Evidence(
        evidence_id=f"ev_{resource}_{metric}_{statistic}",
        kind=EvidenceKind.METRIC,
        origin=EvidenceOrigin.SIMULATED,
        source="simulation",
        source_ref="m",
        text="",
        observed_at=NOW,
        resource_id=resource,
        data={
            "metric": metric,
            "statistic": statistic,
            "unit": "Count",
            "period_s": 10,
            "points": [[(i + 1) * 10_000, v] for i, v in enumerate(values)],
        },
    )


@pytest.mark.parametrize(
    ("question", "intent"),
    [
        ("Why are orders failing?", "incident"),
        ("How many messages are waiting?", "live_status"),
        ("How does the DLQ redrive work?", "knowledge"),
        ("What is the monthly cost?", "cost"),
        ("Tell me about idempotency", "knowledge"),
    ],
)
def test_fallback_rewrite_classifies_by_keywords(question: str, intent: str) -> None:
    assert fallback_rewrite(question, CATALOG).intent == intent


def test_rewrite_entities_are_limited_to_the_catalogue() -> None:
    raw = RewritePlan(
        standalone_query=" Why is  the worker slow? ",
        intent="incident",
        semantic_query="",
        lexical_queries=["a", "b", "c", "d", " "],
        entities=["payments-db", "order-worker", "order-worker"],
        subquestions=[],
    )
    clean = normalise_rewrite(raw, "Why is the worker slow?", CATALOG)
    assert clean.entities == ["order-worker"]
    assert clean.lexical_queries == ["a", "b", "c"]
    assert clean.standalone_query == "Why is the worker slow?"
    assert clean.semantic_query == clean.subquestions[0] == "Why is the worker slow?"


def test_an_incident_plan_always_looks_at_the_system() -> None:
    rewrite = fallback_rewrite("Why are orders failing?", CATALOG)
    plan = build_plan(rewrite, "Why are orders failing?", True, CATALOG)
    assert [r.tool for r in plan.tool_requests] == [
        "get_metrics",
        "get_recent_logs",
        "get_metrics",
        "get_queue_status",
    ]
    assert plan.doc_queries == ("Why are orders failing?",)
    assert build_plan(rewrite, "Why are orders failing?", False, CATALOG).scope_missing


def test_signals_separate_no_data_from_zero_and_growth_from_noise() -> None:
    evidence = [
        _metric("order-worker", "Errors", "Sum", [0, 3, 4]),
        _metric("order-worker", "Invocations", "Sum", [5, 5, 5]),
        _metric("order-worker", "Duration", "p95", [None, None, None]),
        _metric("order-queue", "ApproximateNumberOfMessagesVisible", "Sample", [2, 3, 2, 4]),
        _metric("order-queue", "ApproximateAgeOfOldestMessage", "Sample", [None, None]),
    ]
    signals = {s.code: s for s in derive_signals(evidence)}
    assert set(signals) == {"WORKER_ERRORS", "BACKLOG_NOT_GROWING"}
    assert "7 failed invocations out of 15 finished invocations" in signals["WORKER_ERRORS"].text
    growing = derive_signals(
        [_metric("order-queue", "ApproximateNumberOfMessagesVisible", "Sample", [0, 40, 90])]
    )
    assert [s.code for s in growing] == ["BACKLOG_GROWING"] and growing[0].is_failure


def test_the_gate_reports_errors_without_logs_as_unexplained() -> None:
    evidence = [
        _metric("order-worker", "Errors", "Sum", [3, 3, 3]),
        _metric("order-worker", "Invocations", "Sum", [3, 3, 3]),
    ]
    signals = derive_signals(evidence)
    failed = ToolResult(
        tool_name="get_recent_logs",
        status=ToolStatus.ERROR,
        missing=("logs of order-worker are unavailable",),
        latency_ms=0,
        error_code="SOURCE_UNAVAILABLE",
    )
    results = ((ToolRequest(tool="get_recent_logs", resource_id="order-worker"), failed),)

    def gate(can_repair: bool, budget: int) -> object:
        return evaluate(
            "incident", evidence, signals, results, frozenset(), frozenset(), can_repair, budget,
            0.0, "q",
        )  # fmt: skip

    first = gate(True, 1)
    assert first.decision == "recoverable" and len(first.repair_tools) == 1  # type: ignore[attr-defined]
    final = gate(False, 0)
    assert final.decision == "partial"  # type: ignore[attr-defined]
    assert final.prohibited_claims == ("the cause of the failures",)  # type: ignore[attr-defined]
    assert final.missing_evidence == ("logs of order-worker are unavailable",)  # type: ignore[attr-defined]


def test_numbers_ignore_evidence_aliases_and_identifiers() -> None:
    assert numbers_in("E12 shows 54 failures in 10.5 s for ord_00042 [E3]") == {54.0, 10.5}


class _Telemetry:
    def __init__(self) -> None:
        self.calls: list[tuple[str, tuple[str, ...], TimeRange]] = []

    async def list_resources(self, context: ObservationContext) -> ToolResult:
        raise RuntimeError("boom")

    async def get_metrics(
        self,
        context: ObservationContext,
        resource_id: str,
        metrics: tuple[str, ...],
        time_range: TimeRange,
        period_seconds: int,
    ) -> ToolResult:
        self.calls.append((resource_id, metrics, time_range))
        return ToolResult(tool_name="get_metrics", status=ToolStatus.EMPTY, latency_ms=0)

    async def get_recent_logs(
        self, context: ObservationContext, resource_id: str, time_range: TimeRange, limit: int
    ) -> ToolResult:
        raise AssertionError("not reached")

    async def get_queue_status(self, context: ObservationContext, queue_id: str) -> ToolResult:
        raise AssertionError("not reached")

    async def get_deployments(
        self, context: ObservationContext, resource_id: str, time_range: TimeRange
    ) -> ToolResult:
        raise AssertionError("not reached")


async def test_tools_refuse_what_is_outside_the_catalogue_or_the_scope() -> None:
    telemetry = _Telemetry()
    context = ObservationContext(
        session_id="s",
        scenario_run_id="r",
        snapshot_id="snap",
        data_mode=DataMode.SIMULATED,
        visible_until_ms=60_000,
        allowed_resource_ids=frozenset({"order-worker", "order-dlq"}),
    )
    request = InvestigationRequest(question="q", as_of=NOW, context=context, window_seconds=600)

    async def run(**fields: object) -> ToolResult:
        return await run_tool(telemetry, CATALOG, request, ToolRequest(**fields))

    assert (
        await run(tool="get_recent_logs", resource_id="payments-db")
    ).error_code == "UNKNOWN_RESOURCE"
    assert (
        await run(tool="get_recent_logs", resource_id="order-queue")
    ).error_code == "NOT_AUTHORIZED"
    assert (
        await run(tool="get_queue_status", resource_id="order-worker")
    ).error_code == "NOT_A_QUEUE"
    unknown = await run(tool="get_metrics", resource_id="order-worker", metrics=("CPU; DROP",))
    assert unknown.error_code == "UNKNOWN_METRIC" and telemetry.calls == []
    ok = await run(tool="get_metrics", resource_id="order-worker", metrics=("Errors", "Bogus"))
    assert ok.status is ToolStatus.EMPTY
    resource, metrics, window = telemetry.calls[0]
    assert (resource, metrics) == ("order-worker", ("Errors",))
    assert (window.end - window.start).total_seconds() == 600 and window.end == NOW
    failed = await run(tool="list_resources")
    assert (failed.status, failed.error_code) == (ToolStatus.ERROR, "TOOL_FAILED")
    no_scope = request.model_copy(update={"context": None})
    refused = await run_tool(telemetry, CATALOG, no_scope, ToolRequest(tool="list_resources"))
    assert refused.error_code == "NO_SCENARIO_RUN"


class _Searcher:
    index_version = "idx"

    def __init__(self, lists: dict[str, list[tuple[str, float]]]) -> None:
        self._lists = lists

    def search(self, query: str, config: RetrievalConfig | None = None) -> RetrievalResult:
        hits = self._lists[query]
        return RetrievalResult(
            query=query,
            index_version="idx",
            config=RetrievalConfig(),
            lists={},
            candidates=tuple(
                RankedCandidate(chunk_id=c, rank=i, method_ranks={}, rerank_score=score)
                for i, (c, score) in enumerate(hits, 1)
            ),
            selected=tuple(c for c, _ in hits),
            timings_ms={},
        )


def test_query_variants_are_fused_and_keep_each_chunks_best_score() -> None:
    searcher = _Searcher(
        {"a": [("c1", 1.0), ("c2", 0.5)], "b": [("c3", 4.0), ("c2", 2.5)], "c": [("c9", -3.0)]}
    )
    order, scores, warnings = search_variants(searcher, ["a", "b", "a", " ", "c"], top_k=3)
    assert order == ["c3", "c2", "c1"]
    assert scores == {"c1": 1.0, "c2": 2.5, "c3": 4.0, "c9": -3.0} and warnings == ()
    assert search_variants(searcher, [], top_k=3) == ([], {}, ())
