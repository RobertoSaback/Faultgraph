import pytest
from pydantic import ValidationError

from faultgraph.domain.enums import DataMode, Profile
from faultgraph.domain.settings import Settings


def _settings(**values: object) -> Settings:
    return Settings(_env_file=None, **values)  # type: ignore[arg-type]


def test_defaults_are_local_and_simulated() -> None:
    settings = _settings()
    assert settings.profile is Profile.LOCAL
    assert settings.data_mode is DataMode.SIMULATED
    assert settings.aws_enabled is False


def test_public_demo_cannot_enable_aws() -> None:
    with pytest.raises(ValidationError, match="cannot enable AWS"):
        _settings(profile=Profile.PUBLIC_DEMO, aws_enabled=True)


def test_public_demo_cannot_serve_real_telemetry() -> None:
    with pytest.raises(ValidationError):
        _settings(profile=Profile.PUBLIC_DEMO, data_mode=DataMode.REAL)


def test_real_telemetry_requires_aws() -> None:
    with pytest.raises(ValidationError, match="requires aws_enabled"):
        _settings(profile=Profile.AWS_DEMO, data_mode=DataMode.REAL)


def test_environment_variables_use_the_faultgraph_prefix(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FAULTGRAPH_MAX_TOOL_CALLS", "3")
    assert _settings().max_tool_calls == 3
