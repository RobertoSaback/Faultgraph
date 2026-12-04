import json
from pathlib import Path

from faultgraph.evaluation.dataset import load_dataset
from faultgraph.evaluation.retrieval_runner import CONFIGS, run_retrieval_evaluation, write_report
from faultgraph.ingestion.bundle import build_bundle, load_current_bundle
from faultgraph.wiring import build_searcher
from tests.conftest import FakeEmbedder, FakeReranker


def test_the_runner_scores_every_config_and_writes_a_report(
    corpus: Path, tmp_path: Path, embedder: FakeEmbedder, reranker: FakeReranker
) -> None:
    dataset_dir = tmp_path / "dataset"
    dataset_dir.mkdir()
    (dataset_dir / "queries.jsonl").write_text(
        '{"_id":"q1","text":"gamma text","answerable":true}\n'
        '{"_id":"q2","text":"kubernetes pods","answerable":false}\n',
        "utf-8",
    )
    (dataset_dir / "qrels.tsv").write_text(
        "query-id\tsection-id\tscore\nq1\tdoc-one#second\t3\n", "utf-8"
    )
    build_bundle(corpus, tmp_path / "indexes", embedder=embedder)
    bundle = load_current_bundle(tmp_path / "indexes")
    searcher = build_searcher(bundle, embedder, reranker)

    report = run_retrieval_evaluation(load_dataset(dataset_dir), bundle, searcher, "fake")

    assert [s.config for s in report.summaries] == list(CONFIGS)
    assert report.answerable_queries == 1 and report.unanswerable_queries == 1
    assert len(report.cases) == len(CONFIGS)
    for summary in report.summaries:
        assert summary.metrics["mrr@10"] == 1.0, summary.config
        assert summary.metrics["recall@10"] == 1.0
        assert summary.degraded_queries == 0

    write_report(report, tmp_path / "out")
    summary_file = json.loads((tmp_path / "out" / "summary.json").read_text("utf-8"))
    assert summary_file["index_version"] == bundle.manifest.index_version
    assert "cases" not in summary_file
    assert len((tmp_path / "out" / "per_case.jsonl").read_text("utf-8").splitlines()) == 5
    assert (
        json.loads((tmp_path / "out" / "manifest.json").read_text("utf-8"))["kind"] == "retrieval"
    )
    assert "| E3 |" in (tmp_path / "out" / "report.md").read_text("utf-8")
