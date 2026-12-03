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
