class FaultGraphError(Exception):
    """Base class for every error raised by FaultGraph."""


class ConfigurationError(FaultGraphError):
    """Settings are missing, inconsistent or unsafe for the active Profile."""


class MigrationError(FaultGraphError):
    """The database schema could not be brought to the expected version."""


class SourceError(FaultGraphError):
    """A corpus source is not allowed, not readable or not valid."""


class BundleError(FaultGraphError):
    """An index bundle is missing, incomplete or fails its integrity checks."""


class LLMUnavailableError(FaultGraphError):
    """No language model can be reached, or none is configured."""


class LLMOutputError(FaultGraphError):
    """The language model answered, but not with a valid object of the schema."""


class NotFoundError(FaultGraphError):
    """The resource does not exist, or does not belong to the caller's session."""


class ConflictError(FaultGraphError):
    """The request was based on a stale revision or an invalid state."""


class SaturatedError(FaultGraphError):
    """The system is at capacity. The same request may succeed shortly."""


class QuotaExceededError(FaultGraphError):
    """A session or global limit was reached."""
