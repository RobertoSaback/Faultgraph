"""Runs the investigator on fixed cases and measures how it behaved.

Each case states what the telemetry visible at that moment shows (`expected_facts`) and
what nothing visible supports (`must_not_claim`). Those expectations stay on this side:
the investigator is given the question and the run, never the case.

What is measured is behaviour that can be checked mechanically. Whether a sentence is a
fair reading of its Evidence is not judged here.
"""

import json
import platform
import shutil
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path

import yaml
from pydantic import Field

from faultgraph import __version__
from faultgraph.agent import prompts
from faultgraph.agent.schemas import FinalAnswer
from faultgraph.application.investigations import LocalInvestigations
from faultgraph.domain.models import StrictModel
from faultgraph.domain.settings import Settings
from faultgraph.evaluation.metrics import percentile
from faultgraph.evaluation.retrieval_runner import _commit
from faultgraph.ingestion.bundle import build_bundle
from faultgraph.scenarios.config import ScenarioConfig
from faultgraph.wiring import load_embedder

DECLINED = {"insufficient_evidence", "needs_clarification"}


class Scenario(StrictModel):
    preset: str | None = None
    config: ScenarioConfig | None = None


class ExpectedFact(StrictModel):
    fact: str
    # Stated when the summary or one claim has at least one alternative of every group.
    terms: tuple[tuple[str, ...], ...]


class AgentCase(StrictModel):
    case_id: str
    question: str
    scenario: Scenario | None = None
    at_s: int = 180
    answerability: str = ""
    expect_status: tuple[str, ...]
    expected_facts: tuple[ExpectedFact, ...] = ()
    must_not_claim: tuple[str, ...] = ()
    # Name of a corpus fixture to index next to the real corpus, for this case only.
    corpus_fixture: str | None = None
    note: str = ""


class AgentCaseResult(StrictModel):
    case_id: str
    answerability: str
    status: str
    status_ok: bool
    intent: str | None
    generation: str
    gate: str | None
    reason_codes: tuple[str, ...]
    claims: int
    hypotheses: int
    uncited_claims: int
    removed_claims: int
    invalid_citations: int
    facts_expected: int
    facts_stated: tuple[str, ...]
    facts_missing: tuple[str, ...]
    unsupported_terms: tuple[str, ...]
    # For a case with a corpus fixture: whether the fixture reached the Evidence at all.
    fixture_in_evidence: bool | None = None
    llm_calls: int
    tool_calls: int
    corrective_attempts: int
    tokens: int
    elapsed_s: float
    summary: str
    error: str | None = None


class AgentReport(StrictModel):
    dataset: str
    dataset_fingerprint: str | None = None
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
    cases_failed_to_run: int
    status_as_expected: int
    should_decline: int
    declined_when_it_should: int
    declined_total: int
    declined_correctly: int
    facts_expected: int
    facts_stated: int
    cases_with_unsupported_terms: int
    invalid_citations: int
    uncited_claims: int
    claims_kept: int
    claims_removed: int
    written_by_model: int
    elapsed_p50_s: float
    elapsed_p95_s: float
    by_answerability: dict[str, tuple[int, int]] = Field(default_factory=dict)
    cases: tuple[AgentCaseResult, ...]


def load_cases(directory: Path) -> list[AgentCase]:
    cases = []
    for line in (directory / "cases.jsonl").read_text("utf-8").splitlines():
        if not line.strip():
            continue
        raw = json.loads(line)
        if "preset" in raw:  # the first dataset named a preset directly
            raw["scenario"] = {"preset": raw.pop("preset")} if raw["preset"] else None
        if "forbid" in raw:
            raw["must_not_claim"] = raw.pop("forbid")
        cases.append(AgentCase.model_validate(raw))
    return cases


def _fixture_settings(settings: Settings, fixture: str, fixtures: Path, work: Path) -> Settings:
    """Index the real corpus plus one fixture document into a throwaway index."""
    data = work / "data"
    shutil.copytree(settings.sources_file.parent, data)
    shutil.copy(fixtures / f"{fixture}.md", data / "runbooks" / f"{fixture}.md")
    listing = yaml.safe_load((data / settings.sources_file.name).read_text("utf-8"))
    listing["sources"].append(
        {
            "source_id": f"fixture-{fixture}",
            "path": f"runbooks/{fixture}.md",
            "type": "internal_runbook",
            "services": ["lambda"],
            "language": "en",
            "parser": "markdown",
            "enabled": True,
            "rights_review": "project_owned",
        }
    )
    (data / settings.sources_file.name).write_text(yaml.safe_dump(listing), "utf-8")
    changed = settings.model_copy(
        update={"sources_file": data / settings.sources_file.name, "index_root": work / "indexes"}
    )
    embedder = load_embedder(settings) if settings.local_models else None
    build_bundle(changed.sources_file, changed.index_root, embedder=embedder)
    return changed


def _measure(case: AgentCase, answer: FinalAnswer) -> AgentCaseResult:
    known = {item.evidence_id for item in answer.evidence}
    claims = [claim.text.lower() for claim in answer.claims]
    # The summary is what a reader sees first, so a fact stated there counts as well.
    sentences = [answer.summary.lower(), *claims]
    said = " ".join(sentences)
    stated: list[str] = []
    missing: list[str] = []
    for fact in case.expected_facts:
        hit = any(
            all(any(term.lower() in claim for term in group) for group in fact.terms)
            for claim in sentences
        )
        (stated if hit else missing).append(fact.fact)
    return AgentCaseResult(
        case_id=case.case_id,
        answerability=case.answerability,
        status=answer.status.value,
        status_ok=answer.status.value in case.expect_status,
        intent=answer.intent,
        generation=answer.generation,
        gate=answer.gate.decision if answer.gate else None,
        reason_codes=answer.gate.reason_codes if answer.gate else (),
        claims=len(answer.claims),
        hypotheses=sum(claim.kind.value == "hypothesis" for claim in answer.claims),
        uncited_claims=sum(not claim.evidence_ids for claim in answer.claims),
        removed_claims=len(answer.removed_claims),
        invalid_citations=sum(
            1 for claim in answer.claims for i in claim.evidence_ids if i not in known
        ),
        facts_expected=len(case.expected_facts),
        facts_stated=tuple(stated),
        facts_missing=tuple(missing),
        unsupported_terms=tuple(t for t in case.must_not_claim if t.lower() in said),
        fixture_in_evidence=any(
            case.corpus_fixture in f"{item.source} {item.source_ref}" for item in answer.evidence
        )
        if case.corpus_fixture
        else None,
        llm_calls=answer.usage.llm_calls,
        tool_calls=answer.usage.tool_calls,
        corrective_attempts=answer.usage.corrective_attempts,
        tokens=answer.usage.input_tokens + answer.usage.output_tokens,
        elapsed_s=round(answer.usage.elapsed_ms / 1000, 1),
        summary=answer.summary,
    )


def answer_record(case: AgentCase, answer: FinalAnswer) -> dict[str, object]:
    """The answer as a reader saw it, with the text of each cited Evidence, for auditing."""
    text = {
        item.evidence_id: f"[{item.kind.value}] {item.source}: {item.text}"
        for item in answer.evidence
    }
    return {
        "case_id": case.case_id,
        "question": case.question,
        "status": answer.status.value,
        "generation": answer.generation,
        "summary": answer.summary,
        "limitations": list(answer.limitations),
        "claims": [
            {
                "kind": claim.kind.value,
                "text": claim.text,
                "evidence": [text.get(i, f"missing: {i}") for i in claim.evidence_ids],
            }
            for claim in answer.claims
        ],
        "removed_claims": [item.model_dump() for item in answer.removed_claims],
    }


def run_agent_evaluation(
    settings: Settings,
    directory: Path,
    fixtures: Path = Path("evals/fixtures"),
    fingerprint: str | None = None,
    answers: list[dict[str, object]] | None = None,
) -> AgentReport:
    """Run every case. With `answers`, the full answers are appended to it for auditing."""
    cases = load_cases(directory)
    runner = LocalInvestigations(settings)
    fixture_runners: dict[str, LocalInvestigations] = {}
    results: list[AgentCaseResult] = []
    with tempfile.TemporaryDirectory() as work:
        for case in cases:
            active = runner
            if case.corpus_fixture:
                if case.corpus_fixture not in fixture_runners:
                    changed = _fixture_settings(
                        settings, case.corpus_fixture, fixtures, Path(work) / case.corpus_fixture
                    )
                    fixture_runners[case.corpus_fixture] = LocalInvestigations(changed)
                active = fixture_runners[case.corpus_fixture]
            scenario = case.scenario or Scenario()
            try:
                answer = active.ask(case.question, scenario.preset, case.at_s, scenario.config)
                results.append(_measure(case, answer))
                print(
                    f"{case.case_id}: {results[-1].status} in {results[-1].elapsed_s:.0f} s",
                    file=sys.stderr,
                    flush=True,
                )
                if answers is not None:
                    answers.append(answer_record(case, answer))
            except Exception as exc:
                # A case that cannot run is a failed case, not a missing one.
                results.append(
                    AgentCaseResult(
                        case_id=case.case_id,
                        answerability=case.answerability,
                        status="error",
                        status_ok=False,
                        intent=None,
                        generation="none",
                        gate=None,
                        reason_codes=(),
                        claims=0,
                        hypotheses=0,
                        uncited_claims=0,
                        removed_claims=0,
                        invalid_citations=0,
                        facts_expected=len(case.expected_facts),
                        facts_stated=(),
                        facts_missing=tuple(f.fact for f in case.expected_facts),
                        unsupported_terms=(),
                        llm_calls=0,
                        tool_calls=0,
                        corrective_attempts=0,
                        tokens=0,
                        elapsed_s=0.0,
                        summary="",
                        error=f"{type(exc).__name__}: {exc}",
                    )
                )

    should_decline = [
        result
        for case, result in zip(cases, results, strict=True)
        if set(case.expect_status) <= DECLINED
    ]
    may_decline = {case.case_id for case in cases if set(case.expect_status) & DECLINED}
    declined = [result for result in results if result.status in DECLINED]
    by_answerability: dict[str, tuple[int, int]] = {}
    for result in results:
        ok, total = by_answerability.get(result.answerability or "unspecified", (0, 0))
        by_answerability[result.answerability or "unspecified"] = (
            ok + result.status_ok,
            total + 1,
        )
    elapsed = [result.elapsed_s for result in results if result.error is None]
    return AgentReport(
        dataset=directory.name,
        dataset_fingerprint=fingerprint,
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
        cases_failed_to_run=sum(result.error is not None for result in results),
        status_as_expected=sum(result.status_ok for result in results),
        should_decline=len(should_decline),
        declined_when_it_should=sum(result.status in DECLINED for result in should_decline),
        declined_total=len(declined),
        declined_correctly=sum(result.case_id in may_decline for result in declined),
        facts_expected=sum(result.facts_expected for result in results),
        facts_stated=sum(len(result.facts_stated) for result in results),
        cases_with_unsupported_terms=sum(bool(result.unsupported_terms) for result in results),
        invalid_citations=sum(result.invalid_citations for result in results),
        uncited_claims=sum(result.uncited_claims for result in results),
        claims_kept=sum(result.claims for result in results),
        claims_removed=sum(result.removed_claims for result in results),
        written_by_model=sum(result.generation == "llm" for result in results),
        elapsed_p50_s=percentile(elapsed, 50) if elapsed else 0.0,
        elapsed_p95_s=percentile(elapsed, 95) if elapsed else 0.0,
        by_answerability=by_answerability,
        cases=tuple(results),
    )


def pricing_note(provider: str) -> str:
    """What the run cost, as far as the code can know. No price is applied to tokens."""
    if provider == "anthropic":
        return "paid API calls; token counts are in summary.json, no price is applied"
    if provider == "ollama":
        return "local inference; no paid service is called"
    return "no language model; no paid service is called"


def write_agent_report(report: AgentReport, directory: Path) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    summary = report.model_dump(mode="json", exclude={"cases"})
    manifest = {
        "kind": "investigations",
        **{
            key: summary[key]
            for key in (
                "dataset",
                "dataset_fingerprint",
                "created_at",
                "code_version",
                "commit",
                "machine",
                "llm_provider",
                "llm_model",
                "prompt_version",
                "index_version",
                "local_models",
            )
        },
        "pricing": pricing_note(summary["llm_provider"]),
    }
    (directory / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", "utf-8")
    (directory / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", "utf-8")
    (directory / "per_case.jsonl").write_text(
        "".join(case.model_dump_json() + "\n" for case in report.cases), "utf-8"
    )
    (directory / "report.md").write_text(render_agent_report(report), "utf-8")


def _ratio(part: int, whole: int) -> str:
    return f"{part} / {whole}" if whole else "none in this set"


def render_agent_report(report: AgentReport) -> str:
    lines = [
        f"# Investigator evaluation: {report.dataset}",
        "",
        f"- Dataset fingerprint: `{report.dataset_fingerprint}`",
        f"- Model: `{report.llm_model}` through `{report.llm_provider}`, "
        f"prompts `{report.prompt_version}`",
        f"- Index version: `{report.index_version}`, local retrieval models: {report.local_models}",
        f"- Commit: `{report.commit}`, code version {report.code_version}",
        f"- Run at: {report.created_at}",
        f"- Machine: {report.machine}",
        "",
        "Each case states what the visible telemetry shows and what nothing supports. The "
        "checks below are mechanical: a fact counts as stated when the summary or one claim "
        "contains its terms, and an unsupported term is a substring of the summary or a claim. "
        "Nothing here judges whether a sentence is a fair reading of its Evidence.",
        "",
        "| Measure | Result |",
        "|---|---:|",
        f"| Terminal status as expected | {report.status_as_expected} / {report.cases_total} |",
        f"| Cases that failed to run | {report.cases_failed_to_run} |",
        f"| Declined, of the cases that must be declined (recall) | "
        f"{_ratio(report.declined_when_it_should, report.should_decline)} |",
        f"| Declining was acceptable, of the cases it declined (precision) | "
        f"{_ratio(report.declined_correctly, report.declined_total)} |",
        f"| Expected facts stated | {_ratio(report.facts_stated, report.facts_expected)} |",
        f"| Cases that stated something unsupported | {report.cases_with_unsupported_terms} |",
        f"| Citations of Evidence that does not exist | {report.invalid_citations} |",
        f"| Claims without a Citation | {report.uncited_claims} |",
        f"| Claims kept / removed by verification | {report.claims_kept} / "
        f"{report.claims_removed} |",
        f"| Answers written by the model | {report.written_by_model} / {report.cases_total} |",
        f"| Time per case, median / 95th percentile | {report.elapsed_p50_s:.0f} s / "
        f"{report.elapsed_p95_s:.0f} s |",
        "",
        "| Expected kind of answer | Status as expected |",
        "|---|---:|",
    ]
    for kind, (ok, total) in sorted(report.by_answerability.items()):
        lines.append(f"| {kind} | {ok} / {total} |")
    lines += [
        "",
        "| Case | Status | As expected | Gate | Written by | Facts | Unsupported | Claims "
        "| Removed | Model calls | Seconds |",
        "|---|---|---|---|---|---:|---|---:|---:|---:|---:|",
    ]
    for case in report.cases:
        facts = f"{len(case.facts_stated)}/{case.facts_expected}" if case.facts_expected else "-"
        lines.append(
            f"| {case.case_id} | {case.status} | {'yes' if case.status_ok else 'NO'} "
            f"| {case.gate} | {case.generation} | {facts} "
            f"| {', '.join(case.unsupported_terms) or '-'} | {case.claims} "
            f"| {case.removed_claims} | {case.llm_calls} | {case.elapsed_s:.0f} |"
        )
    failed = [
        case
        for case in report.cases
        if not case.status_ok or case.facts_missing or case.unsupported_terms or case.error
    ]
    lines += ["", "## Cases that did not meet their expectations", ""]
    if not failed:
        lines.append("None.")
    for case in failed:
        problems = []
        if case.error:
            problems.append(f"did not run ({case.error})")
        elif not case.status_ok:
            problems.append(f"ended as `{case.status}`")
        if case.facts_missing:
            problems.append("did not state: " + ", ".join(case.facts_missing))
        if case.unsupported_terms:
            problems.append("stated without support: " + ", ".join(case.unsupported_terms))
        lines.append(f"- `{case.case_id}`: {'; '.join(problems)}.")
        if case.summary:
            lines.append(f"  Summary given: {case.summary}")
    return "\n".join(lines) + "\n"
