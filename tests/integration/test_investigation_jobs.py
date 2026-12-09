import asyncio
import json
import time
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel

from faultgraph.api.main import create_app
from faultgraph.application.investigation_jobs import InvestigationService, Worker
from faultgraph.application.scenario_runs import ScenarioService
from faultgraph.domain.enums import InvestigationStatus
from faultgraph.domain.settings import Settings
from faultgraph.ingestion.bundle import Bundle, build_bundle, load_current_bundle
from faultgraph.providers.llm import Budget, LLMProvider, Message, ModelResult, NoLLMProvider
from faultgraph.scenarios.presets import load_presets
from faultgraph.storage import db, investigation_store
from faultgraph.wiring import build_investigator, build_searcher
from tests.conftest import FakeReranker

REPO = Path(__file__).resolve().parents[2]
API = "/api/v1"
WHY = "Why are customer orders not being processed?"


class FakeTime:
    def __init__(self) -> None:
        self.ms = 1_800_000_000_000

    def __call__(self) -> int:
        return self.ms


class SlowLLM:
    """A model that never answers in time, to exercise cancellation mid-call."""

    model_id = "slow"

    def __init__(self) -> None:
        self.started = asyncio.Event()

    async def generate_structured[T: BaseModel](
        self, messages: tuple[Message, ...], schema: type[T], budget: Budget
    ) -> ModelResult[T]:
        self.started.set()
        await asyncio.sleep(60)
        raise AssertionError("not reached")


class Stack:
    def __init__(self, settings: Settings, bundle: Bundle, app: FastAPI, clock: FakeTime) -> None:
        self.settings, self.bundle, self.app, self.clock = settings, bundle, app, clock

    def visitor(self) -> TestClient:
        client = TestClient(self.app)
        assert client.post(f"{API}/sessions").status_code == 201
        return client

    def worker(self, llm: LLMProvider | None = None, settings: Settings | None = None) -> Worker:
        settings = settings or self.settings
        searcher = build_searcher(self.bundle, None, FakeReranker())
        investigator = build_investigator(settings, self.bundle, searcher, llm or NoLLMProvider())
        return Worker(settings, investigator, self.clock, heartbeat_seconds=0.02)

    def run(self, visitor: TestClient, preset: str = "lambda-timeout", at_s: int = 120) -> str:
        run = visitor.post(f"{API}/scenarios/runs", json={"preset_id": preset}).json()
        self.clock.ms += at_s * 100  # the clock runs at 10x
        run_id: str = run["scenario_run_id"]
        return run_id

    def ask(
        self, visitor: TestClient, run_id: str | None, question: str = WHY, **headers: str
    ) -> Any:
        body = {"question": question, "scenario_run_id": run_id}
        return visitor.post(f"{API}/investigations", json=body, headers=headers)


@pytest.fixture(scope="module")
def bundle_root(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = tmp_path_factory.mktemp("indexes")
    build_bundle(REPO / "data" / "sources.yaml", root)
    return root


@pytest.fixture
def stack(tmp_path: Path, bundle_root: Path) -> Iterator[Stack]:
    settings = Settings(
        _env_file=None,
        db_path=tmp_path / "fg.sqlite3",
        index_root=bundle_root,
        presets_dir=REPO / "data" / "scenarios" / "presets",
        min_rerank_score=2,
        max_investigations_per_session_per_day=3,
        max_investigations_global_per_day=5,
    )
    clock = FakeTime()
    app = create_app(settings, reranker=FakeReranker())
    with TestClient(app):
        scenarios = ScenarioService(settings, load_presets(settings.presets_dir), clock)
        app.state.scenarios = scenarios
        app.state.investigations = InvestigationService(
            settings, scenarios, lambda: app.state.bundle.manifest.index_version, clock
        )
        yield Stack(settings, load_current_bundle(bundle_root), app, clock)


def _frames(body: str) -> list[dict[str, Any]]:
    frames = []
    for block in body.split("\n\n"):
        fields = dict(line.split(": ", 1) for line in block.splitlines() if ": " in line)
        if "id" in fields:
            frames.append(
                {
                    "id": int(fields["id"]),
                    "event": fields["event"],
                    "data": json.loads(fields["data"]),
                }
            )
    return frames


def test_an_investigation_is_queued_then_answered_by_a_worker(stack: Stack) -> None:
    visitor = stack.visitor()
    run_id = stack.run(visitor)
    created = stack.ask(visitor, run_id)
    assert created.status_code == 202
    body = created.json()
    assert body["status"] == "queued" and body["answer"] is None and not body["is_terminal"]
    assert body["visible_until_ms"] == 120_000 and body["index_version"].startswith("idx_")
    url = body["status_url"]
    assert visitor.get(url).json()["status"] == "queued"  # nothing ran inside the request

    worker = stack.worker()
    assert asyncio.run(worker.run_once()) == body["investigation_id"]
    assert asyncio.run(worker.run_once()) is None

    done = visitor.get(url).json()
    assert done["status"] == "answered" and done["is_terminal"]
    answer = done["answer"]
    assert "trace" not in answer and answer["generation"] == "deterministic"
    assert any("TASK_TIMEOUT" in claim["text"] for claim in answer["claims"])

    trace = visitor.get(f"{url}/trace").json()
    assert [step["node"] for step in trace["trace"]][:3] == ["authorize", "rewrite", "plan"]
    assert trace["usage"]["tool_calls"] == 4 and trace["gate"]["decision"] == "sufficient"

    cited = answer["claims"][0]["evidence_ids"][0]
    evidence = visitor.get(f"{url}/evidence/{cited}").json()
    assert evidence["evidence_id"] == cited and evidence["origin"] == "simulated"
    assert visitor.get(f"{url}/evidence/ev_missing").status_code == 404
    assert [item["investigation_id"] for item in visitor.get(f"{API}/investigations").json()] == [
        body["investigation_id"]
    ]


def test_what_may_be_observed_is_frozen_when_the_question_is_asked(stack: Stack) -> None:
    visitor = stack.visitor()
    run_id = stack.run(visitor, at_s=60)
    url = stack.ask(visitor, run_id).json()["status_url"]
    stack.clock.ms += 20_000  # the scenario moves on long before a worker picks the job up
    asyncio.run(stack.worker().run_once())
    answer = visitor.get(url).json()["answer"]
    text = json.dumps(answer)
    assert "T+01:00" in text
    for later in ("T+01:10", "T+02:00", "T+03:00"):
        assert later not in text


def test_events_are_persisted_in_order_and_served_by_polling(stack: Stack) -> None:
    visitor = stack.visitor()
    url = stack.ask(visitor, stack.run(visitor)).json()["status_url"]
    assert [e["event_type"] for e in visitor.get(f"{url}/events").json()["events"]] == [
        "investigation.queued"
    ]
    asyncio.run(stack.worker().run_once())
    page = visitor.get(f"{url}/events").json()
    events = page["events"]
    assert [e["seq"] for e in events] == list(range(len(events)))
    kinds = [e["event_type"] for e in events]
    assert kinds[:2] == ["investigation.queued", "investigation.started"]
    assert kinds[-1] == "investigation.completed" and set(kinds[2:-1]) == {"stage.completed"}
    assert events[-1]["payload"] == {
        "status": "answered",
        "generation": "deterministic",
        "claims": 7,
    }
    gate = next(e for e in events if e["payload"].get("stage") == "gate")
    assert gate["payload"]["decision"] in ("recoverable", "sufficient")
    rest = visitor.get(f"{url}/events", params={"after_seq": events[3]["seq"]}).json()
    assert [e["seq"] for e in rest["events"]] == [e["seq"] for e in events[4:]]
    assert page["is_terminal"] and page["next_after_seq"] == events[-1]["seq"]


def test_the_stream_replays_stored_events_and_resumes_from_the_last_id(stack: Stack) -> None:
    visitor = stack.visitor()
    url = stack.ask(visitor, stack.run(visitor)).json()["events_url"]
    asyncio.run(stack.worker().run_once())

    response = visitor.get(url)
    assert response.headers["content-type"].startswith("text/event-stream")
    assert response.headers["cache-control"] == "no-cache"
    frames = _frames(response.text)
    assert [f["id"] for f in frames] == list(range(len(frames)))
    assert frames[0]["event"] == "investigation.queued"
    assert frames[-1]["event"] == "investigation.completed"
    assert frames[-1]["data"]["status"] == "answered" and frames[-1]["data"]["schema_version"] == 1

    resumed = _frames(visitor.get(url, headers={"Last-Event-ID": str(frames[4]["id"])}).text)
    assert [f["id"] for f in resumed] == [f["id"] for f in frames[5:]]
    assert _frames(visitor.get(url, headers={"Last-Event-ID": str(frames[-1]["id"])}).text) == []
    assert visitor.get(f"{API}/investigations").json()[0]["status"] == "answered"  # nothing re-ran
    assert stack.app.state.streams == {next(iter(stack.app.state.streams)): 0}


def test_a_session_cannot_reach_another_sessions_investigation(stack: Stack) -> None:
    alice, bob = stack.visitor(), stack.visitor()
    run_id = stack.run(alice)
    created = stack.ask(alice, run_id).json()
    asyncio.run(stack.worker().run_once())
    url = created["status_url"]
    evidence_id = alice.get(url).json()["answer"]["evidence"][0]["evidence_id"]

    for path in ("", "/trace", "/events", "/events/stream", f"/evidence/{evidence_id}"):
        assert bob.get(url + path).status_code == 404, path
    assert bob.post(f"{url}/cancel").status_code == 404
    assert bob.get(f"{API}/investigations").json() == []
    assert stack.ask(bob, run_id).status_code == 404  # someone else's scenario run
    anonymous = TestClient(stack.app)
    assert stack.ask(anonymous, None).status_code == 401
    assert anonymous.get(url).status_code == 401


def test_an_idempotency_key_never_creates_or_charges_twice(stack: Stack) -> None:
    visitor = stack.visitor()
    first = stack.ask(visitor, None, **{"Idempotency-Key": "k1"}).json()
    again = stack.ask(visitor, None, **{"Idempotency-Key": "k1"})
    assert again.status_code == 202
    assert again.json()["investigation_id"] == first["investigation_id"]
    different = stack.ask(visitor, None, "Another question", **{"Idempotency-Key": "k1"})
    assert different.status_code == 409 and different.json()["code"] == "conflict"
    assert len(visitor.get(f"{API}/investigations").json()) == 1
    assert visitor.get(f"{API}/session").json()["limits"]["investigations_left_today"] == 2


def test_quotas_are_reserved_at_creation_and_not_refunded(stack: Stack) -> None:
    visitor = stack.visitor()
    ids = [stack.ask(visitor, None).json()["investigation_id"] for _ in range(3)]
    assert visitor.post(f"{API}/investigations/{ids[0]}/cancel").json()["status"] == "cancelled"
    refused = stack.ask(visitor, None)
    assert refused.status_code == 429
    assert refused.json()["code"] == "quota_exceeded" and refused.json()["retryable"] is True
    assert refused.json()["request_id"] == refused.headers["x-request-id"]

    other = stack.visitor()
    assert stack.ask(other, None).status_code == 202
    assert stack.ask(other, None).status_code == 202
    everyone = stack.ask(other, None)  # the sixth of the day, across all sessions
    assert everyone.status_code == 429 and "demo" in everyone.json()["message"]
    stack.clock.ms += 86_400_000
    assert stack.ask(stack.visitor(), None).status_code == 202


def test_a_full_queue_is_reported_as_unavailable(tmp_path: Path, bundle_root: Path) -> None:
    settings = Settings(
        _env_file=None,
        db_path=tmp_path / "fg.sqlite3",
        index_root=bundle_root,
        presets_dir=REPO / "data" / "scenarios" / "presets",
        max_queued_investigations=2,
    )
    with TestClient(create_app(settings)) as client:
        client.post(f"{API}/sessions")
        body = {"question": "What is a dead-letter queue?"}
        assert client.post(f"{API}/investigations", json=body).status_code == 202
        assert client.post(f"{API}/investigations", json=body).status_code == 202
        full = client.post(f"{API}/investigations", json=body)
        assert full.status_code == 503 and full.json()["retryable"] is True


def test_cancelling_a_queued_investigation_is_immediate_and_idempotent(stack: Stack) -> None:
    visitor = stack.visitor()
    url = stack.ask(visitor, None).json()["status_url"]
    assert visitor.post(f"{url}/cancel").json()["status"] == "cancelled"
    assert visitor.post(f"{url}/cancel").json()["status"] == "cancelled"
    assert asyncio.run(stack.worker().run_once()) is None
    kinds = [e["event_type"] for e in visitor.get(f"{url}/events").json()["events"]]
    assert kinds == ["investigation.queued", "investigation.cancelled"]

    done = stack.ask(visitor, None, "What is a dead-letter queue?").json()["status_url"]
    asyncio.run(stack.worker().run_once())
    before = visitor.get(done).json()
    assert visitor.post(f"{done}/cancel").json() == before  # a finished answer stays


def test_cancelling_a_running_investigation_stops_the_model_call(stack: Stack) -> None:
    visitor = stack.visitor()
    url = stack.ask(visitor, stack.run(visitor)).json()["status_url"]
    llm = SlowLLM()
    worker = stack.worker(llm)

    async def scenario() -> float:
        task = asyncio.create_task(worker.run_once())
        await asyncio.wait_for(llm.started.wait(), 5)
        assert visitor.get(url).json()["status"] == "running"
        started = time.monotonic()
        assert visitor.post(f"{url}/cancel").json()["cancel_requested"] is True
        await asyncio.wait_for(task, 5)
        return time.monotonic() - started

    assert asyncio.run(scenario()) < 2
    final = visitor.get(url).json()
    assert final["status"] == "cancelled" and final["answer"] is None
    kinds = [e["event_type"] for e in visitor.get(f"{url}/events").json()["events"]]
    assert kinds[-1] == "investigation.cancelled" and "investigation.completed" not in kinds


def test_a_dead_worker_is_detected_and_cannot_overwrite_the_outcome(stack: Stack) -> None:
    visitor = stack.visitor()
    url = stack.ask(visitor, None).json()["status_url"]
    dead = stack.worker()
    claim = dead.claim()
    assert claim is not None and visitor.get(url).json()["status"] == "running"
    assert stack.worker().claim() is None  # nothing else is queued

    stack.clock.ms += stack.settings.lease_seconds * 1000 + 1
    assert stack.worker().housekeeping() == [claim.investigation.investigation_id]
    failed = visitor.get(url).json()
    assert failed["status"] == "failed"
    last = visitor.get(f"{url}/events").json()["events"][-1]
    assert last["payload"]["reason"] == "the worker stopped responding"

    # The first worker wakes up late. Its lease token no longer opens anything.
    conn = db.connect(stack.settings.db_path)
    investigation_id = claim.investigation.investigation_id
    assert not investigation_store.append_event(
        conn, investigation_id, claim.lease_token, "stage.completed", {}, stack.clock.ms
    )
    assert not investigation_store.finish(
        conn, investigation_id, claim.lease_token, InvestigationStatus.ANSWERED, {"x": 1}, {}, 0,
        stack.clock.ms,
    )  # fmt: skip
    assert investigation_store.heartbeat(
        conn, investigation_id, claim.lease_token, stack.clock.ms, 1000
    ) == (False, False)
    conn.close()
    assert visitor.get(url).json() == failed


def test_running_investigations_are_bounded(stack: Stack) -> None:
    visitor = stack.visitor()
    for _ in range(3):
        stack.ask(visitor, None)
    worker = stack.worker()
    assert worker.claim() is not None and worker.claim() is not None
    assert worker.claim() is None  # max_concurrent_investigations is 2
    statuses = [item["status"] for item in visitor.get(f"{API}/investigations").json()]
    assert sorted(statuses) == ["queued", "running", "running"]


def test_resetting_a_scenario_run_cancels_only_work_in_progress(stack: Stack) -> None:
    visitor = stack.visitor()
    run_id = stack.run(visitor)
    finished = stack.ask(visitor, run_id).json()["status_url"]
    asyncio.run(stack.worker().run_once())
    queued = stack.ask(visitor, run_id).json()["status_url"]

    reset = visitor.post(
        f"{API}/scenarios/runs/{run_id}/control", json={"action": "reset", "expected_revision": 0}
    )
    assert reset.status_code == 200
    assert visitor.get(queued).json()["status"] == "cancelled"
    reason = visitor.get(f"{queued}/events").json()["events"][-1]["payload"]["reason"]
    assert reason == "the scenario run was reset"
    kept = visitor.get(finished).json()
    assert kept["status"] == "answered" and kept["scenario_run_id"] == run_id


def test_cross_site_writes_are_refused_and_errors_share_one_shape(stack: Stack) -> None:
    visitor = stack.visitor()
    evil = stack.ask(visitor, None, Origin="https://evil.example")
    assert evil.status_code == 403
    assert evil.json() == {
        "code": "forbidden",
        "message": "origin not allowed",
        "request_id": evil.headers["x-request-id"],
        "retryable": False,
    }
    assert stack.ask(visitor, None, Origin="http://127.0.0.1:3000").status_code == 202
    assert stack.ask(visitor, None, Origin="http://testserver").status_code == 202
    assert (
        visitor.get(f"{API}/session", headers={"Origin": "https://evil.example"}).status_code == 200
    )

    invalid = visitor.post(f"{API}/investigations", json={"question": ""})
    assert invalid.status_code == 422 and invalid.json()["code"] == "invalid_request"
    assert "question" in invalid.json()["message"]
    missing = visitor.get(f"{API}/investigations/inv_nope")
    assert (missing.status_code, missing.json()["code"]) == (404, "not_found")


def test_readiness_reports_whether_a_worker_is_alive(stack: Stack) -> None:
    client = TestClient(stack.app)
    assert client.get(f"{API}/health/ready").json()["components"]["worker"] == "failed"
    conn = db.connect(stack.settings.db_path)
    investigation_store.worker_seen(conn, "wrk_test", int(time.time() * 1000))
    conn.close()
    ready = client.get(f"{API}/health/ready")
    assert ready.status_code == 200 and ready.json()["components"]["worker"] == "ok"


def test_a_visitor_clears_their_questions_and_only_theirs(stack: Stack) -> None:
    visitor, other = stack.visitor(), stack.visitor()
    run_id = stack.run(visitor)
    url = stack.ask(visitor, run_id).json()["status_url"]
    theirs = stack.ask(other, None, "How does the dead-letter queue redrive work?").json()
    worker = stack.worker()
    while asyncio.run(worker.run_once()):
        pass
    left_before = visitor.get(f"{API}/session").json()["limits"]["investigations_left_today"]

    cleared = visitor.post(f"{API}/session/clear", json={"scope": "investigations"})

    assert cleared.status_code == 200
    assert cleared.json() == {"investigations": 1, "scenario_runs": 0}
    assert visitor.get(f"{API}/investigations").json() == []
    assert visitor.get(url).status_code == 404
    assert visitor.get(f"{url}/trace").status_code == 404
    assert visitor.get(f"{API}/scenarios/runs/{run_id}").status_code == 200
    assert other.get(theirs["status_url"]).json()["status"] != "queued"
    # Clearing does not give the daily questions back.
    limits = visitor.get(f"{API}/session").json()["limits"]
    assert limits["investigations_left_today"] == left_before
    conn = db.connect(stack.settings.db_path)
    try:
        for table in ("investigation_events", "evidence"):
            owned = conn.execute(
                f"SELECT COUNT(*) FROM {table} WHERE investigation_id NOT IN"
                " (SELECT id FROM investigations)"
            ).fetchone()[0]
            assert owned == 0
    finally:
        conn.close()


def test_clearing_runs_removes_their_telemetry_and_keeps_the_daily_count(stack: Stack) -> None:
    visitor = stack.visitor()
    run_id = stack.run(visitor)

    cleared = visitor.post(f"{API}/session/clear", json={"scope": "all"})

    assert cleared.json() == {"investigations": 0, "scenario_runs": 1}
    assert visitor.get(f"{API}/scenarios/runs/{run_id}").status_code == 404
    conn = db.connect(stack.settings.db_path)
    try:
        assert conn.execute("SELECT COUNT(*) FROM observations").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM metric_points").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM scenario_answer_keys").fetchone()[0] == 0
    finally:
        conn.close()
    allowed = stack.settings.max_scenario_runs_per_session_per_day
    for _ in range(allowed - 1):
        assert (
            visitor.post(f"{API}/scenarios/runs", json={"preset_id": "healthy"}).status_code == 201
        )
        visitor.post(f"{API}/session/clear", json={"scope": "scenario_runs"})
    refused = visitor.post(f"{API}/scenarios/runs", json={"preset_id": "healthy"})
    assert refused.status_code == 429


def test_clearing_is_refused_while_an_investigation_is_in_progress(stack: Stack) -> None:
    visitor = stack.visitor()
    created = stack.ask(visitor, stack.run(visitor)).json()

    refused = visitor.post(f"{API}/session/clear", json={"scope": "all"})

    assert refused.status_code == 409
    assert visitor.get(created["status_url"]).json()["status"] == "queued"
    assert visitor.post(f"{API}/session/clear", json={"scope": "everything"}).status_code == 422


def test_the_worker_deletes_expired_sessions_but_not_work_in_progress(stack: Stack) -> None:
    done, waiting = stack.visitor(), stack.visitor()
    stack.ask(done, stack.run(done))
    asyncio.run(stack.worker().run_once())
    queued = stack.ask(waiting, None).json()
    # Both sessions expire; retention waits one more period before deleting anything.
    stack.clock.ms += (stack.settings.session_ttl_seconds + 1) * 1000
    worker = stack.worker()
    with closing(db.connect(stack.settings.db_path)) as conn:
        worker.retention(conn, stack.clock.ms)
        assert conn.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 2
        stack.clock.ms += stack.settings.expired_session_retention_seconds * 1000
        worker.retention(conn, stack.clock.ms)
        left = [row[0] for row in conn.execute("SELECT session_id FROM investigations")]
        runs = conn.execute("SELECT COUNT(*) FROM scenario_runs").fetchone()[0]
        session_count = conn.execute("SELECT COUNT(*) FROM sessions").fetchone()[0]
        reserved = conn.execute(
            "SELECT reserved_count FROM quota_ledger WHERE scope = 'global'"
        ).fetchone()[0]
    assert session_count == 1  # the one whose question is still queued
    assert runs == 0
    assert len(left) == 1
    assert queued["status"] == "queued"
    assert reserved == 2  # deleting data never gives quota back
