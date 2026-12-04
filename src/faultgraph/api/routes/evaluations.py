"""Serves evaluation results that were computed beforehand and committed.

Nothing here runs an evaluation. A visitor sees the same files a reader of the
repository sees under `evals/results`.
"""

import json
import logging
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel, ValidationError

from faultgraph.evaluation.agent_runner import AgentCaseResult, AgentReport
from faultgraph.evaluation.retrieval_runner import CaseResult, EvaluationReport

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/evaluations", tags=["evaluations"])


Role = Literal["holdout", "development", "security"]


def _role(name: str) -> Role:
    if "holdout" in name:
        return "holdout"
    return "security" if "security" in name else "development"


class RunSummary(BaseModel):
    name: str
    kind: Literal["retrieval", "investigations"]
    role: Role
    created_at: str
    commit: str | None


class RunsResponse(BaseModel):
    runs: tuple[RunSummary, ...]


class RunDetail(BaseModel):
    name: str
    kind: Literal["retrieval", "investigations"]
    role: Role
    retrieval: EvaluationReport | None = None
    investigations: AgentReport | None = None


def _load(directory: Path) -> RunDetail | None:
    try:
        manifest = json.loads((directory / "manifest.json").read_text("utf-8"))
        summary = json.loads((directory / "summary.json").read_text("utf-8"))
        lines = (directory / "per_case.jsonl").read_text("utf-8").splitlines()
        role = _role(directory.name)
        if manifest["kind"] == "retrieval":
            cases = tuple(CaseResult.model_validate_json(line) for line in lines)
            return RunDetail(
                name=directory.name,
                kind="retrieval",
                role=role,
                retrieval=EvaluationReport.model_validate({**summary, "cases": cases}),
            )
        agent_cases = tuple(AgentCaseResult.model_validate_json(line) for line in lines)
        return RunDetail(
            name=directory.name,
            kind="investigations",
            role=role,
            investigations=AgentReport.model_validate({**summary, "cases": agent_cases}),
        )
    except (OSError, KeyError, ValueError, ValidationError) as exc:
        logger.warning("evaluation results in %s cannot be read: %s", directory, exc)
        return None


def _runs(request: Request) -> list[RunDetail]:
    root: Path = request.app.state.settings.evals_dir
    if not root.is_dir():
        return []
    loaded = (_load(path) for path in sorted(root.iterdir()) if path.is_dir())
    order = ("holdout", "development", "security")
    # Retrieval before the investigator, and the holdout before the set it was tuned on.
    return sorted(
        (run for run in loaded if run is not None),
        key=lambda run: (run.kind != "retrieval", order.index(run.role)),
    )


@router.get("")
def list_runs(request: Request) -> RunsResponse:
    summaries = []
    for run in _runs(request):
        report = run.retrieval or run.investigations
        assert report is not None
        summaries.append(
            RunSummary(
                name=run.name,
                kind=run.kind,
                role=run.role,
                created_at=report.created_at,
                commit=report.commit,
            )
        )
    return RunsResponse(runs=tuple(summaries))


@router.get("/{name}")
def get_run(request: Request, name: str) -> RunDetail:
    for run in _runs(request):
        if run.name == name:
            return run
    raise HTTPException(status.HTTP_404_NOT_FOUND, "unknown evaluation run")
