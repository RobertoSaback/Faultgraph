from collections import Counter

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from faultgraph.scenarios.config import Deployment, ScenarioConfig
from faultgraph.scenarios.engine import (
    METRIC_PERIOD_S,
    SimulationLimitError,
    SimulationResult,
    simulate,
)

configs = st.builds(
    ScenarioConfig,
    incoming_requests_per_min=st.integers(0, 300),
    execution_duration_s=st.integers(1, 60),
    worker_timeout_s=st.integers(1, 60),
    worker_concurrency=st.integers(1, 20),
    payload_failure_percent=st.sampled_from([0, 0, 10, 100]),
    allow_dynamodb_write=st.booleans(),
    downstream_failure_percent=st.sampled_from([0, 0, 25, 100]),
    max_receive_count=st.integers(1, 5),
    visibility_timeout_s=st.integers(60, 120),
    virtual_duration_s=st.sampled_from([60, 120, 300]),
    seed=st.integers(0, 1000),
)


def _series(result: SimulationResult, resource: str, metric: str, stat: str) -> list[float | None]:
    return [
        p.value
        for p in result.metrics
        if (p.resource_id, p.metric, p.statistic) == (resource, metric, stat)
    ]


@settings(max_examples=60, deadline=None)
@given(configs)
def test_invariants_hold_for_any_configuration(config: ScenarioConfig) -> None:
    result = simulate(config)
    summary = result.summary
    horizon = config.virtual_duration_s * 1000

    # Every accepted order is in exactly one place.
    assert summary.accepted == (
        summary.completed + summary.ready + summary.in_flight + summary.dead_lettered
    )
    # No order completes twice, and none completes without being accepted.
    completed = Counter(
        e.payload["order_id"] for e in result.events if e.event_type == "order.completed"
    )
    accepted = {e.payload["order_id"] for e in result.events if e.event_type == "order.accepted"}
    assert set(completed.values()) <= {1} and set(completed) <= accepted
    assert len(completed) == summary.completed and len(accepted) == summary.accepted
    # Events are ordered, numbered without gaps, and never past the horizon.
    assert [e.seq for e in result.events] == list(range(len(result.events)))
    offsets = [e.virtual_offset_ms for e in result.events]
    assert offsets == sorted(offsets) and all(0 <= o < horizon for o in offsets)
    # Limits of the model are respected.
    assert summary.max_concurrency <= config.worker_concurrency
    receives = [
        e.payload["receive_count"] for e in result.events if e.event_type == "message.received"
    ]
    assert all(1 <= int(count) <= config.max_receive_count for count in receives)
    assert len(receives) == summary.attempts
    # Attempts are not orders: errors are counted per attempt.
    failed = sum(e.event_type == "order.processing_failed" for e in result.events)
    assert failed == sum(summary.errors_by_code.values())
    # One sample per period for every series.
    periods = config.virtual_duration_s // METRIC_PERIOD_S
    assert len(result.metrics) == 13 * periods
    assert all(p.virtual_offset_ms <= horizon for p in result.metrics)


@settings(max_examples=20, deadline=None)
@given(configs)
def test_equal_inputs_give_equal_results(config: ScenarioConfig) -> None:
    assert simulate(config) == simulate(config)


def test_a_different_seed_changes_random_failures_only() -> None:
    base = ScenarioConfig(downstream_failure_percent=25)
    assert simulate(base) != simulate(base.model_copy(update={"seed": 43}))
    plain = ScenarioConfig()
    assert simulate(plain) == simulate(plain.model_copy(update={"seed": 43}))


def test_healthy_run_completes_everything_without_errors() -> None:
    result = simulate(ScenarioConfig())
    assert result.summary.errors_by_code == {} and result.summary.dead_lettered == 0
    assert result.summary.ready == 0 and result.summary.completed >= result.summary.accepted - 5
    assert set(_series(result, "order-worker", "Errors", "Sum")) == {0}
    assert all(v == 2000 for v in _series(result, "order-worker", "Duration", "p95") if v)


def test_arrivals_above_capacity_build_the_backlog_from_the_guide() -> None:
    # 700 orders/min against 5 workers at 3 s each: about 100/min leave, 600/min pile up.
    result = simulate(ScenarioConfig(incoming_requests_per_min=700, execution_duration_s=3))
    assert result.summary.accepted == 3500
    assert 2990 <= result.summary.ready <= 3000
    assert result.summary.errors_by_code == {}
    visible = _series(result, "order-queue", "ApproximateNumberOfMessagesVisible", "Sample")
    assert visible == sorted(v or 0 for v in visible) and visible[-1] == result.summary.ready
    age = _series(result, "order-queue", "ApproximateAgeOfOldestMessage", "Sample")
    assert age[-1] is not None and age[-1] > 200


def test_timeouts_retry_and_reach_the_dead_letter_queue() -> None:
    config = ScenarioConfig(
        incoming_requests_per_min=20,
        execution_duration_s=15,
        worker_timeout_s=10,
        visibility_timeout_s=15,
    )
    result = simulate(config)
    assert result.summary.completed == 0
    assert set(result.summary.errors_by_code) == {"TASK_TIMEOUT"}
    assert result.summary.dead_lettered > 0
    failure = next(e for e in result.events if e.event_type == "order.processing_failed")
    assert failure.payload["message"] == "Task timed out after 10.00 seconds"
    assert failure.payload["duration_ms"] == 10_000 and failure.payload["retryable"] is True
    assert failure.severity == "error" and failure.channel == "log"
    # A message is dead-lettered only after its last allowed receive.
    dead = next(e for e in result.events if e.event_type == "message.dead_lettered")
    assert dead.payload["receive_count"] == config.max_receive_count
    assert _series(result, "order-dlq", "ApproximateNumberOfMessagesVisible", "Sample")[-1] == (
        result.summary.dead_lettered
    )


def test_the_earliest_failure_in_an_attempt_wins() -> None:
    def codes(**overrides: object) -> set[str]:
        return set(simulate(ScenarioConfig(**overrides)).summary.errors_by_code)

    slow = {"execution_duration_s": 40, "worker_timeout_s": 30}
    assert codes(**slow) == {"TASK_TIMEOUT"}
    assert codes(**slow, allow_dynamodb_write=False) == {"ACCESS_DENIED"}
    assert codes(**slow, allow_dynamodb_write=False, payload_failure_percent=100) == {
        "INVALID_PAYLOAD"
    }
    assert codes(downstream_failure_percent=100) == {"DOWNSTREAM_UNAVAILABLE"}
    # A dependency that would fail after the timeout never gets the chance.
    assert codes(execution_duration_s=60, worker_timeout_s=20, downstream_failure_percent=100) == {
        "TASK_TIMEOUT"
    }


def test_no_data_is_reported_as_missing_not_zero() -> None:
    result = simulate(ScenarioConfig(incoming_requests_per_min=0))
    assert result.events == ()
    assert set(_series(result, "order-worker", "Duration", "Average")) == {None}
    assert set(_series(result, "order-queue", "ApproximateAgeOfOldestMessage", "Sample")) == {None}
    assert set(_series(result, "order-worker", "Invocations", "Sum")) == {0}


def test_a_metric_period_excludes_what_happens_at_its_end() -> None:
    # One order per 10 s: the order arriving at T+10 s belongs to the second period.
    result = simulate(ScenarioConfig(incoming_requests_per_min=6))
    assert _series(result, "order-api", "Invocations", "Sum")[:3] == [1, 1, 1]


def test_deployments_are_recorded() -> None:
    deployment = Deployment(virtual_offset_ms=5000, resource_id="order-worker", version="v2")
    result = simulate(ScenarioConfig(), (deployment,))
    event = next(e for e in result.events if e.event_type == "deployment.recorded")
    assert (event.virtual_offset_ms, event.channel, event.payload) == (
        5000,
        "deployment",
        {"version": "v2"},
    )


def test_the_event_limit_stops_a_simulation() -> None:
    with pytest.raises(SimulationLimitError):
        simulate(ScenarioConfig(), max_events=100)


def test_the_worst_valid_configuration_stays_within_the_default_limit() -> None:
    worst = ScenarioConfig(
        incoming_requests_per_min=1000,
        payload_failure_percent=100,
        worker_concurrency=20,
        max_receive_count=5,
        visibility_timeout_s=30,
        virtual_duration_s=600,
    )
    assert len(simulate(worst).events) < 250_000


def test_visibility_shorter_than_the_timeout_is_refused() -> None:
    with pytest.raises(ValueError, match="visibility_timeout_s"):
        ScenarioConfig(worker_timeout_s=30, visibility_timeout_s=10)
