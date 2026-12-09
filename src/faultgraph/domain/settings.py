from pathlib import Path
from typing import Literal, Self

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from faultgraph.domain.enums import DataMode, Profile


class Settings(BaseSettings):
    """Runtime configuration, read from `FAULTGRAPH_*` environment variables."""

    model_config = SettingsConfigDict(
        env_prefix="FAULTGRAPH_", env_file=".env", extra="ignore", frozen=True
    )

    profile: Profile = Profile.LOCAL
    data_mode: DataMode = DataMode.SIMULATED
    aws_enabled: bool = False

    db_path: Path = Path("var/faultgraph.sqlite3")
    index_root: Path = Path("var/indexes")
    sources_file: Path = Path("data/sources.yaml")
    presets_dir: Path = Path("data/scenarios/presets")
    replays_dir: Path = Path("data/replays")
    # Precomputed evaluation results, served read-only.
    evals_dir: Path = Path("evals/results")

    # Local models need the optional `models` extra. Off by default so tests and CI stay light.
    local_models: bool = False
    embedding_model: str = "BAAI/bge-small-en-v1.5"
    embedding_revision: str = "5c38ec7c405ec4b44b94cc5a9bb96e735b38267a"
    rerank_model: str = "cross-encoder/ms-marco-MiniLM-L6-v2"
    rerank_revision: str = "233902d25c440f23af6f7d6e94d2946bac0bee0a"

    session_ttl_seconds: int = Field(default=3600, ge=60)
    max_scenario_runs_per_session_per_day: int = Field(default=10, ge=0)
    max_investigations_per_session_per_day: int = Field(default=5, ge=0)
    max_investigations_global_per_day: int = Field(default=20, ge=0)
    max_concurrent_investigations: int = Field(default=2, ge=1)
    max_queued_investigations: int = Field(default=10, ge=1)
    lease_seconds: int = Field(default=30, ge=2)

    # Admission control. The daily limits are durable (SQLite) and cover the whole
    # deployment; the per-client and in-flight limits are in memory, per API process.
    max_sessions_global_per_day: int = Field(default=5000, ge=1)
    max_scenario_runs_global_per_day: int = Field(default=500, ge=1)
    max_sessions_per_client_per_hour: int = Field(default=30, ge=1)
    max_scenario_runs_per_client_per_hour: int = Field(default=30, ge=1)
    max_searches_per_client_per_minute: int = Field(default=20, ge=1)
    max_searches_in_flight: int = Field(default=4, ge=1)
    max_event_streams: int = Field(default=50, ge=1)
    # How many reverse proxies stand between visitors and the API. With 1, the client is
    # the last address in X-Forwarded-For, the one the proxy itself appended. With 0 the
    # header is ignored, since anyone can send it.
    trusted_proxy_hops: int = Field(default=0, ge=0, le=3)
    # Data of an expired session is deleted this long after it expired.
    expired_session_retention_seconds: int = Field(default=3600, ge=0)
    # Origins allowed to send state-changing requests, besides the API's own host.
    allowed_origins: tuple[str, ...] = ("http://127.0.0.1:3000", "http://localhost:3000")
    max_investigation_seconds: int = Field(default=300, ge=1)
    max_llm_calls: int = Field(default=8, ge=0)

    # Language model. "none" keeps every deterministic part of the investigator working.
    llm_provider: Literal["none", "ollama", "anthropic"] = "none"
    # Needed by the `anthropic` provider only. Never logged and never returned by the API.
    anthropic_api_key: SecretStr | None = None
    llm_model: str = "qwen3:4b"
    ollama_base_url: str = "http://127.0.0.1:11434"
    llm_timeout_seconds: float = Field(default=180, gt=0)
    llm_context_tokens: int = Field(default=8192, ge=1024)
    llm_max_output_tokens: int = Field(default=700, ge=64)
    # Raw cross-encoder score from which a passage counts as relevant. Chosen on
    # retrieval-dev-v1 as the highest value that refuses at most 5% of answerable queries.
    min_rerank_score: float = -3.0
    max_corrective_retries: int = Field(default=2, ge=0)
    max_tool_calls: int = Field(default=6, ge=0)

    @model_validator(mode="after")
    def _reject_unsafe_combinations(self) -> Self:
        if self.profile is Profile.PUBLIC_DEMO:
            if self.aws_enabled:
                raise ValueError("the public-demo profile cannot enable AWS telemetry")
            if self.data_mode is DataMode.REAL:
                raise ValueError("the public-demo profile cannot serve real telemetry")
            if not self.allowed_origins or any(
                not origin.startswith("https://") for origin in self.allowed_origins
            ):
                raise ValueError(
                    "the public-demo profile needs allowed_origins, and every one must be https"
                )
        key = self.anthropic_api_key
        if self.llm_provider == "anthropic" and not (key and key.get_secret_value()):
            raise ValueError("the anthropic provider needs anthropic_api_key")
        if self.data_mode is DataMode.REAL and not self.aws_enabled:
            raise ValueError("real telemetry requires aws_enabled")
        return self
