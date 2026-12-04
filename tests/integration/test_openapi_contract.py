import json
from pathlib import Path

from faultgraph.api.main import create_app
from faultgraph.domain.settings import Settings

COMMITTED = Path(__file__).resolve().parents[2] / "apps" / "web" / "lib" / "openapi.json"


def test_the_frontend_types_come_from_the_current_api() -> None:
    """The frontend's types are generated from this file. Run `make api-types` after a change."""
    current = create_app(Settings(_env_file=None)).openapi()
    assert json.loads(COMMITTED.read_text()) == json.loads(json.dumps(current))
