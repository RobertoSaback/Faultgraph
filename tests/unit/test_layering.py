"""The pure packages must stay free of framework and cross-layer imports."""

import ast
from pathlib import Path

import pytest

import faultgraph

ROOT = Path(faultgraph.__file__).parent

FORBIDDEN = {
    "domain": {"fastapi", "langgraph", "uvicorn", "sqlite3", "boto3", "httpx"},
    "retrieval": {"fastapi", "langgraph", "uvicorn"},
    "scenarios": {"fastapi", "langgraph", "uvicorn", "boto3", "sqlite3"},
    "ingestion": {"fastapi", "langgraph", "uvicorn", "boto3"},
    "application": {"fastapi", "langgraph", "uvicorn"},
    "agent": {"fastapi", "uvicorn", "sqlite3", "boto3", "httpx"},
    "lab": {"fastapi", "langgraph", "uvicorn", "sqlite3"},
}
ALLOWED_INTERNAL = {
    "domain": {"domain"},
    "retrieval": {"domain", "retrieval"},
    "scenarios": {"domain", "scenarios"},
    "ingestion": {"domain", "ingestion", "retrieval"},
    "application": {
        "domain",
        "scenarios",
        "storage",
        "application",
        "providers",
        "agent",
        "ingestion",
        "wiring",
    },
    # No `scenarios` and no `storage`: the Answer Key is out of the investigator's reach.
    "agent": {"domain", "agent", "retrieval", "providers"},
    # The lab tools read AWS and write a Replay. They touch no session, run or answer.
    "lab": {"domain", "scenarios", "lab"},
}


def _imports(path: Path) -> set[str]:
    names: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text("utf-8"))):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            names.add(node.module)
    return names


@pytest.mark.parametrize("package", sorted(FORBIDDEN))
def test_package_respects_its_layer(package: str) -> None:
    files = sorted((ROOT / package).rglob("*.py"))
    assert files, f"no source files found for {package}"
    for path in files:
        for name in _imports(path):
            parts = name.split(".")
            assert parts[0] not in FORBIDDEN[package], f"{path.name} imports {name}"
            if parts[0] == "faultgraph" and len(parts) > 1:
                assert parts[1] in ALLOWED_INTERNAL[package], f"{path.name} imports {name}"
