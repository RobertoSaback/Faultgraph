"""The investigation graph. Routes are chosen by code; models only fill typed objects."""

import asyncio
import time
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from typing import Any, Literal, TypedDict

from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, JsonValue

from faultgraph.agent import gate as quality_gate
from faultgraph.agent import prompts
from faultgraph.agent.knowledge import Searcher, document_evidence
from faultgraph.agent.pack import build_pack
from faultgraph.agent.planner import build_plan, fallback_rewrite, normalise_rewrite
from faultgraph.agent.schemas import (
    AnswerDraft,
    FinalAnswer,
    GateDecision,
    InvestigationPlan,
    InvestigationRequest,
    PackItem,
    RemovedClaim,
    ResourceInfo,
    RewritePlan,
    Signal,
    ToolRequest,
    TraceStep,
    Usage,
)
from faultgraph.agent.signals import clock, derive_signals
from faultgraph.agent.tools import run_tool
from faultgraph.agent.verify import claims_from_signals, summary_from_claims, verify_draft
from faultgraph.domain.enums import EvidenceKind, InvestigationStatus
from faultgraph.domain.errors import LLMOutputError, LLMUnavailableError
from faultgraph.domain.models import Chunk, Claim, Evidence, ToolResult
from faultgraph.providers.llm import Budget, LLMProvider, Message
from faultgraph.providers.telemetry import TelemetryProvider

Generation = Literal["llm", "deterministic", "none"]
DOCUMENTS_IN_PACK = 4
MAX_SEARCH_CYCLES = 3
RECURSION_LIMIT = 40
# A rewrite repeats the question in three forms. 300 tokens cut it short for a question of
# a few sentences, and the investigator then fell back to keyword rules.
REWRITE_OUTPUT_TOKENS = 700


@dataclass(frozen=True)
class AgentLimits:
    max_llm_calls: int = 8
    max_tool_calls: int = 6
    max_corrective_retries: int = 2
    deadline_seconds: float = 300
    llm_timeout_seconds: float = 180
    llm_context_tokens: int = 8192
    llm_max_output_tokens: int = 700
    min_rerank_score: float = 0.0


@dataclass(frozen=True)
class AgentDeps:
    llm: LLMProvider
    catalog: Mapping[str, ResourceInfo]
    searcher: Searcher | None = None
    chunks: Mapping[str, Chunk] = field(default_factory=dict)
    telemetry: TelemetryProvider | None = None
    limits: AgentLimits = AgentLimits()


@dataclass
class _Meter:
    """Spending of one investigation. Reserved before each call, never after."""

    limits: AgentLimits
    started: float = field(default_factory=time.monotonic)
    llm_calls: int = 0
    tool_calls: int = 0
    searches: int = 0
    input_tokens: int = 0
    output_tokens: int = 0

    def expired(self) -> bool:
        return time.monotonic() - self.started >= self.limits.deadline_seconds

    def remaining_seconds(self) -> float:
        return max(0.0, self.limits.deadline_seconds - (time.monotonic() - self.started))

    def take_llm(self) -> bool:
        if self.expired() or self.llm_calls >= self.limits.max_llm_calls:
            return False
        self.llm_calls += 1
        return True

    def take_tool(self) -> bool:
        if self.expired() or self.tool_calls >= self.limits.max_tool_calls:
            return False
        self.tool_calls += 1
        return True


StepObserver = Callable[[TraceStep], Awaitable[None]]


class State(TypedDict, total=False):
    request: InvestigationRequest
    on_step: StepObserver | None
    meter: _Meter
    trace: tuple[TraceStep, ...]
    next_node: str
    rewrite: RewritePlan
    plan: InvestigationPlan
    attempt: int
    pending_tools: tuple[ToolRequest, ...]
    pending_doc_queries: tuple[str, ...]
    attempted: frozenset[str]
    tried_doc_queries: frozenset[str]
    tool_results: tuple[tuple[ToolRequest, ToolResult], ...]
    documents: tuple[Evidence, ...]
    warnings: tuple[str, ...]
    evidence: tuple[Evidence, ...]
    signals: tuple[Signal, ...]
    pack: tuple[PackItem, ...]
    gate: GateDecision
    draft: AnswerDraft | None
    claims: tuple[Claim, ...]
    removed: tuple[RemovedClaim, ...]
    summary: str
    generation: Generation
    status: InvestigationStatus
    clarification: str | None
    limitations: tuple[str, ...]
    answer: FinalAnswer


Node = Callable[[State], Awaitable[dict[str, Any]]]


class Investigator:
    """Runs one investigation to a terminal answer. Holds no state between calls."""

    def __init__(self, deps: AgentDeps) -> None:
        self._deps = deps
        self._graph = self._build()

    async def investigate(
        self, request: InvestigationRequest, on_step: StepObserver | None = None
    ) -> FinalAnswer:
        """Run to a terminal answer. `on_step` is told each decision as it is made.

        Cancelling the task that awaits this stops the investigation at once, including
        a model call in flight.
        """
        meter = _Meter(self._deps.limits)
        initial: State = {
            "request": request,
            "on_step": on_step,
            "meter": meter,
            "trace": (),
            "attempt": 0,
            "attempted": frozenset(),
            "tried_doc_queries": frozenset(),
            "tool_results": (),
            "documents": (),
            "warnings": (),
        }
        try:
            final = await self._graph.ainvoke(initial, {"recursion_limit": RECURSION_LIMIT})
            answer: FinalAnswer = final["answer"]
            return answer
        except Exception as exc:
            # No partial draft is ever shown: an unexpected error is a failed investigation.
            return FinalAnswer(
                status=InvestigationStatus.FAILED,
                summary="The investigation failed unexpectedly and produced no answer.",
                limitations=(f"internal error: {type(exc).__name__}",),
                as_of=request.as_of,
                usage=self._usage(meter, 0),
            )

    # Graph

    def _build(self) -> Any:
        graph = StateGraph(State)
        nodes: dict[str, Node] = {
            "authorize": self._authorize,
            "rewrite": self._rewrite,
            "plan": self._plan,
            "collect": self._collect,
            "assemble": self._assemble,
            "gate": self._gate,
            "repair": self._repair,
            "generate": self._generate,
            "verify": self._verify,
            "clarification": self._clarification,
            "abstain": self._abstain,
            "finalize": self._finalize,
        }
        for name, node in nodes.items():
            graph.add_node(name, self._traced(name, node))  # type: ignore[call-overload]

        def route(state: State) -> str:
            return state["next_node"]

        graph.add_edge(START, "authorize")
        graph.add_conditional_edges(
            "authorize", route, {"rewrite": "rewrite", "abstain": "abstain"}
        )
        graph.add_edge("rewrite", "plan")
        graph.add_conditional_edges(
            "plan",
            route,
            {"collect": "collect", "clarification": "clarification", "abstain": "abstain"},
        )
        graph.add_edge("collect", "assemble")
        graph.add_edge("assemble", "gate")
        graph.add_conditional_edges(
            "gate", route, {"generate": "generate", "repair": "repair", "abstain": "abstain"}
        )
        graph.add_edge("repair", "collect")
        graph.add_edge("generate", "verify")
        graph.add_conditional_edges("verify", route, {"finalize": "finalize", "abstain": "abstain"})
        graph.add_edge("clarification", "finalize")
        graph.add_edge("abstain", "finalize")
        graph.add_edge("finalize", END)
        return graph.compile()

    @staticmethod
    def _traced(name: str, node: Node) -> Node:
        async def run(state: State) -> dict[str, Any]:
            started = time.perf_counter()
            update = await node(state)
            detail: dict[str, JsonValue] = update.pop("_trace", {})
            step = TraceStep(
                node=name, elapsed_ms=int((time.perf_counter() - started) * 1000), detail=detail
            )
            update["trace"] = (*state.get("trace", ()), step)
            observer = state.get("on_step")
            if observer is not None:
                await observer(step)
            return update

        return run

    # Nodes

    async def _authorize(self, state: State) -> dict[str, Any]:
        request = state["request"]
        context = request.context
        if context is not None and self._deps.telemetry is None:
            return {
                "next_node": "abstain",
                "limitations": ("no telemetry provider is configured",),
                "_trace": {"authorized": False},
            }
        return {
            "next_node": "rewrite",
            "_trace": {
                "authorized": True,
                "scenario_run": context is not None,
                "data_mode": context.data_mode.value if context else None,
            },
        }

    async def _rewrite(self, state: State) -> dict[str, Any]:
        question = state["request"].question
        catalog = self._deps.catalog
        messages = (
            Message(role="system", content=prompts.REWRITE_SYSTEM),
            Message(role="user", content=prompts.rewrite_user(question, sorted(catalog))),
        )
        raw, source = await self._structured(
            state["meter"], messages, RewritePlan, REWRITE_OUTPUT_TOKENS
        )
        if raw is None:
            rewrite = fallback_rewrite(question, catalog)
        else:
            rewrite = normalise_rewrite(raw, question, catalog)
        return {
            "rewrite": rewrite,
            "_trace": {
                "source": source,
                "intent": rewrite.intent,
                "semantic_query": rewrite.semantic_query,
                "lexical_queries": list(rewrite.lexical_queries),
                "entities": list(rewrite.entities),
            },
        }

    async def _plan(self, state: State) -> dict[str, Any]:
        request = state["request"]
        plan = build_plan(
            state["rewrite"], request.question, request.context is not None, self._deps.catalog
        )
        trace: dict[str, JsonValue] = {
            "tools": [r.fingerprint for r in plan.tool_requests],
            "doc_queries": list(plan.doc_queries),
        }
        if plan.scope_missing:
            return {
                "plan": plan,
                "next_node": "clarification",
                "clarification": plan.scope_missing,
                "_trace": {**trace, "scope_missing": plan.scope_missing},
            }
        if plan.unsupported:
            return {
                "plan": plan,
                "next_node": "abstain",
                "summary": plan.unsupported,
                "_trace": {**trace, "unsupported": True},
            }
        return {
            "plan": plan,
            "next_node": "collect",
            "pending_tools": plan.tool_requests,
            "pending_doc_queries": plan.doc_queries if self._deps.searcher else (),
            "_trace": trace,
        }

    async def _collect(self, state: State) -> dict[str, Any]:
        request, meter = state["request"], state["meter"]
        attempted = set(state["attempted"])
        requests: list[ToolRequest] = []
        skipped = 0
        for tool_request in state.get("pending_tools", ()):
            # The same call on the same snapshot would return the same thing.
            if tool_request.fingerprint in attempted or not meter.take_tool():
                skipped += 1
                continue
            attempted.add(tool_request.fingerprint)
            requests.append(tool_request)

        queries = [
            q for q in state.get("pending_doc_queries", ()) if q not in state["tried_doc_queries"]
        ]
        searcher = self._deps.searcher
        run_search = bool(queries) and searcher is not None and meter.searches < MAX_SEARCH_CYCLES

        async def search() -> tuple[tuple[Evidence, ...], tuple[str, ...]]:
            assert searcher is not None
            meter.searches += 1
            # Encoding and reranking are CPU work: keep them off the event loop.
            return await asyncio.to_thread(
                document_evidence,
                searcher,
                self._deps.chunks,
                queries,
                DOCUMENTS_IN_PACK,
                request.as_of,
            )

        telemetry = self._deps.telemetry
        tool_calls = [
            run_tool(telemetry, self._deps.catalog, request, r) for r in requests if telemetry
        ]
        results = await asyncio.gather(*tool_calls)
        documents, warnings = await search() if run_search else ((), ())

        merged = {item.evidence_id: item for item in (*state["documents"], *documents)}
        return {
            "attempted": frozenset(attempted),
            "tried_doc_queries": state["tried_doc_queries"]
            | frozenset(queries if run_search else ()),
            "tool_results": (*state["tool_results"], *zip(requests, results, strict=True)),
            "documents": tuple(merged.values()),
            "warnings": tuple(dict.fromkeys((*state["warnings"], *warnings))),
            "pending_tools": (),
            "pending_doc_queries": (),
            "_trace": {
                "attempt": state["attempt"],
                "tools": [
                    {
                        "call": r.fingerprint,
                        "status": result.status.value,
                        "error": result.error_code,
                    }
                    for r, result in zip(requests, results, strict=True)
                ],
                "skipped_tools": skipped,
                "doc_queries": queries if run_search else [],
                "documents": len(documents),
            },
        }

    async def _assemble(self, state: State) -> dict[str, Any]:
        observations: dict[str, Evidence] = {}
        for _, result in state["tool_results"]:
            for item in result.evidence:
                observations.setdefault(item.evidence_id, item)
        ordered_docs = sorted(
            state["documents"],
            key=lambda d: -float(str((d.data or {}).get("rerank_score") or 0.0)),
        )
        evidence = (*observations.values(), *ordered_docs[:DOCUMENTS_IN_PACK])
        signals = derive_signals(evidence)
        cited = frozenset(i for signal in signals for i in signal.evidence_ids)
        pack = build_pack(evidence, cited)
        return {
            "evidence": evidence,
            "signals": signals,
            "pack": pack,
            "_trace": {
                "observations": len(observations),
                "documents": len(ordered_docs[:DOCUMENTS_IN_PACK]),
                "shown_to_model": len(pack),
                "signals": [signal.code for signal in signals],
            },
        }

    async def _gate(self, state: State) -> dict[str, Any]:
        meter, limits = state["meter"], self._deps.limits
        can_repair = state["attempt"] < limits.max_corrective_retries and not meter.expired()
        decision = quality_gate.evaluate(
            intent=state["rewrite"].intent,
            evidence=state["evidence"],
            signals=state["signals"],
            tool_results=state["tool_results"],
            attempted=state["attempted"],
            tried_doc_queries=state["tried_doc_queries"],
            can_repair=can_repair
            and (self._deps.searcher is not None or bool(state["tool_results"])),
            tool_budget_left=limits.max_tool_calls - meter.tool_calls,
            min_rerank_score=limits.min_rerank_score,
            fallback_doc_query=state["request"].question,
        )
        if decision.decision == "recoverable":
            next_node = "repair"
        elif decision.decision == "insufficient":
            next_node = "abstain"
        else:
            next_node = "generate"
        return {
            "gate": decision,
            "next_node": next_node,
            "limitations": decision.missing_evidence,
            "_trace": {
                "decision": decision.decision,
                "reason_codes": list(decision.reason_codes),
                "checks_passed": sum(c.passed for c in decision.checks),
                "checks": len(decision.checks),
                "missing_evidence": list(decision.missing_evidence),
            },
        }

    async def _repair(self, state: State) -> dict[str, Any]:
        decision = state["gate"]
        return {
            "attempt": state["attempt"] + 1,
            "pending_tools": decision.repair_tools,
            "pending_doc_queries": decision.repair_doc_queries,
            "_trace": {
                "attempt": state["attempt"] + 1,
                "because": list(decision.reason_codes),
                "tools": [r.fingerprint for r in decision.repair_tools],
                "doc_queries": list(decision.repair_doc_queries),
            },
        }

    async def _generate(self, state: State) -> dict[str, Any]:
        request, decision = state["request"], state["gate"]
        relevant, _ = quality_gate.relevant_documents(
            state["evidence"], self._deps.limits.min_rerank_score
        )
        keep = {item.evidence_id for item in relevant}
        pack = tuple(
            item
            for item in state["pack"]
            if item.kind != EvidenceKind.DOCUMENT or item.evidence_id in keep
        )
        alias_of = {item.evidence_id: item.alias for item in pack}
        context = request.context
        scope = "documentation only, no system observed"
        if context is not None:
            scope = (
                f"{context.data_mode.value} telemetry of the order backend, observed up to "
                f"{clock(context.visible_until_ms)} of the Scenario Run"
            )
        messages = (
            Message(role="system", content=prompts.GENERATE_SYSTEM),
            Message(
                role="user",
                content=prompts.generate_user(
                    request.question, scope, pack, state["signals"], alias_of, decision
                ),
            ),
        )
        draft, source = await self._structured(
            state["meter"], messages, AnswerDraft, self._deps.limits.llm_max_output_tokens
        )
        return {"draft": draft, "pack": pack, "_trace": {"source": source, "evidence": len(pack)}}

    async def _verify(self, state: State) -> dict[str, Any]:
        decision, draft = state["gate"], state.get("draft")
        by_id = {item.evidence_id: item for item in state["evidence"]}
        claims: tuple[Claim, ...] = ()
        removed: tuple[RemovedClaim, ...] = ()
        summary: str | None = None
        generation: Generation = "none"
        if draft is not None:
            claims, removed, summary = verify_draft(
                draft,
                state["rewrite"].intent,
                decision,
                {item.alias: by_id[item.evidence_id] for item in state["pack"]},
                {item.evidence_id: item.text for item in state["pack"]},
                state["signals"],
            )
            generation = "llm"
        supported = [c for c in claims if c.evidence_ids]
        if not supported:
            # Nothing a model wrote survived. Fall back to what the code itself can state.
            claims = claims_from_signals(state["signals"])
            generation = "deterministic" if claims else "none"
            summary = None
        has_documents = any(item.kind is EvidenceKind.DOCUMENT for item in state["evidence"])
        if not claims and not has_documents:
            return {
                "next_node": "abstain",
                "removed": removed,
                "_trace": {"kept": 0, "removed": len(removed)},
            }
        if not claims:
            summary = (
                "No verified statement could be written. The most relevant passages found "
                "are attached."
            )
        status = (
            InvestigationStatus.ANSWERED
            if decision.decision == "sufficient" and claims
            else InvestigationStatus.PARTIAL
        )
        return {
            "next_node": "finalize",
            "claims": claims,
            "removed": removed,
            "summary": summary or summary_from_claims(claims),
            "generation": generation,
            "status": status,
            "_trace": {
                "kept": len(claims),
                "removed": len(removed),
                "generation": generation,
                "summary_rewritten": summary is None,
            },
        }

    async def _clarification(self, state: State) -> dict[str, Any]:
        return {
            "status": InvestigationStatus.NEEDS_CLARIFICATION,
            "summary": "More information is needed before this can be investigated.",
            "claims": (),
        }

    async def _abstain(self, state: State) -> dict[str, Any]:
        summary = state.get("summary") or ("There is not enough evidence to answer this question.")
        return {
            "status": InvestigationStatus.INSUFFICIENT_EVIDENCE,
            "summary": summary,
            "claims": (),
            "generation": "none",
        }

    async def _finalize(self, state: State) -> dict[str, Any]:
        request, meter = state["request"], state["meter"]
        claims = state.get("claims", ())
        cited = {i for claim in claims for i in claim.evidence_ids}
        shown = {item.evidence_id for item in state.get("pack", ())}
        evidence = tuple(
            item for item in state.get("evidence", ()) if item.evidence_id in cited | shown
        )
        limitations = list(state.get("limitations", ()))
        limitations += [f"document search was degraded: {w}" for w in state.get("warnings", ())]
        if meter.expired():
            limitations.append("the time budget of the investigation ran out")
        rewrite = state.get("rewrite")
        generation: Generation = state.get("generation", "none")
        answer = FinalAnswer(
            status=state["status"],
            summary=state["summary"],
            claims=claims,
            limitations=tuple(dict.fromkeys(limitations)),
            evidence=evidence,
            clarification_question=state.get("clarification"),
            generation=generation,
            model_id=self._deps.llm.model_id if generation == "llm" else None,
            data_mode=request.context.data_mode if request.context else None,
            as_of=request.as_of,
            intent=rewrite.intent if rewrite else None,
            gate=state.get("gate"),
            removed_claims=state.get("removed", ()),
            usage=self._usage(meter, state.get("attempt", 0)),
            trace=(*state["trace"], TraceStep(node="finalize", elapsed_ms=0)),
        )
        return {"answer": answer}

    # Helpers

    @staticmethod
    def _usage(meter: _Meter, attempts: int) -> Usage:
        return Usage(
            llm_calls=meter.llm_calls,
            tool_calls=meter.tool_calls,
            searches=meter.searches,
            corrective_attempts=attempts,
            input_tokens=meter.input_tokens,
            output_tokens=meter.output_tokens,
            elapsed_ms=int((time.monotonic() - meter.started) * 1000),
        )

    async def _structured[T: BaseModel](
        self, meter: _Meter, messages: tuple[Message, ...], schema: type[T], max_output: int
    ) -> tuple[T | None, str]:
        """One call, plus one repair if the output is not a valid object of the schema."""
        limits = self._deps.limits
        source = "llm"
        for _ in range(2):
            if not meter.take_llm():
                return None, "budget_exhausted"
            budget = Budget(
                max_input_tokens=limits.llm_context_tokens,
                max_output_tokens=max_output,
                timeout_seconds=max(
                    1.0, min(limits.llm_timeout_seconds, meter.remaining_seconds())
                ),
            )
            try:
                result = await self._deps.llm.generate_structured(messages, schema, budget)
            except LLMUnavailableError:
                meter.llm_calls -= 1  # nothing was spent
                return None, "llm_unavailable"
            except LLMOutputError as exc:
                messages = (*messages, Message(role="user", content=prompts.repair_user(str(exc))))
                source = "llm_repaired"
                continue
            meter.input_tokens += result.input_tokens
            meter.output_tokens += result.output_tokens
            return result.output, source
        return None, "invalid_output"


__all__ = ["AgentDeps", "AgentLimits", "Investigator"]
