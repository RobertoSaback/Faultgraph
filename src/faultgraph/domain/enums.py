from enum import StrEnum


class Profile(StrEnum):
    """Where and how FaultGraph is deployed."""

    LOCAL = "local"
    PUBLIC_DEMO = "public-demo"
    AWS_DEMO = "aws-demo"
    CLOUD = "cloud"


class DataMode(StrEnum):
    """Origin of an Observation. Independent of the Profile."""

    SIMULATED = "simulated"
    REPLAY = "replay"
    REAL = "real"


class EvidenceKind(StrEnum):
    DOCUMENT = "document"
    METRIC = "metric"
    LOG = "log"
    EVENT = "event"
    RESOURCE_CONFIG = "resource_config"


class EvidenceOrigin(StrEnum):
    """Data Mode of an Observation, or `document` for a document excerpt."""

    SIMULATED = "simulated"
    REPLAY = "replay"
    REAL = "real"
    DOCUMENT = "document"


class ToolStatus(StrEnum):
    OK = "ok"
    PARTIAL = "partial"
    EMPTY = "empty"
    ERROR = "error"
    DENIED = "denied"


class ClaimKind(StrEnum):
    FINDING = "finding"
    HYPOTHESIS = "hypothesis"
    RECOMMENDATION = "recommendation"


class InvestigationStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    ANSWERED = "answered"
    PARTIAL = "partial"
    INSUFFICIENT_EVIDENCE = "insufficient_evidence"
    NEEDS_CLARIFICATION = "needs_clarification"
    FAILED = "failed"
    CANCELLED = "cancelled"

    @property
    def is_terminal(self) -> bool:
        return self not in (InvestigationStatus.QUEUED, InvestigationStatus.RUNNING)


class ScenarioRunStatus(StrEnum):
    CREATED = "created"
    RUNNING = "running"
    PAUSED = "paused"
    FINISHED = "finished"
    CANCELLED = "cancelled"
