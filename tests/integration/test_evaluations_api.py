import json
from pathlib import Path

from fastapi.testclient import TestClient

from faultgraph.api.main import create_app
from faultgraph.domain.settings import Settings
from faultgraph.evaluation.dataset import load_dataset
from faultgraph.evaluation.pooling import unjudged_pairs
from faultgraph.evaluation.retrieval_runner import run_retrieval_evaluation, write_report
from faultgraph.ingestion.bundle import build_bundle, load_current_bundle
from faultgraph.wiring import build_searcher
from tests.conftest import FakeEmbedder, FakeReranker


def _dataset(directory: Path) -> Path:
    directory.mkdir()
    (directory / "queries.jsonl").write_text(
        '{"_id":"q1","text":"gamma text","answerable":true,"kind":"paraphrase"}\n'
        '{"_id":"q2","text":"kubernetes pods","answerable":false,"kind":"unanswerable"}\n',
        "utf-8",
    )
    (directory / "qrels.tsv").write_text(
        "query-id\tsection-id\tscore\nq1\tdoc-one#second\t3\n", "utf-8"
    )
    return directory


def test_results_are_listed_and_served(
    corpus: Path, tmp_path: Path, embedder: FakeEmbedder, reranker: FakeReranker
) -> None:
    dataset_dir = _dataset(tmp_path / "retrieval-holdout-vx")
    build_bundle(corpus, tmp_path / "indexes", embedder=embedder)
    bundle = load_current_bundle(tmp_path / "indexes")
    searcher = build_searcher(bundle, embedder, reranker)
    dataset = load_dataset(dataset_dir)
    report = run_retrieval_evaluation(dataset, bundle, searcher, "fake")
    results = tmp_path / "results"
    write_report(report, results / dataset.name)
    (results / "broken").mkdir()
    (results / "broken" / "manifest.json").write_text("{", "utf-8")

    # Sections retrieved without a judgment are listed for a judge, without ranks.
    pairs = unjudged_pairs(dataset, bundle, results / dataset.name / "per_case.jsonl")
    assert pairs and all(pair["section_id"] != "doc-one#second" for pair in pairs)
    assert set(pairs[0]) == {"query_id", "question", "section_id", "section_text"}

    # A pooled judgment is read, and the author's judgment of the same pair wins.
    (dataset_dir / "qrels-pooled.tsv").write_text(
        f"query-id\tsection-id\tscore\nq1\t{pairs[0]['section_id']}\t0\nq1\tdoc-one#second\t0\n",
        "utf-8",
    )
    pooled = load_dataset(dataset_dir)
    assert pooled.grades("q1")["doc-one#second"] == 3
    assert pooled.grades("q1")[pairs[0]["section_id"]] == 0

    settings = Settings(
        _env_file=None,
        db_path=tmp_path / "fg.sqlite3",
        index_root=tmp_path / "indexes",
        evals_dir=results,
    )
    with TestClient(create_app(settings)) as client:
        listing = client.get("/api/v1/evaluations").json()
        assert [run["name"] for run in listing["runs"]] == ["retrieval-holdout-vx"]
        assert listing["runs"][0]["role"] == "holdout"
        detail = client.get("/api/v1/evaluations/retrieval-holdout-vx").json()
        assert detail["kind"] == "retrieval"
        assert detail["retrieval"]["gate"]["unanswerable_total"] == 1
        assert len(detail["retrieval"]["cases"]) == 5
        assert json.dumps(detail["investigations"]) == "null"
        assert client.get("/api/v1/evaluations/..%2Fsecrets").status_code == 404
        assert client.get("/api/v1/evaluations/broken").status_code == 404
