"""Runs the retrieval ablation on a dataset of queries with Relevance Judgments."""

import json
import platform
import subprocess
import time
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path

from pydantic import Field

from faultgraph import __version__
from faultgraph.agent.knowledge import search_variants
from faultgraph.domain.models import StrictModel
from faultgraph.evaluation.dataset import RetrievalDataset
from faultgraph.evaluation.metrics import (
    bootstrap_interval,
    ndcg_at_k,
    percentile,
    precision_at_k,
    recall_at_k,
    reciprocal_rank,
)
from faultgraph.ingestion.bundle import Bundle
from faultgraph.retrieval.contracts import RetrievalConfig, RetrievalResult
from faultgraph.retrieval.hybrid import HybridSearcher

RELEVANT_FROM = 2  # a section is "relevant" for binary metrics from this grade up

CONFIGS: dict[str, tuple[str, RetrievalConfig]] = {
    "E0": ("BM25 only", RetrievalConfig(mode="bm25", rerank=False)),
    "E1": ("Dense only", RetrievalConfig(mode="dense", rerank=False)),
    "E1r": ("Dense + rerank", RetrievalConfig(mode="dense", rerank=True)),
    "E2": ("BM25 + dense + RRF", RetrievalConfig(mode="hybrid", rerank=False)),
    "E3": ("E2 + rerank", RetrievalConfig(mode="hybrid", rerank=True)),
}
PRODUCTION = "E3"  # what the investigator searches with
METRICS = ("precision@5", "recall@5", "recall@10", "mrr@10", "ndcg@10", "judged@10")
INTERVAL_METRICS = ("recall@10", "ndcg@10")

# Why a relevant section is missing from the top 10 of the production configuration.
MISS_STAGES = {
    "not_retrieved": "neither BM25 nor dense search returned it",
    "cut_before_rerank": "retrieved, but fused below the rerank cut",
    "demoted_by_reranker": "in the top 10 after fusion, pushed out by the reranker",
    "ranked_low": "reranked, and placed below the top 10 both before and after",
}


class Miss(StrictModel):
    section_id: str
    grade: int
    stage: str


class CaseResult(StrictModel):
    config: str
    query_id: str
    kind: str = ""
    ranked_sections: tuple[str, ...]
    metrics: dict[str, float | None]
    latency_ms: float
    warnings: tuple[str, ...]
    misses: tuple[Miss, ...] = ()


class ConfigSummary(StrictModel):
    config: str
    label: str
    metrics: dict[str, float]
    intervals: dict[str, tuple[float, float]] = Field(default_factory=dict)
    latency_p50_ms: float
    latency_p95_ms: float
    degraded_queries: int


class GateScore(StrictModel):
    query_id: str
    answerable: bool
    top_rerank_score: float | None


class RelevanceGate(StrictModel):
    """How the rerank-score threshold separates answerable from unanswerable queries."""

    threshold: float
    answerable_accepted: int
    answerable_total: int
    unanswerable_rejected: int
    unanswerable_total: int
    scores: tuple[GateScore, ...]


class EvaluationReport(StrictModel):
    dataset: str
    dataset_fingerprint: str | None = None
    pooled_judgments: int = 0
    index_version: str
    created_at: str
    code_version: str
    commit: str | None
    machine: str
    embedding_model: str | None
    rerank_model: str | None
    rewrite_model: str | None = None
    answerable_queries: int
    unanswerable_queries: int
    relevant_from_grade: int
    summaries: tuple[ConfigSummary, ...]
    by_kind: dict[str, dict[str, float]] = Field(default_factory=dict)
    miss_stages: dict[str, int] = Field(default_factory=dict)
    gate: RelevanceGate | None = None
    cases: tuple[CaseResult, ...]


def _score(sections: Sequence[str], grades: Mapping[str, int]) -> dict[str, float | None]:
    relevant = {section for section, grade in grades.items() if grade >= RELEVANT_FROM}
    top = list(dict.fromkeys(sections))[:10]
    return {
        "precision@5": precision_at_k(sections, relevant, 5),
        "recall@5": recall_at_k(sections, relevant, 5),
        "recall@10": recall_at_k(sections, relevant, 10),
        "mrr@10": reciprocal_rank(sections, relevant, 10),
        "ndcg@10": ndcg_at_k(sections, grades, 10),
        # How much of what was retrieved has a judgment at all. An unjudged section
        # counts as irrelevant in the other metrics, which may be unfair to it.
        "judged@10": sum(item in grades for item in top) / len(top) if top else 0.0,
    }


def _misses(
    result: RetrievalResult,
    sections: Sequence[str],
    grades: Mapping[str, int],
    section_of: Mapping[str, str],
) -> tuple[Miss, ...]:
    top = set(list(dict.fromkeys(sections))[:10])
    listed = {section_of[hit.chunk_id] for hits in result.lists.values() for hit in hits}
    before: dict[str, int] = {}
    reranked: set[str] = set()
    for candidate in result.candidates:
        section = section_of[candidate.chunk_id]
        position = candidate.rank_before_rerank or candidate.rank
        before[section] = min(before.get(section, position), position)
        if candidate.rerank_score is not None:
            reranked.add(section)
    found = []
    for section, grade in sorted(grades.items()):
        if grade < RELEVANT_FROM or section in top:
            continue
        if section not in listed:
            stage = "not_retrieved"
        elif section not in reranked:
            stage = "cut_before_rerank"
        elif before.get(section, 99) <= 10:
            stage = "demoted_by_reranker"
        else:
            stage = "ranked_low"
        found.append(Miss(section_id=section, grade=grade, stage=stage))
    return tuple(found)


def _summarise(name: str, label: str, cases: list[CaseResult]) -> ConfigSummary:
    latencies = [case.latency_ms for case in cases]
    intervals = {}
    for metric in INTERVAL_METRICS:
        scored = [value for case in cases if (value := case.metrics[metric]) is not None]
        if scored:
            low, high = bootstrap_interval(scored)
            intervals[metric] = (round(low, 4), round(high, 4))
    return ConfigSummary(
        config=name,
        label=label,
        metrics={metric: _mean(cases, metric) for metric in METRICS},
        intervals=intervals,
        latency_p50_ms=percentile(latencies, 50) if latencies else 0.0,
        latency_p95_ms=percentile(latencies, 95) if latencies else 0.0,
        degraded_queries=sum(bool(case.warnings) for case in cases),
    )


def run_retrieval_evaluation(
    dataset: RetrievalDataset,
    bundle: Bundle,
    searcher: HybridSearcher,
    rerank_model: str | None,
    rewrites: Mapping[str, Sequence[str]] | None = None,
    rewrite_model: str | None = None,
    gate_threshold: float = 0.0,
    dataset_fingerprint: str | None = None,
    pooled_judgments: int = 0,
) -> EvaluationReport:
    """Run every configuration. With `rewrites` (query variants per query id), also E4."""
    section_of = {chunk.chunk_id: chunk.section_id for chunk in bundle.chunks}
    answerable = [query for query in dataset.queries if query.answerable]
    cases: list[CaseResult] = []
    summaries: list[ConfigSummary] = []

    for name, (label, config) in CONFIGS.items():
        # A wide final list, so metrics at 10 are not capped by the context size.
        config = config.model_copy(update={"final_top_k": 50})
        if answerable:
            searcher.search(answerable[0].text, config)  # warm-up, not measured
        config_cases: list[CaseResult] = []
        for query in answerable:
            result = searcher.search(query.text, config)
            sections = tuple(dict.fromkeys(section_of[item] for item in result.selected))
            grades = dataset.grades(query.query_id)
            config_cases.append(
                CaseResult(
                    config=name,
                    query_id=query.query_id,
                    kind=query.kind,
                    ranked_sections=sections[:10],
                    metrics=_score(sections, grades),
                    latency_ms=round(sum(result.timings_ms.values()), 3),
                    warnings=result.warnings,
                    misses=_misses(result, sections, grades, section_of)
                    if name == PRODUCTION
                    else (),
                )
            )
        cases.extend(config_cases)
        summaries.append(_summarise(name, label, config_cases))

    if rewrites is not None:
        config = CONFIGS["E3"][1].model_copy(update={"final_top_k": 50})
        rewritten: list[CaseResult] = []
        for query in answerable:
            variants = [*rewrites.get(query.query_id, ()), query.text]
            started = time.perf_counter()
            order, _, warnings = search_variants(searcher, variants, 50, config)
            elapsed = (time.perf_counter() - started) * 1000
            sections = tuple(dict.fromkeys(section_of[item] for item in order))
            rewritten.append(
                CaseResult(
                    config="E4",
                    query_id=query.query_id,
                    kind=query.kind,
                    ranked_sections=sections[:10],
                    metrics=_score(sections, dataset.grades(query.query_id)),
                    latency_ms=round(elapsed, 3),
                    warnings=warnings,
                )
            )
        cases.extend(rewritten)
        summaries.append(_summarise("E4", "E3 + query rewriting", rewritten))

    production = [case for case in cases if case.config == PRODUCTION]
    by_kind: dict[str, dict[str, float]] = {}
    for kind in sorted({case.kind for case in production if case.kind}):
        group = [case for case in production if case.kind == kind]
        by_kind[kind] = {
            "queries": float(len(group)),
            "recall@10": _mean(group, "recall@10"),
            "mrr@10": _mean(group, "mrr@10"),
            "ndcg@10": _mean(group, "ndcg@10"),
        }
    stages: dict[str, int] = {}
    for case in production:
        for miss in case.misses:
            stages[miss.stage] = stages.get(miss.stage, 0) + 1

    info = bundle.manifest.embedding
    return EvaluationReport(
        dataset=dataset.name,
        dataset_fingerprint=dataset_fingerprint,
        pooled_judgments=pooled_judgments,
        index_version=bundle.manifest.index_version,
        created_at=datetime.now(UTC).isoformat(timespec="seconds"),
        code_version=__version__,
        commit=_commit(),
        machine=f"{platform.machine()}, {platform.system()}, CPU only",
        embedding_model=f"{info.model_id}@{info.revision[:12]}" if info else None,
        rerank_model=rerank_model,
        rewrite_model=rewrite_model if rewrites is not None else None,
        answerable_queries=len(answerable),
        unanswerable_queries=len(dataset.queries) - len(answerable),
        relevant_from_grade=RELEVANT_FROM,
        summaries=tuple(summaries),
        by_kind=by_kind,
        miss_stages=stages,
        gate=_gate(dataset, searcher, gate_threshold),
        cases=tuple(cases),
    )


def _gate(dataset: RetrievalDataset, searcher: HybridSearcher, threshold: float) -> RelevanceGate:
    """Score every query, answerable or not, the way the Quality Gate sees documents."""
    config = CONFIGS[PRODUCTION][1]
    scores = []
    for query in dataset.queries:
        result = searcher.search(query.text, config)
        best = [c.rerank_score for c in result.candidates if c.rerank_score is not None]
        scores.append(
            GateScore(
                query_id=query.query_id,
                answerable=query.answerable,
                top_rerank_score=round(max(best), 3) if best else None,
            )
        )

    def accepted(score: GateScore) -> bool:
        return score.top_rerank_score is not None and score.top_rerank_score >= threshold

    return RelevanceGate(
        threshold=threshold,
        answerable_accepted=sum(accepted(s) for s in scores if s.answerable),
        answerable_total=sum(s.answerable for s in scores),
        unanswerable_rejected=sum(not accepted(s) for s in scores if not s.answerable),
        unanswerable_total=sum(not s.answerable for s in scores),
        scores=tuple(scores),
    )


def _mean(cases: list[CaseResult], metric: str) -> float:
    values = [case.metrics[metric] for case in cases]
    scored = [value for value in values if value is not None]
    return round(sum(scored) / len(scored), 4) if scored else 0.0


def _commit() -> str | None:
    try:
        out = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, timeout=5
        )
        dirty = subprocess.run(
            [
                "git",
                "status",
                "--porcelain",
                "--",
                "src",
                "data",
                "evals/datasets",
                "evals/fixtures",
            ],
            capture_output=True,
            text=True,
            timeout=5,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    commit = out.stdout.strip()
    if not commit:
        return None
    # Results from uncommitted code or data must not pass for results of the commit.
    return f"{commit}+uncommitted" if dirty.stdout.strip() else commit


def write_report(report: EvaluationReport, directory: Path) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    summary = report.model_dump(mode="json", exclude={"cases"})
    manifest = {
        "kind": "retrieval",
        **{
            key: summary[key]
            for key in (
                "dataset",
                "dataset_fingerprint",
                "pooled_judgments",
                "index_version",
                "created_at",
                "code_version",
                "commit",
                "machine",
                "embedding_model",
                "rerank_model",
                "rewrite_model",
                "relevant_from_grade",
            )
        },
        "configs": {name: config.model_dump() for name, (_, config) in CONFIGS.items()},
        "pricing": "no paid service is called; cost is zero",
    }
    (directory / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", "utf-8")
    (directory / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", "utf-8")
    (directory / "per_case.jsonl").write_text(
        "".join(case.model_dump_json() + "\n" for case in report.cases), "utf-8"
    )
    (directory / "report.md").write_text(render_markdown(report), "utf-8")


def render_markdown(report: EvaluationReport) -> str:
    lines = [
        f"# Retrieval evaluation: {report.dataset}",
        "",
        f"- Dataset fingerprint: `{report.dataset_fingerprint}`, plus "
        f"{report.pooled_judgments} pooled judgments",
        f"- Index version: `{report.index_version}`",
        f"- Commit: `{report.commit}`, code version {report.code_version}",
        f"- Run at: {report.created_at}",
        f"- Machine: {report.machine}",
        f"- Embedding model: `{report.embedding_model}`",
        f"- Rerank model: `{report.rerank_model}`",
        f"- Rewrite model (E4 only): `{report.rewrite_model}`",
        f"- Queries: {report.answerable_queries} answerable, "
        f"{report.unanswerable_queries} unanswerable (excluded from the ranking metrics)",
        f"- Binary relevance: grade {report.relevant_from_grade} or higher",
        "",
        "Metrics are computed over sections. Latency is warm, per query, summed over stages.",
        "E4 searches the rewritten variants and the original query and fuses the lists; its "
        "latency excludes the model call that writes the variants. `Judged@10` is the share "
        "of the top 10 that has a Relevance Judgment; the rest counts as irrelevant.",
        "",
        "| Config | Setup | P@5 | R@5 | R@10 | MRR@10 | nDCG@10 | Judged@10 | p50 ms | p95 ms |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for item in report.summaries:
        m = item.metrics
        lines.append(
            f"| {item.config} | {item.label} | {m['precision@5']:.3f} | {m['recall@5']:.3f} | "
            f"{m['recall@10']:.3f} | {m['mrr@10']:.3f} | {m['ndcg@10']:.3f} | "
            f"{m['judged@10']:.2f} | {item.latency_p50_ms:.1f} | {item.latency_p95_ms:.1f} |"
        )
    lines += [
        "",
        "## How sure these numbers are",
        "",
        f"95% bootstrap intervals for the mean over {report.answerable_queries} queries. "
        "Two configurations whose intervals overlap are not shown to differ by this dataset.",
        "",
        "| Config | Recall@10 | nDCG@10 |",
        "|---|---|---|",
    ]
    for item in report.summaries:
        cells = [
            f"{item.metrics[m]:.3f} ({item.intervals[m][0]:.3f} to {item.intervals[m][1]:.3f})"
            if m in item.intervals
            else "n/a"
            for m in INTERVAL_METRICS
        ]
        lines.append(f"| {item.config} | {cells[0]} | {cells[1]} |")

    if report.by_kind:
        lines += [
            "",
            f"## {PRODUCTION} by kind of query",
            "",
            "| Kind | Queries | R@10 | MRR@10 | nDCG@10 |",
            "|---|---:|---:|---:|---:|",
        ]
        for kind, m in report.by_kind.items():
            lines.append(
                f"| {kind} | {int(m['queries'])} | {m['recall@10']:.3f} | {m['mrr@10']:.3f} "
                f"| {m['ndcg@10']:.3f} |"
            )

    lines += ["", f"## Relevant sections that {PRODUCTION} left out of the top 10", ""]
    if not report.miss_stages:
        lines.append("None.")
    else:
        lines += ["| Where it was lost | Sections |", "|---|---:|"]
        for stage, text in MISS_STAGES.items():
            if stage in report.miss_stages:
                lines.append(f"| {text} | {report.miss_stages[stage]} |")
        lines.append("")
        for case in report.cases:
            if case.config == PRODUCTION and case.misses:
                missed = ", ".join(f"`{m.section_id}` ({m.stage})" for m in case.misses)
                lines.append(f"- `{case.query_id}`: {missed}")

    lines += ["", f"## Queries where {PRODUCTION} did not put a relevant section first", ""]
    wrong = [c for c in report.cases if c.config == PRODUCTION and c.metrics["mrr@10"] != 1.0]
    if not wrong:
        lines.append("None.")
    for case in wrong:
        top = case.ranked_sections[0] if case.ranked_sections else "nothing retrieved"
        lines.append(f"- `{case.query_id}`: MRR {case.metrics['mrr@10']:.2f}, top: `{top}`")

    gate = report.gate
    if gate is not None and gate.answerable_total:
        lines += [
            "",
            "## Telling answerable from unanswerable",
            "",
            f"The Quality Gate treats a document as relevant from a rerank score of "
            f"{gate.threshold}. With that threshold, the best-scoring document was accepted "
            f"for {gate.answerable_accepted} of {gate.answerable_total} answerable queries and "
            f"rejected for {gate.unanswerable_rejected} of {gate.unanswerable_total} "
            "unanswerable ones.",
            "",
        ]
        ranked = sorted(
            (s for s in gate.scores if s.top_rerank_score is not None),
            key=lambda s: s.top_rerank_score or 0.0,
        )
        lowest = [s for s in ranked if s.answerable][:5]
        lines.append(
            "Unanswerable, best score: "
            + ", ".join(f"`{s.query_id}` {s.top_rerank_score}" for s in ranked if not s.answerable)
        )
        lines.append("")
        lines.append(
            "Answerable, five lowest best scores: "
            + ", ".join(f"`{s.query_id}` {s.top_rerank_score}" for s in lowest)
        )
    return "\n".join(lines) + "\n"
