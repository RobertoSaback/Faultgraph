from pathlib import Path

import yaml
from pydantic import Field, ValidationError

from faultgraph.domain.errors import ConfigurationError
from faultgraph.domain.models import StrictModel
from faultgraph.scenarios.config import Deployment, ScenarioConfig, TelemetryGaps


class Preset(StrictModel):
    """A versioned scenario from the catalogue.

    Only `preset_id`, `version`, `title` and `description` are public. The rest decides
    what happens in the Scenario Run and stays private.
    """

    preset_id: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{1,40}$")
    version: int = Field(ge=1)
    title: str
    description: str
    config: ScenarioConfig
    deployments: tuple[Deployment, ...] = ()
    gaps: TelemetryGaps = TelemetryGaps()


def load_presets(directory: Path) -> dict[str, Preset]:
    presets: dict[str, Preset] = {}
    try:
        files = sorted(directory.glob("*.yaml"))
        for path in files:
            preset = Preset.model_validate(yaml.safe_load(path.read_text("utf-8")))
            if preset.preset_id in presets:
                raise ConfigurationError(f"duplicate preset id {preset.preset_id}")
            presets[preset.preset_id] = preset
    except (OSError, yaml.YAMLError, ValidationError) as exc:
        raise ConfigurationError(f"invalid preset in {directory}: {exc}") from exc
    return presets
