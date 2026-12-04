from datetime import datetime
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, JsonValue

from faultgraph.domain.enums import ClaimKind, DataMode, InvestigationStatus
from faultgraph.domain.models import Claim, Evidence, StrictModel
from faultgraph.providers.telemetry import ObservationContext

Intent = Literal["knowledge", "live_status", "incident", "comparison", "cost", "unsupported"]
ToolName = Literal[
    "list_resources", "get_metrics", "get_recent_logs", "get_queue_status", "get_deployments"
]
GateOutcome = Literal["sufficient", "recoverable", "needs_clarification", "partial", "insufficient"]


class LLMOutput(BaseModel):
    """Base for objects a model writes. Lenient on extras; code normalises the rest."""

    model_config = ConfigDict(extra="ignore", frozen=True)


# Requests


class ResourceInfo(StrictModel):
    resource_id: str
    service: str
    metrics: tuple[str, ...] = ()


class InvestigationRequest(StrictModel):
    """One question, with the scope the server authorised for it."""

    question: str = Field(min_length=1, max_length=1000)
    as_of: AwareDatetime
    context: ObservationContext | None = None
    window_seconds: int = Field(default=900, ge=10, le=3600)


# Rewrite and plan


class RewritePlan(LLMOutput):
    standalone_query: str
    intent: Intent
    semantic_query: str
    lexical_queries: list[str]
    entities: list[str]
    subquestions: list[str]
    clarification_needed: bool = False


class ToolRequest(StrictModel):
    tool: ToolName
    resource_id: str | None = None
    metrics: tuple[str, ...] = ()

    @property
    def fingerprint(self) -> str:
        return f"{self.tool}:{self.resource_id}:{','.join(sorted(self.metrics))}"


class InvestigationPlan(StrictModel):
    tool_requests: tuple[ToolRequest, ...] = ()
    doc_queries: tuple[str, ...] = ()
    scope_missing: str | None = None
    unsupported: str | None = None


# Evidence handed to the model


class Signal(StrictModel):
    """A fact computed by code from Observations, with the Evidence it rests on."""

    code: str
    text: str
    evidence_ids: tuple[str, ...]
    is_failure: bool = False


class PackItem(StrictModel):
    """One Evidence as the model sees it: a short alias and a compact rendering."""

    alias: str
    evidence_id: str
    kind: str
    text: str


# Gate


class GateCheck(StrictModel):
    name: str
    passed: bool
    detail: str = ""


class GateDecision(StrictModel):
    decision: GateOutcome
    checks: tuple[GateCheck, ...] = ()
    reason_codes: tuple[str, ...] = ()
    missing_evidence: tuple[str, ...] = ()
    prohibited_claims: tuple[str, ...] = ()
    repair_tools: tuple[ToolRequest, ...] = ()
    repair_doc_queries: tuple[str, ...] = ()


# Answer


class DraftClaim(LLMOutput):
    kind: Literal["finding", "hypothesis", "recommendation"]
    text: str
    evidence_ids: list[str]


class AnswerDraft(LLMOutput):
    summary: str
    claims: list[DraftClaim]


class RemovedClaim(StrictModel):
    text: str
    reason: str


class TraceStep(StrictModel):
    """What a node decided. A record of decisions, not of model reasoning."""

    node: str
    elapsed_ms: int = Field(ge=0)
    detail: dict[str, JsonValue] = Field(default_factory=dict)


class Usage(StrictModel):
    llm_calls: int = 0
    tool_calls: int = 0
    searches: int = 0
    corrective_attempts: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    elapsed_ms: int = 0


class Answer(StrictModel):
    """What an Investigation concluded, without the record of how it got there."""

    status: InvestigationStatus
    summary: str
    claims: tuple[Claim, ...] = ()
    limitations: tuple[str, ...] = ()
    evidence: tuple[Evidence, ...] = ()
    clarification_question: str | None = None
    generation: Literal["llm", "deterministic", "none"] = "none"
    model_id: str | None = None
    data_mode: DataMode | None = None
    as_of: datetime
    intent: Intent | None = None
    gate: GateDecision | None = None
    removed_claims: tuple[RemovedClaim, ...] = ()
    usage: Usage = Usage()


class FinalAnswer(Answer):
    trace: tuple[TraceStep, ...] = ()


__all__ = [
    "Answer",
    "AnswerDraft",
    "Claim",
    "ClaimKind",
    "DraftClaim",
    "FinalAnswer",
    "GateCheck",
    "GateDecision",
    "Intent",
    "InvestigationPlan",
    "InvestigationRequest",
    "PackItem",
    "RemovedClaim",
    "ResourceInfo",
    "RewritePlan",
    "Signal",
    "ToolRequest",
    "TraceStep",
    "Usage",
]
