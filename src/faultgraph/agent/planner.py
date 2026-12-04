"""Deterministic parts of understanding and planning.

The model proposes an intent and search queries. What evidence each intent requires is
decided here, so a model cannot plan its way out of looking at the system.
"""

import re
from collections.abc import Mapping

from faultgraph.agent.schemas import (
    Intent,
    InvestigationPlan,
    ResourceInfo,
    RewritePlan,
    ToolRequest,
)

MAX_VARIANTS = 3
SCENARIO_NEEDED = "Start or select a Scenario Run, so there is a system to observe."

_ALIASES = {
    "order-dlq": ("dlq", "dead-letter", "dead letter"),
    "order-queue": ("queue", "sqs", "backlog", "waiting"),
    "order-worker": ("worker", "lambda", "timeout", "timing out", "processed", "processing"),
    "order-api": ("api", "accepted"),
}
_INCIDENT = (
    "why", "failing", "fail", "error", "not being", "stuck", "growing", "slow", "wrong",
    "problem", "incident", "broken", "root cause", "happening", "investigate",
)  # fmt: skip
_STATUS = ("how many", "current", "right now", "status", "is the", "are there", "how old", "list")
_KNOWLEDGE = ("how does", "how do", "what is", "what does", "what should", "explain", "runbook")
_COST = ("cost", "bill", "spend", "price")

WORKER_METRICS = ("Invocations", "Errors", "Duration")
QUEUE_METRICS = (
    "ApproximateNumberOfMessagesVisible",
    "NumberOfMessagesSent",
    "NumberOfMessagesDeleted",
    "ApproximateAgeOfOldestMessage",
)


def find_entities(text: str, catalog: Mapping[str, ResourceInfo]) -> tuple[str, ...]:
    lowered = text.lower()
    found = [resource for resource in catalog if resource in lowered]
    for resource, words in _ALIASES.items():
        if resource in catalog and resource not in found and any(w in lowered for w in words):
            found.append(resource)
    return tuple(found)


def fallback_rewrite(question: str, catalog: Mapping[str, ResourceInfo]) -> RewritePlan:
    """Used when no model output is available. Keyword rules, deliberately simple."""
    lowered = question.lower()
    intent: Intent
    if any(word in lowered for word in _COST):
        intent = "cost"
    elif any(word in lowered for word in _KNOWLEDGE):
        intent = "knowledge"
    elif any(word in lowered for word in _INCIDENT):
        intent = "incident"
    elif any(word in lowered for word in _STATUS):
        intent = "live_status"
    else:
        intent = "knowledge"
    return RewritePlan(
        standalone_query=question,
        intent=intent,
        semantic_query=question,
        lexical_queries=[question],
        entities=list(find_entities(question, catalog)),
        subquestions=[question],
    )


def normalise_rewrite(
    raw: RewritePlan, question: str, catalog: Mapping[str, ResourceInfo]
) -> RewritePlan:
    """Trim a model's rewrite to its limits and keep only entities that exist."""

    def clean(text: str) -> str:
        return re.sub(r"\s+", " ", text).strip()[:300]

    lexical = [clean(q) for q in raw.lexical_queries if clean(q)][:MAX_VARIANTS]
    entities = [e for e in dict.fromkeys(raw.entities) if e in catalog]
    for entity in find_entities(question, catalog):
        if entity not in entities:
            entities.append(entity)
    return RewritePlan(
        standalone_query=clean(raw.standalone_query) or question,
        intent=raw.intent,
        semantic_query=clean(raw.semantic_query) or question,
        lexical_queries=lexical or [question],
        entities=entities,
        subquestions=[clean(s) for s in raw.subquestions if clean(s)][:3] or [question],
        clarification_needed=raw.clarification_needed,
    )


def doc_queries(rewrite: RewritePlan, question: str) -> tuple[str, ...]:
    """Documents are searched with the question as asked.

    Searching the rewritten variants as well was measured (E4, decision D-56) and ranked
    worse than the original question alone, so the rewrite only classifies the intent
    and names entities. Corrective searches add their own queries later.
    """
    return (question,)


def build_plan(
    rewrite: RewritePlan, question: str, has_scenario: bool, catalog: Mapping[str, ResourceInfo]
) -> InvestigationPlan:
    intent = rewrite.intent
    if rewrite.clarification_needed:
        return InvestigationPlan(scope_missing="Could you rephrase the question?")
    if intent == "unsupported":
        return InvestigationPlan(
            unsupported="FaultGraph answers questions about the order backend it observes and "
            "about the operations documents in its corpus."
        )
    if intent == "cost":
        return InvestigationPlan(
            unsupported="Cost questions are not supported: no cost data is collected yet."
        )
    queries = doc_queries(rewrite, question)
    if intent == "knowledge":
        return InvestigationPlan(doc_queries=queries)
    if not has_scenario:
        return InvestigationPlan(scope_missing=SCENARIO_NEEDED)

    def has(resource: str) -> bool:
        return resource in catalog

    if intent == "incident":
        # A cause needs direct observation: errors and durations, logs, and the queue.
        wanted = [
            ToolRequest(tool="get_metrics", resource_id="order-worker", metrics=WORKER_METRICS),
            ToolRequest(tool="get_recent_logs", resource_id="order-worker"),
            ToolRequest(tool="get_metrics", resource_id="order-queue", metrics=QUEUE_METRICS),
            ToolRequest(tool="get_queue_status", resource_id="order-dlq"),
        ]
        return InvestigationPlan(
            tool_requests=tuple(r for r in wanted if r.resource_id and has(r.resource_id)),
            doc_queries=queries,
        )

    # live_status and comparison: the state of what was asked about, without documents.
    entities = [e for e in rewrite.entities if has(e)] or [
        "order-queue",
        "order-dlq",
        "order-worker",
    ]
    requests: list[ToolRequest] = []
    lowered = question.lower()
    if "resource" in lowered or "component" in lowered or "inventory" in lowered:
        requests.append(ToolRequest(tool="list_resources"))
    for entity in entities:
        info = catalog[entity]
        if info.service == "sqs":
            requests.append(ToolRequest(tool="get_queue_status", resource_id=entity))
            if entity == "order-queue":
                requests.append(
                    ToolRequest(tool="get_metrics", resource_id=entity, metrics=QUEUE_METRICS)
                )
        elif entity == "order-worker":
            requests.append(
                ToolRequest(tool="get_metrics", resource_id=entity, metrics=WORKER_METRICS)
            )
        elif info.metrics:
            requests.append(
                ToolRequest(tool="get_metrics", resource_id=entity, metrics=info.metrics[:5])
            )
    if "deploy" in lowered or "version" in lowered:
        requests.append(ToolRequest(tool="get_deployments", resource_id="order-worker"))
    return InvestigationPlan(tool_requests=tuple(requests))
