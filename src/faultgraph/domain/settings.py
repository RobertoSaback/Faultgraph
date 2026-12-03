from pathlib import Path
from typing import Self

from pydantic import Field, model_validator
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

    max_investigations_per_session_per_day: int = Field(default=5, ge=0)
    max_investigations_global_per_day: int = Field(default=20, ge=0)
    max_concurrent_investigations: int = Field(default=2, ge=1)
    max_investigation_seconds: int = Field(default=90, ge=1)
    max_corrective_retries: int = Field(default=2, ge=0)
    max_tool_calls: int = Field(default=6, ge=0)

    @model_validator(mode="after")
    def _reject_unsafe_combinations(self) -> Self:
        if self.profile is Profile.PUBLIC_DEMO:
            if self.aws_enabled:
                raise ValueError("the public-demo profile cannot enable AWS telemetry")
            if self.data_mode is DataMode.REAL:
                raise ValueError("the public-demo profile cannot serve real telemetry")
        if self.data_mode is DataMode.REAL and not self.aws_enabled:
            raise ValueError("real telemetry requires aws_enabled")
        return self
