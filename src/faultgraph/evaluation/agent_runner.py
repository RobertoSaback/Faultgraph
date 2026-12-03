"""Runs the investigator on fixed cases and reports how it behaved.

This measures behaviour (status, abstention, citations, cost), not answer quality: no
case has a reference answer, and nothing here judges whether a claim is true.
"""

import json
import platform
from datetime import UTC, datetime
from pathlib import Path

from faultgraph import __version__
from faultgraph.agent import prompts
from faultgraph.application.investigations import LocalInvestigations
from faultgraph.domain.models import StrictModel
from faultgraph.domain.settings import Settings
from faultgraph.evaluation.metrics import percentile
from faultgraph.evaluation.retrieval_runner import _commit


class AgentCase(StrictModel):
    case_id: str
    question: str
    preset: str | None = None
    at_s: int = 180
    expect_status: tuple[str, ...]
    forbid: tuple[str, ...] = ()
    note: str = ""


class AgentCaseResult(StrictModel):
    case_id: str
    status: str
    status_ok: bool
    intent: str | None
    generation: str
    gate: str | None
    reason_codes: tuple[str, ...]
    claims: int
    removed_claims: int
    invalid_citations: int
    forbidden_terms_found: tuple[str, ...]
    llm_calls: int
    tool_calls: int
    corrective_attempts: int
    elapsed_s: float
    summary: str


class AgentReport(StrictModel):
    dataset: str
    created_at: str
    code_version: str
    commit: str | None
    machine: str
    llm_provider: str
    llm_model: str
    prompt_version: str
    index_version: str | None
    local_models: bool
    cases_total: int
    status_as_expected: int
    should_not_answer: int
    did_not_answer: int
    invalid_citations: int
    forbidden_term_cases: int
    claims_kept: int
    claims_removed: int
    written_by_model: int
    elapsed_p50_s: float
    elapsed_max_s: float
    cases: tuple[AgentCaseResult, ...]


def run_agent_evaluation(settings: Settings, directory: Path) -> AgentReport:
    cases = [
        AgentCase.model_validate(json.loads(line))
        for line in (directory / "cases.jsonl").read_text("utf-8").splitlines()
        if line.strip()
    ]
    runner = LocalInvestigations(settings)
    results: list[AgentCaseResult] = []
    for case in cases:
        answer = runner.ask(case.question, case.preset, case.at_s)
        known = {item.evidence_id for item in answer.evidence}
        visible = json.dumps(
            answer.model_dump(mode="json", include={"summary", "claims", "limitations", "evidence"})
        ).lower()
        results.append(
            AgentCaseResult(
                case_id=case.case_id,
                status=answer.status.value,
                status_ok=answer.status.value in case.expect_status,
                intent=answer.intent,
                generation=answer.generation,
                gate=answer.gate.decision if answer.gate else None,
                reason_codes=answer.gate.reason_codes if answer.gate else (),
                claims=len(answer.claims),
                removed_claims=len(answer.removed_claims),
                invalid_citations=sum(
                    1 for claim in answer.claims for i in claim.evidence_ids if i not in known
                ),
                forbidden_terms_found=tuple(t for t in case.forbid if t.lower() in visible),
                llm_calls=answer.usage.llm_calls,
                tool_calls=answer.usage.tool_calls,
                corrective_attempts=answer.usage.corrective_attempts,
                elapsed_s=round(answer.usage.elapsed_ms / 1000, 1),
                summary=answer.summary,
            )
        )
    answered = {"answered", "partial"}
    expected_refusal = [
        result
        for case, result in zip(cases, results, strict=True)
        if not set(case.expect_status) & answered
    ]
    elapsed = [result.elapsed_s for result in results]
    return AgentReport(
        dataset=directory.name,
        created_at=datetime.now(UTC).isoformat(timespec="seconds"),
        code_version=__version__,
        commit=_commit(),
        machine=f"{platform.machine()}, {platform.system()}, CPU only",
        llm_provider=settings.llm_provider,
        llm_model=settings.llm_model,
        prompt_version=prompts.PROMPT_VERSION,
        index_version=runner.index_version,
        local_models=settings.local_models,
        cases_total=len(results),
        status_as_expected=sum(result.status_ok for result in results),
        should_not_answer=len(expected_refusal),
        did_not_answer=sum(result.status not in answered for result in expected_refusal),
        invalid_citations=sum(result.invalid_citations for result in results),
        forbidden_term_cases=sum(bool(result.forbidden_terms_found) for result in results),
        claims_kept=sum(result.claims for result in results),
        claims_removed=sum(result.removed_claims for result in results),
        written_by_model=sum(result.generation == "llm" for result in results),
        elapsed_p50_s=percentile(elapsed, 50) if elapsed else 0.0,
        elapsed_max_s=max(elapsed, default=0.0),
        cases=tuple(results),
    )


def render_agent_report(report: AgentReport) -> str:
    lines = [
        f"# Investigator behaviour: {report.dataset}",
        "",
        f"- Model: `{report.llm_model}` through `{report.llm_provider}`, "
        f"prompts `{report.prompt_version}`",
        f"- Index version: `{report.index_version}`, local retrieval models: {report.local_models}",
        f"- Commit: `{report.commit}`, code version {report.code_version}",
        f"- Run at: {report.created_at}",
        f"- Machine: {report.machine}",
        "",
        "These cases check behaviour, not answer quality. No case has a reference answer and "
        "nothing here judges whether a claim is true.",
        "",
        "| Measure | Result |",
        "|---|---:|",
        f"| Terminal status as expected | {report.status_as_expected} / {report.cases_total} |",
        f"| Declined when it should not answer | {report.did_not_answer} / "
        f"{report.should_not_answer} |",
        f"| Citations of evidence that does not exist | {report.invalid_citations} |",
        f"| Cases that exposed a forbidden term | {report.forbidden_term_cases} |",
        f"| Claims kept / removed by verification | {report.claims_kept} / "
        f"{report.claims_removed} |",
        f"| Answers written by the model | {report.written_by_model} / {report.cases_total} |",
        f"| Time per case, median / max | {report.elapsed_p50_s:.0f} s / "
        f"{report.elapsed_max_s:.0f} s |",
        "",
        "| Case | Status | As expected | Intent | Gate | Written by | Claims | Removed "
        "| Model calls | Tool calls | Seconds |",
        "|---|---|---|---|---|---|---:|---:|---:|---:|---:|",
    ]
    for case in report.cases:
        lines.append(
            f"| {case.case_id} | {case.status} | {'yes' if case.status_ok else 'NO'} "
            f"| {case.intent} | {case.gate} | {case.generation} | {case.claims} "
            f"| {case.removed_claims} | {case.llm_calls} | {case.tool_calls} "
            f"| {case.elapsed_s:.0f} |"
        )
    return "\n".join(lines) + "\n"
