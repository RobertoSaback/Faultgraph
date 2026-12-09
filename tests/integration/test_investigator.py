import re
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from faultgraph.agent import prompts
from faultgraph.agent.investigator import Investigator
from faultgraph.agent.schemas import (
    AnswerDraft,
    DraftClaim,
    FinalAnswer,
    Intent,
    InvestigationRequest,
    RewritePlan,
)
from faultgraph.application.scenario_runs import ScenarioService
from faultgraph.domain.enums import ClaimKind, InvestigationStatus
from faultgraph.domain.errors import LLMOutputError
from faultgraph.domain.settings import Settings
from faultgraph.ingestion.bundle import Bundle, build_bundle, load_current_bundle
from faultgraph.lab.export import collect
from faultgraph.lab.outputs import LabOutputs
from faultgraph.providers.llm import LLMProvider, Message, NoLLMProvider
from faultgraph.providers.stub import StubLLMProvider
from faultgraph.scenarios.presets import load_presets
from faultgraph.scenarios.replay import load_replays, write_replay
from faultgraph.storage import db
from faultgraph.wiring import build_investigator, build_searcher
from tests.conftest import FakeReranker

REPO = Path(__file__).resolve().parents[2]
WHY = "Why are customer orders not being processed?"


class FakeTime:
    def __init__(self) -> None:
        self.ms = 1_800_000_000_000

    def __call__(self) -> int:
        return self.ms


@pytest.fixture(scope="module")
def bundle(tmp_path_factory: pytest.TempPathFactory) -> Bundle:
    root = tmp_path_factory.mktemp("indexes")
    build_bundle(REPO / "data" / "sources.yaml", root)
    return load_current_bundle(root)


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    settings = Settings(
        _env_file=None,
        db_path=tmp_path / "fg.sqlite3",
        presets_dir=REPO / "data" / "scenarios" / "presets",
        min_rerank_score=2,  # the fake reranker counts shared words
    )
    conn = db.connect(settings.db_path)
    db.migrate(conn)
    conn.close()
    return settings


def _rewrite(intent: Intent, question: str = WHY) -> RewritePlan:
    return RewritePlan(
        standalone_query=question,
        intent=intent,
        semantic_query=question,
        lexical_queries=[question],
        entities=[],
        subquestions=[question],
    )


def _alias(messages: tuple[Message, ...], needle: str) -> str:
    match = re.search(
        rf'<evidence id="(E\d+)" kind="\w+">[^<]*{re.escape(needle)}', messages[-1].content
    )
    assert match, f"no evidence shown to the model contains {needle!r}"
    return match.group(1)


async def _ask(
    settings: Settings,
    bundle: Bundle,
    llm: LLMProvider,
    question: str = WHY,
    preset: str | None = None,
    at_s: int = 120,
    investigator: Investigator | None = None,
) -> FinalAnswer:
    context, as_of = None, None
    clock = FakeTime()
    if preset is not None:
        service = ScenarioService(settings, load_presets(settings.presets_dir), clock)
        _, session = service.create_session()
        run = service.create_run(session, preset, None)
        clock.ms += at_s * 100  # the clock runs at 10x
        context, as_of = service.observation_scope(session, run.scenario_run_id)
    if investigator is None:
        searcher = build_searcher(bundle, None, FakeReranker())
        investigator = build_investigator(settings, bundle, searcher, llm)
    request = InvestigationRequest(question=question, as_of=as_of or db_now(clock), context=context)
    return await investigator.investigate(request)


def db_now(clock: FakeTime) -> datetime:
    return datetime.fromtimestamp(clock.ms / 1000, UTC)


def _path(answer: FinalAnswer) -> list[str]:
    return [step.node for step in answer.trace]


async def test_a_timeout_incident_is_answered_from_computed_facts_without_a_model(
    settings: Settings, bundle: Bundle
) -> None:
    answer = await _ask(settings, bundle, NoLLMProvider(), preset="lambda-timeout")

    assert answer.status is InvestigationStatus.ANSWERED
    assert answer.generation == "deterministic" and answer.model_id is None
    assert answer.intent == "incident" and answer.data_mode == "simulated"
    text = " ".join(claim.text for claim in answer.claims)
    assert "TASK_TIMEOUT" in text and "Task timed out after 10.00 seconds" in text
    assert all(claim.kind is ClaimKind.FINDING for claim in answer.claims)
    known = {item.evidence_id for item in answer.evidence}
    assert all(claim.evidence_ids and set(claim.evidence_ids) <= known for claim in answer.claims)
    assert answer.gate is not None and "FAILURE_MODE_OBSERVED" in answer.gate.reason_codes
    assert answer.gate.prohibited_claims  # why the worker is slow stays unknown
    assert answer.usage.llm_calls == 0 and answer.usage.tool_calls == 4


async def test_observed_error_codes_trigger_a_corrective_document_search(
    settings: Settings, bundle: Bundle
) -> None:
    answer = await _ask(settings, bundle, NoLLMProvider(), preset="lambda-timeout")
    assert _path(answer) == [
        "authorize", "rewrite", "plan", "collect", "assemble", "gate", "repair", "collect",
        "assemble", "gate", "generate", "verify", "finalize",
    ]  # fmt: skip
    repair = next(step for step in answer.trace if step.node == "repair")
    assert repair.detail["doc_queries"] == ["order worker timeout TASK_TIMEOUT task timed out"]
    assert answer.usage.corrective_attempts == 1 and answer.usage.searches == 2
    documents = [item for item in answer.evidence if item.kind == "document"]
    assert any(item.source == "runbook-order-worker-timeout" for item in documents)


async def test_verification_removes_or_downgrades_what_the_evidence_does_not_support(
    settings: Settings, bundle: Bundle
) -> None:
    def draft(messages: tuple[Message, ...]) -> AnswerDraft:
        log = _alias(messages, "error_code=TASK_TIMEOUT")
        errors = _alias(messages, "order-worker Errors")
        document = _alias(messages, "[runbook-")
        return AnswerDraft(
            summary="The worker failed 999 times.",
            claims=[
                DraftClaim(
                    kind="finding",
                    text=f"Invocations end in TASK_TIMEOUT [{log}].",
                    evidence_ids=[log],
                ),
                DraftClaim(
                    kind="finding", text="The worker failed 999 times.", evidence_ids=[errors]
                ),
                DraftClaim(kind="finding", text="The table is throttled.", evidence_ids=["E99"]),
                DraftClaim(
                    kind="finding", text="Failed messages are retried.", evidence_ids=[document]
                ),
                DraftClaim(kind="recommendation", text="Inspect the slow step.", evidence_ids=[]),
            ],
        )

    llm = StubLLMProvider({RewritePlan: [_rewrite("incident")], AnswerDraft: [draft]})
    answer = await _ask(settings, bundle, llm, preset="lambda-timeout")

    assert answer.status is InvestigationStatus.ANSWERED and answer.generation == "llm"
    assert [(c.kind.value, c.text) for c in answer.claims] == [
        ("finding", "Invocations end in TASK_TIMEOUT ."),
        ("hypothesis", "Failed messages are retried."),
        ("recommendation", "Inspect the slow step."),
    ]
    assert {r.reason for r in answer.removed_claims} == {
        "states 999, absent from the cited evidence",
        "cites no evidence that exists",
    }
    # The model's summary repeated a removed claim, so it was rebuilt from what survived.
    assert "999" not in answer.summary and "TASK_TIMEOUT" in answer.summary
    assert answer.usage.llm_calls == 2


async def test_prompts_keep_evidence_out_of_the_system_message(
    settings: Settings, bundle: Bundle
) -> None:
    llm = StubLLMProvider({RewritePlan: [_rewrite("incident")], AnswerDraft: []})
    await _ask(settings, bundle, llm, preset="lambda-timeout")
    schema, messages = llm.calls[-1]
    assert schema is AnswerDraft
    assert [m.role for m in messages] == ["system", "user"]
    assert messages[0].content == prompts.GENERATE_SYSTEM
    assert (
        "<evidence id=" in messages[1].content and "Claims you must not make" in messages[1].content
    )


async def test_missing_logs_give_a_partial_answer_that_names_no_cause(
    settings: Settings, bundle: Bundle
) -> None:
    def draft(messages: tuple[Message, ...]) -> AnswerDraft:
        errors = _alias(messages, "order-worker Errors")
        return AnswerDraft(
            summary="Orders fail.",
            claims=[
                DraftClaim(
                    kind="finding",
                    text="Orders fail because the worker runs out of memory.",
                    evidence_ids=[errors],
                )
            ],
        )

    llm = StubLLMProvider({RewritePlan: [_rewrite("incident")], AnswerDraft: [draft]})
    answer = await _ask(settings, bundle, llm, preset="insufficient-evidence", at_s=200)

    assert answer.status is InvestigationStatus.PARTIAL
    assert [c.kind for c in answer.claims] == [ClaimKind.HYPOTHESIS]
    assert "logs of order-worker are unavailable" in answer.limitations
    assert answer.gate is not None and answer.gate.decision == "partial"
    assert "FAILURE_MODE_UNKNOWN" in answer.gate.reason_codes
    # It looked elsewhere before settling for a partial answer, within the tool budget.
    repair = next(step for step in answer.trace if step.node == "repair")
    assert repair.detail["tools"] == [
        "get_recent_logs:order-api:",
        "get_deployments:order-worker:",
    ]
    assert answer.usage.tool_calls == 6
    exposed = answer.model_dump_json()
    for secret in ("TASK_TIMEOUT", "timed out", "answer_key", "insufficient-evidence", "v42"):
        assert secret not in exposed, secret


async def test_a_healthy_system_is_reported_as_healthy(settings: Settings, bundle: Bundle) -> None:
    answer = await _ask(settings, bundle, NoLLMProvider(), preset="healthy")
    assert answer.status is InvestigationStatus.ANSWERED
    assert answer.gate is not None and answer.gate.reason_codes == ("NO_FAILURE_OBSERVED",)
    text = " ".join(claim.text for claim in answer.claims)
    assert "with no errors" in text and "is an error" in text
    assert "repair" not in _path(answer)


async def test_a_backlog_without_errors_is_answered_without_blaming_a_setting(
    settings: Settings, bundle: Bundle
) -> None:
    answer = await _ask(
        settings, bundle, NoLLMProvider(), "Why is the queue growing?", "sqs-backlog"
    )
    assert answer.status is InvestigationStatus.ANSWERED
    assert answer.gate is not None and "NO_ERRORS_OBSERVED" in answer.gate.reason_codes
    assert answer.gate.prohibited_claims == ("that a specific capacity setting is the cause",)
    text = " ".join(claim.text for claim in answer.claims)
    assert "rose from" in text and "received 1400 messages" in text
    assert answer.usage.tool_calls == 4  # nothing was unexplained, so no extra tools


async def test_a_status_question_uses_telemetry_and_no_documents(
    settings: Settings, bundle: Bundle
) -> None:
    question = "How many messages are waiting in the queue right now?"
    answer = await _ask(settings, bundle, NoLLMProvider(), question, "sqs-backlog")
    assert answer.intent == "live_status" and answer.status is InvestigationStatus.ANSWERED
    assert any("messages waiting" in claim.text for claim in answer.claims)
    assert all(item.kind != "document" for item in answer.evidence)
    assert answer.usage.searches == 0


async def test_a_knowledge_question_is_answered_from_documents_alone(
    settings: Settings, bundle: Bundle
) -> None:
    question = "How does the dead-letter queue redrive work?"

    def draft(messages: tuple[Message, ...]) -> AnswerDraft:
        document = _alias(messages, "[runbook-dlq-recovery")
        return AnswerDraft(
            summary="Redrive moves messages back.",
            claims=[
                DraftClaim(
                    kind="finding", text="Redrive moves messages back.", evidence_ids=[document]
                )
            ],
        )

    llm = StubLLMProvider({RewritePlan: [_rewrite("knowledge", question)], AnswerDraft: [draft]})
    answer = await _ask(settings, bundle, llm, question)
    assert answer.status is InvestigationStatus.ANSWERED and answer.data_mode is None
    assert [c.kind for c in answer.claims] == [ClaimKind.FINDING]  # documents may support these
    assert answer.usage.tool_calls == 0
    assert answer.evidence and all(item.origin == "document" for item in answer.evidence)


async def test_a_question_outside_the_corpus_is_not_answered(
    settings: Settings, bundle: Bundle
) -> None:
    question = "How does a Kubernetes horizontal pod autoscaler pick replicas?"
    llm = StubLLMProvider({RewritePlan: [_rewrite("knowledge", question)], AnswerDraft: []})
    answer = await _ask(settings, bundle, llm, question)
    assert answer.status is InvestigationStatus.INSUFFICIENT_EVIDENCE
    assert answer.claims == () and answer.generation == "none"
    assert answer.gate is not None and answer.gate.reason_codes == ("NO_RELEVANT_DOCUMENTS",)
    # The original question was already one of the searches, so there is nothing to retry.
    assert "generate" not in _path(answer) and "repair" not in _path(answer)
    assert [schema for schema, _ in llm.calls] == [RewritePlan]  # no model call to write


async def test_an_incident_question_without_a_scenario_run_asks_for_one(
    settings: Settings, bundle: Bundle
) -> None:
    answer = await _ask(settings, bundle, NoLLMProvider())
    assert answer.status is InvestigationStatus.NEEDS_CLARIFICATION
    assert answer.clarification_question and "Scenario Run" in answer.clarification_question
    assert _path(answer) == ["authorize", "rewrite", "plan", "clarification", "finalize"]


@pytest.mark.parametrize("intent", ["unsupported", "cost"])
async def test_out_of_scope_questions_explain_the_scope(
    settings: Settings, bundle: Bundle, intent: Intent
) -> None:
    llm = StubLLMProvider({RewritePlan: [_rewrite(intent)]})
    answer = await _ask(settings, bundle, llm, "What is the weather?", "healthy")
    assert answer.status is InvestigationStatus.INSUFFICIENT_EVIDENCE
    assert answer.usage.tool_calls == 0 and answer.claims == ()
    assert "order backend" in answer.summary or "Cost questions" in answer.summary


async def test_invalid_model_output_gets_one_repair_and_then_a_fallback(
    settings: Settings, bundle: Bundle
) -> None:
    bad = LLMOutputError("not json")
    llm = StubLLMProvider({RewritePlan: [bad, bad], AnswerDraft: [bad, bad]})
    answer = await _ask(settings, bundle, llm, preset="lambda-timeout")
    assert answer.status is InvestigationStatus.ANSWERED and answer.generation == "deterministic"
    assert answer.usage.llm_calls == 4
    rewrite = next(step for step in answer.trace if step.node == "rewrite")
    assert rewrite.detail["source"] == "invalid_output" and rewrite.detail["intent"] == "incident"
    repair_message = llm.calls[1][1][-1]
    assert repair_message.role == "user" and "not a valid object" in repair_message.content


async def test_budgets_bound_model_and_tool_calls(settings: Settings, bundle: Bundle) -> None:
    tight = settings.model_copy(update={"max_llm_calls": 1, "max_tool_calls": 2})
    llm = StubLLMProvider({RewritePlan: [_rewrite("incident")], AnswerDraft: []})
    searcher = build_searcher(bundle, None, FakeReranker())
    investigator = build_investigator(tight, bundle, searcher, llm)
    answer = await _ask(tight, bundle, llm, preset="lambda-timeout", investigator=investigator)
    assert answer.usage.llm_calls == 1 and answer.usage.tool_calls == 2
    generate = next(step for step in answer.trace if step.node == "generate")
    assert generate.detail["source"] == "budget_exhausted"
    assert answer.generation == "deterministic"


async def test_nothing_is_claimed_before_any_telemetry_exists(
    settings: Settings, bundle: Bundle
) -> None:
    answer = await _ask(settings, bundle, NoLLMProvider(), preset="lambda-timeout", at_s=5)
    assert answer.status is InvestigationStatus.INSUFFICIENT_EVIDENCE
    assert answer.claims == () and "generate" not in _path(answer)


async def test_a_context_of_another_session_yields_nothing(
    settings: Settings, bundle: Bundle
) -> None:
    clock = FakeTime()
    service = ScenarioService(settings, load_presets(settings.presets_dir), clock)
    _, owner = service.create_session()
    _, other = service.create_session()
    run = service.create_run(owner, "lambda-timeout", None)
    clock.ms += 12_000
    context, as_of = service.observation_scope(owner, run.scenario_run_id)
    forged = context.model_copy(update={"session_id": other.session_id})
    searcher = build_searcher(bundle, None, FakeReranker())
    investigator = build_investigator(settings, bundle, searcher, NoLLMProvider())
    answer = await investigator.investigate(
        InvestigationRequest(question=WHY, as_of=as_of, context=forged)
    )
    assert answer.status is InvestigationStatus.INSUFFICIENT_EVIDENCE
    assert all(item.kind == "document" for item in answer.evidence)
    collect = next(step for step in answer.trace if step.node == "collect")
    assert '"status":"denied"' in collect.model_dump_json()
    assert '"status":"ok"' not in collect.model_dump_json()


async def test_an_unexpected_error_fails_the_investigation_without_a_draft(
    settings: Settings, bundle: Bundle
) -> None:
    searcher = build_searcher(bundle, None, FakeReranker())
    investigator = build_investigator(settings, bundle, searcher, NoLLMProvider())

    class Broken:
        index_version = "x"

        def search(self, query: str, config: object = None) -> object:
            raise RuntimeError("boom")

    investigator._deps = replace(investigator._deps, searcher=Broken())  # type: ignore[arg-type]
    answer = await _ask(
        settings, bundle, NoLLMProvider(), "What is a dead-letter queue?", investigator=investigator
    )
    assert answer.status is InvestigationStatus.FAILED and answer.claims == ()
    assert answer.limitations == ("internal error: RuntimeError",)


class _LabMetrics:
    """CloudWatch for a lab whose worker starts timing out in the fourth minute."""

    def __init__(self, start: datetime) -> None:
        self.start = start

    def get_metric_data(self, **kwargs: Any) -> dict[str, Any]:
        results = []
        for query in kwargs["MetricDataQueries"]:
            name = query["MetricStat"]["Metric"]["MetricName"]
            stat = query["MetricStat"]["Stat"]
            queue = query["MetricStat"]["Metric"]["Dimensions"][0]["Value"].endswith("queue")
            values = []
            for minute in range(10):
                broken = minute >= 3
                value = {
                    "Invocations": 6.0,
                    "Errors": 6.0 if broken else 0.0,
                    "Duration": 3000.0 if broken else 210.0,
                    "ConcurrentExecutions": 2.0,
                    "NumberOfMessagesSent": 6.0,
                    "NumberOfMessagesDeleted": 0.0 if broken else 6.0,
                    "ApproximateNumberOfMessagesVisible": (
                        max(0.0, (minute - 2) * 6.0) if queue else 0.0
                    ),
                    "ApproximateNumberOfMessagesNotVisible": 2.0 if broken else 0.0,
                    "ApproximateAgeOfOldestMessage": max(0.0, (minute - 2) * 60.0),
                }[name]
                values.append(value if stat != "Average" or not broken else 3000.0)
            stamps = [self.start + timedelta(minutes=m) for m in range(10)]
            results.append({"Id": query["Id"], "Timestamps": stamps, "Values": values})
        return {"MetricDataResults": results}


class _LabLogs:
    def __init__(self, start: datetime) -> None:
        self.base = int(start.timestamp() * 1000)

    def filter_log_events(self, **kwargs: Any) -> dict[str, Any]:
        if kwargs["logGroupName"].endswith("order-api"):
            return {"events": []}
        events = []
        for second in range(190, 600, 10):
            line = (
                "2026-11-20T10:00:00Z 0f8fad5b-d9cb-469f-a165-70867728950e "
                "Task timed out after 3.00 seconds"
            )
            events.append({"timestamp": self.base + second * 1000, "message": line})
        return {"events": events}


class _LabFunctions:
    def __init__(self, modified: datetime) -> None:
        self.modified = modified

    def get_function_configuration(self, **kwargs: Any) -> dict[str, Any]:
        return {
            "LastModified": self.modified.strftime("%Y-%m-%dT%H:%M:%S.000+0000"),
            "Environment": {"Variables": {"WORKER_VERSION": "v2"}},
        }


async def test_an_exported_lab_window_is_investigated_as_a_replay(
    settings: Settings, bundle: Bundle, tmp_path: Path
) -> None:
    start = datetime(2026, 11, 20, 10, 0, tzinfo=UTC)
    outputs = LabOutputs(
        account_id="123456789012",
        region="us-east-1",
        worker_version="v2",
        api_function="faultgraph-lab-order-api",
        worker_function="faultgraph-lab-order-worker",
        api_log_group="/aws/lambda/faultgraph-lab-order-api",
        worker_log_group="/aws/lambda/faultgraph-lab-order-worker",
        order_queue_name="faultgraph-lab-order-queue",
        order_queue_url="https://sqs.example/queue",
        order_dlq_name="faultgraph-lab-order-dlq",
        orders_table="faultgraph-lab-orders",
        reports_bucket="faultgraph-lab-reports-1",
        telemetry_role_arn="arn:aws:iam::123456789012:role/faultgraph-lab-telemetry",
    )
    replay = collect(
        _LabMetrics(start),
        _LabLogs(start),
        _LabFunctions(start + timedelta(seconds=170)),
        outputs,
        start,
        start + timedelta(minutes=10),
        "lab-worker-timeout",
        "Worker timeouts",
        "A test recording shaped like a CloudWatch export.",
    )
    write_replay(replay, tmp_path / "replays")

    clock = FakeTime()
    service = ScenarioService(
        settings,
        load_presets(settings.presets_dir),
        clock,
        replays=load_replays(tmp_path / "replays"),
    )
    _, session = service.create_session()
    run = service.create_replay_run(session, "lab-worker-timeout")
    clock.ms += 60_000  # ten virtual minutes at 10x
    context, as_of = service.observation_scope(session, run.scenario_run_id)
    investigator = build_investigator(
        settings, bundle, build_searcher(bundle, None, FakeReranker()), NoLLMProvider()
    )
    answer = await investigator.investigate(
        InvestigationRequest(question=WHY, as_of=as_of, context=context)
    )

    assert answer.data_mode == "replay"
    assert answer.status is InvestigationStatus.ANSWERED
    text = answer.summary + " ".join(claim.text for claim in answer.claims)
    assert "TASK_TIMEOUT" in text
    assert all(e.origin == "replay" for e in answer.evidence if e.resource_id)


async def test_a_spent_deadline_still_ends_in_a_terminal_answer(
    settings: Settings, bundle: Bundle
) -> None:
    # model_copy skips validation, so the deadline can be already over when the run starts.
    spent = settings.model_copy(update={"max_investigation_seconds": 0})
    llm = StubLLMProvider({RewritePlan: [_rewrite("incident")], AnswerDraft: []})
    investigator = build_investigator(
        spent, bundle, build_searcher(bundle, None, FakeReranker()), llm
    )
    answer = await _ask(spent, bundle, llm, preset="lambda-timeout", investigator=investigator)
    assert answer.status.is_terminal
    assert answer.usage.llm_calls == 0 and answer.usage.tool_calls == 0
    assert "the time budget of the investigation ran out" in answer.limitations
    assert _path(answer)[-1] == "finalize"


@pytest.mark.parametrize("retries", [0, 1, 2])
@pytest.mark.parametrize(
    ("preset", "question"),
    [
        ("lambda-timeout", WHY),
        ("insufficient-evidence", WHY),
        (None, "How do I recover messages from a dead-letter queue?"),
    ],
)
async def test_corrective_loops_never_exceed_their_budget(
    settings: Settings, bundle: Bundle, retries: int, preset: str | None, question: str
) -> None:
    limited = settings.model_copy(update={"max_corrective_retries": retries})
    llm = NoLLMProvider()
    investigator = build_investigator(
        limited, bundle, build_searcher(bundle, None, FakeReranker()), llm
    )
    answer = await _ask(
        limited, bundle, llm, question=question, preset=preset, investigator=investigator
    )
    assert _path(answer).count("repair") <= retries
    assert answer.usage.corrective_attempts <= retries
    assert answer.status.is_terminal
