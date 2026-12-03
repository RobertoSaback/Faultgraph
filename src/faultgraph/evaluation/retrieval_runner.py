import json
import platform
import subprocess
import time
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path

from faultgraph import __version__
from faultgraph.agent.knowledge import search_variants
from faultgraph.domain.models import StrictModel
from faultgraph.evaluation.dataset import RetrievalDataset
from faultgraph.evaluation.metrics import (
    ndcg_at_k,
    percentile,
    precision_at_k,
    recall_at_k,
    reciprocal_rank,
)
from faultgraph.ingestion.bundle import Bundle
from faultgraph.retrieval.contracts import RetrievalConfig
from faultgraph.retrieval.hybrid import HybridSearcher

RELEVANT_FROM = 2  # a section is "relevant" for binary metrics from this grade up

CONFIGS: dict[str, tuple[str, RetrievalConfig]] = {
    "E0": ("BM25 only", RetrievalConfig(mode="bm25", rerank=False)),
    "E1": ("Dense only", RetrievalConfig(mode="dense", rerank=False)),
    "E1r": ("Dense + rerank", RetrievalConfig(mode="dense", rerank=True)),
    "E2": ("BM25 + dense + RRF", RetrievalConfig(mode="hybrid", rerank=False)),
    "E3": ("E2 + rerank", RetrievalConfig(mode="hybrid", rerank=True)),
}
METRICS = ("precision@5", "recall@5", "recall@10", "mrr@10", "ndcg@10")


class CaseResult(StrictModel):
    config: str
    query_id: str
    ranked_sections: tuple[str, ...]
    metrics: dict[str, float | None]
    latency_ms: float
    warnings: tuple[str, ...]


class ConfigSummary(StrictModel):
    config: str
    label: str
    metrics: dict[str, float]
    latency_p50_ms: float
    latency_p95_ms: float
    degraded_queries: int


class EvaluationReport(StrictModel):
    dataset: str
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
    cases: tuple[CaseResult, ...]


def run_retrieval_evaluation(
    dataset: RetrievalDataset,
    bundle: Bundle,
    searcher: HybridSearcher,
    rerank_model: str | None,
    rewrites: Mapping[str, Sequence[str]] | None = None,
    rewrite_model: str | None = None,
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
            relevant = {section for section, grade in grades.items() if grade >= RELEVANT_FROM}
            config_cases.append(
                CaseResult(
                    config=name,
                    query_id=query.query_id,
                    ranked_sections=sections[:10],
                    metrics={
                        "precision@5": precision_at_k(sections, relevant, 5),
                        "recall@5": recall_at_k(sections, relevant, 5),
                        "recall@10": recall_at_k(sections, relevant, 10),
                        "mrr@10": reciprocal_rank(sections, relevant, 10),
                        "ndcg@10": ndcg_at_k(sections, grades, 10),
                    },
                    latency_ms=round(sum(result.timings_ms.values()), 3),
                    warnings=result.warnings,
                )
            )
        cases.extend(config_cases)
        latencies = [case.latency_ms for case in config_cases]
        summaries.append(
            ConfigSummary(
                config=name,
                label=label,
                metrics={metric: _mean(config_cases, metric) for metric in METRICS},
                latency_p50_ms=percentile(latencies, 50) if latencies else 0.0,
                latency_p95_ms=percentile(latencies, 95) if latencies else 0.0,
                degraded_queries=sum(bool(case.warnings) for case in config_cases),
            )
        )

    if rewrites is not None:
        config = CONFIGS["E3"][1].model_copy(update={"final_top_k": 50})
        rewritten: list[CaseResult] = []
        for query in answerable:
            variants = [*rewrites.get(query.query_id, ()), query.text]
            started = time.perf_counter()
            order, _, warnings = search_variants(searcher, variants, 50, config)
            elapsed = (time.perf_counter() - started) * 1000
            sections = tuple(dict.fromkeys(section_of[item] for item in order))
            grades = dataset.grades(query.query_id)
            relevant = {section for section, grade in grades.items() if grade >= RELEVANT_FROM}
            rewritten.append(
                CaseResult(
                    config="E4",
                    query_id=query.query_id,
                    ranked_sections=sections[:10],
                    metrics={
                        "precision@5": precision_at_k(sections, relevant, 5),
                        "recall@5": recall_at_k(sections, relevant, 5),
                        "recall@10": recall_at_k(sections, relevant, 10),
                        "mrr@10": reciprocal_rank(sections, relevant, 10),
                        "ndcg@10": ndcg_at_k(sections, grades, 10),
                    },
                    latency_ms=round(elapsed, 3),
                    warnings=warnings,
                )
            )
        cases.extend(rewritten)
        latencies = [case.latency_ms for case in rewritten]
        summaries.append(
            ConfigSummary(
                config="E4",
                label="E3 + query rewriting",
                metrics={metric: _mean(rewritten, metric) for metric in METRICS},
                latency_p50_ms=percentile(latencies, 50) if latencies else 0.0,
                latency_p95_ms=percentile(latencies, 95) if latencies else 0.0,
                degraded_queries=sum(bool(case.warnings) for case in rewritten),
            )
        )

    info = bundle.manifest.embedding
    return EvaluationReport(
        dataset=dataset.name,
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
        cases=tuple(cases),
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
            ["git", "status", "--porcelain", "--untracked-files=no", "--", "src", "data"],
            capture_output=True,
            text=True,
            timeout=5,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    commit = out.stdout.strip()
    if not commit:
        return None
    # Results from uncommitted code must not pass for results of the commit.
    return f"{commit}+uncommitted" if dirty.stdout.strip() else commit


def write_report(report: EvaluationReport, directory: Path) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    summary = report.model_dump(mode="json", exclude={"cases"})
    (directory / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", "utf-8")
    (directory / "per_case.jsonl").write_text(
        "".join(case.model_dump_json() + "\n" for case in report.cases), "utf-8"
    )
    (directory / "report.md").write_text(render_markdown(report), "utf-8")


def render_markdown(report: EvaluationReport) -> str:
    lines = [
        f"# Retrieval evaluation: {report.dataset}",
        "",
        f"- Index version: `{report.index_version}`",
        f"- Commit: `{report.commit}`, code version {report.code_version}",
        f"- Run at: {report.created_at}",
        f"- Machine: {report.machine}",
        f"- Embedding model: `{report.embedding_model}`",
        f"- Rerank model: `{report.rerank_model}`",
        f"- Rewrite model (E4 only): `{report.rewrite_model}`",
        f"- Queries: {report.answerable_queries} answerable, "
        f"{report.unanswerable_queries} unanswerable (excluded from these metrics)",
        f"- Binary relevance: grade {report.relevant_from_grade} or higher",
        "",
        "Metrics are computed over sections. Latency is warm, per query, summed over stages.",
        "E4 searches the rewritten variants and the original query and fuses the lists; its "
        "latency excludes the model call that writes the variants.",
        "",
        "| Config | Setup | P@5 | R@5 | R@10 | MRR@10 | nDCG@10 | p50 ms | p95 ms | Degraded |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for item in report.summaries:
        m = item.metrics
        lines.append(
            f"| {item.config} | {item.label} | {m['precision@5']:.3f} | {m['recall@5']:.3f} | "
            f"{m['recall@10']:.3f} | {m['mrr@10']:.3f} | {m['ndcg@10']:.3f} | "
            f"{item.latency_p50_ms:.1f} | {item.latency_p95_ms:.1f} | {item.degraded_queries} |"
        )
    lines += ["", "## Queries where a configuration missed at rank 1", ""]
    misses = [case for case in report.cases if case.metrics["mrr@10"] != 1.0]
    if not misses:
        lines.append("None.")
    for case in misses:
        top = case.ranked_sections[0] if case.ranked_sections else "nothing retrieved"
        lines.append(
            f"- `{case.config}` `{case.query_id}`: MRR {case.metrics['mrr@10']:.2f}, top: `{top}`"
        )
    return "\n".join(lines) + "\n"
