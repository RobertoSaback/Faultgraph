"""Decides whether the evidence supports the kind of answer that was asked for.

The gate is rules over Evidence and Signals. It has no notion of ranking quality: it
answers "is there enough to make this kind of claim", not "was retrieval good".
"""

from collections.abc import Sequence

from faultgraph.agent.schemas import (
    GateCheck,
    GateDecision,
    GateOutcome,
    Intent,
    Signal,
    ToolRequest,
)
from faultgraph.domain.enums import EvidenceKind, ToolStatus
from faultgraph.domain.models import Evidence, ToolResult

ROOT_CAUSE = "the cause of the failures"
UPSTREAM_CAUSE = "why the worker is slow or what it was waiting for"
CAPACITY_CAUSE = "that a specific capacity setting is the cause"

_SYMPTOM_QUERIES = {
    "TASK_TIMEOUT": "order worker timeout TASK_TIMEOUT task timed out",
    "ACCESS_DENIED": "IAM access denied dynamodb PutItem not authorized",
    "INVALID_PAYLOAD": "invalid payload poison message dead-letter queue",
    "DOWNSTREAM_UNAVAILABLE": "downstream unavailable retry transient failure",
}
_REPAIR_ORDER = (
    ToolRequest(tool="get_recent_logs", resource_id="order-api"),
    ToolRequest(tool="get_deployments", resource_id="order-worker"),
    ToolRequest(tool="get_metrics", resource_id="order-api", metrics=("Invocations",)),
)


def relevant_documents(
    evidence: Sequence[Evidence], min_rerank_score: float
) -> tuple[list[Evidence], bool]:
    """Documents that pass the relevance threshold, and whether relevance could be judged."""
    documents = [item for item in evidence if item.kind is EvidenceKind.DOCUMENT]
    scored = [d for d in documents if d.data and d.data.get("rerank_score") is not None]
    if not scored:
        return documents, False
    passing = [
        d
        for d in scored
        if isinstance(d.data["rerank_score"], int | float)  # type: ignore[index]
        and d.data["rerank_score"] >= min_rerank_score  # type: ignore[index]
    ]
    return passing, True


def evaluate(
    intent: Intent,
    evidence: Sequence[Evidence],
    signals: Sequence[Signal],
    tool_results: Sequence[tuple[ToolRequest, ToolResult]],
    attempted: frozenset[str],
    tried_doc_queries: frozenset[str],
    can_repair: bool,
    tool_budget_left: int,
    min_rerank_score: float,
    fallback_doc_query: str,
) -> GateDecision:
    checks: list[GateCheck] = []
    reasons: list[str] = []
    missing: list[str] = []
    prohibited: list[str] = []

    documents, judged = relevant_documents(evidence, min_rerank_score)
    has_documents = bool(documents)
    if has_documents and not judged:
        reasons.append("DOCUMENT_RELEVANCE_UNVERIFIED")

    for _, result in tool_results:
        if result.status in (ToolStatus.ERROR, ToolStatus.DENIED):
            missing.extend(result.missing or (f"{result.tool_name} returned {result.error_code}",))
        elif result.status is ToolStatus.PARTIAL:
            missing.extend(result.missing)
    missing = list(dict.fromkeys(missing))

    if intent == "knowledge":
        checks.append(GateCheck(name="relevant documents found", passed=has_documents))
        if has_documents:
            outcome: GateOutcome = "sufficient" if judged else "partial"
            if not judged:
                missing.append("a reranker to confirm that the passages answer the question")
            return GateDecision(
                decision=outcome,
                checks=tuple(checks),
                reason_codes=tuple(reasons),
                missing_evidence=tuple(missing),
            )
        retry = fallback_doc_query not in tried_doc_queries
        if can_repair and retry:
            return GateDecision(
                decision="recoverable",
                checks=tuple(checks),
                reason_codes=("NO_RELEVANT_DOCUMENTS",),
                repair_doc_queries=(fallback_doc_query,),
            )
        return GateDecision(
            decision="insufficient",
            checks=tuple(checks),
            reason_codes=("NO_RELEVANT_DOCUMENTS",),
            missing_evidence=("a document in the corpus that covers this question",),
        )

    observations = [item for item in evidence if item.kind is not EvidenceKind.DOCUMENT]
    codes = {signal.code for signal in signals}
    failure = any(signal.is_failure for signal in signals)
    checks.append(GateCheck(name="telemetry returned observations", passed=bool(observations)))

    if not observations:
        return GateDecision(
            decision="insufficient",
            checks=tuple(checks),
            reason_codes=("NO_OBSERVATIONS",),
            missing_evidence=tuple(missing) or ("telemetry in the selected window",),
        )

    if intent != "incident":
        return GateDecision(
            decision="partial" if missing else "sufficient",
            checks=tuple(checks),
            reason_codes=tuple(reasons + (["TELEMETRY_INCOMPLETE"] if missing else [])),
            missing_evidence=tuple(missing),
        )

    worker_metrics = bool(codes & {"WORKER_ERRORS", "NO_WORKER_ERRORS", "NO_INVOCATIONS"})
    worker_logs = any(
        item.kind is EvidenceKind.LOG and item.resource_id == "order-worker" for item in evidence
    )
    error_codes = sorted(c.split(":", 1)[1] for c in codes if c.startswith("ERROR_LOGS:"))
    checks += [
        GateCheck(name="worker metrics available", passed=worker_metrics),
        GateCheck(name="worker logs available", passed=worker_logs),
        GateCheck(
            name="failure mode shown by a log record",
            passed=bool(error_codes) or not failure,
            detail=", ".join(error_codes),
        ),
        GateCheck(name="relevant documents found", passed=has_documents),
    ]

    # Errors with no log record that says how, or no worker logs at all.
    unexplained = failure and not error_codes and ("WORKER_ERRORS" in codes or not worker_logs)

    repair_tools: list[ToolRequest] = []
    repair_docs: list[str] = []
    if unexplained:
        # Something is wrong and nothing says what. Look elsewhere before giving up.
        reasons.append("FAILURE_MODE_UNKNOWN")
        repair_tools = [r for r in _REPAIR_ORDER if r.fingerprint not in attempted]
    for code in error_codes:
        query = _SYMPTOM_QUERIES.get(code)
        if query and query not in tried_doc_queries:
            repair_docs.append(query)
    if "BACKLOG_GROWING" in codes and not error_codes:
        query = "SQS backlog growing arrivals exceed worker throughput"
        if query not in tried_doc_queries:
            repair_docs.append(query)

    repair_tools = repair_tools[: max(0, tool_budget_left)]
    if can_repair and (repair_tools or repair_docs):
        if repair_docs:
            reasons.append("SYMPTOM_DOCUMENTS_NOT_SEARCHED")
        return GateDecision(
            decision="recoverable",
            checks=tuple(checks),
            reason_codes=tuple(reasons),
            missing_evidence=tuple(missing),
            repair_tools=tuple(repair_tools),
            repair_doc_queries=tuple(repair_docs[:2]),
        )

    if not has_documents:
        reasons.append("NO_RELEVANT_DOCUMENTS")
    decision: GateOutcome = "sufficient"
    if unexplained:
        decision = "partial"
        prohibited.append(ROOT_CAUSE)
        if not any("order-worker" in item and "log" in item for item in missing):
            missing.append("a log record of order-worker that shows how invocations fail")
    elif error_codes:
        reasons.append("FAILURE_MODE_OBSERVED")
        prohibited.append(UPSTREAM_CAUSE)
    elif failure:
        # A growing backlog with clean logs and no errors: the flow itself is the finding.
        reasons.append("NO_ERRORS_OBSERVED")
        prohibited.append(CAPACITY_CAUSE)
    else:
        reasons.append("NO_FAILURE_OBSERVED")
    return GateDecision(
        decision=decision,
        checks=tuple(checks),
        reason_codes=tuple(reasons),
        missing_evidence=tuple(missing),
        prohibited_claims=tuple(prohibited),
    )
