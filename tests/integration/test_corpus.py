"""Checks on the real project corpus and the starter evaluation set."""

import csv
import json
from pathlib import Path

import pytest

from faultgraph.evaluation.agent_runner import load_cases
from faultgraph.ingestion.bundle import Bundle, build_bundle, load_current_bundle

REPO = Path(__file__).resolve().parents[2]
DATASETS = REPO / "evals" / "datasets"
RUNBOOK_SECTIONS = {
    "scope",
    "architecture-assumptions",
    "symptoms",
    "evidence-required",
    "read-only-diagnostic-queries",
    "human-remediation",
    "verification",
}


@pytest.fixture(scope="module")
def bundle(tmp_path_factory: pytest.TempPathFactory) -> Bundle:
    index_root = tmp_path_factory.mktemp("indexes")
    build_bundle(REPO / "data" / "sources.yaml", index_root)
    return load_current_bundle(index_root)


def test_only_project_owned_sources_are_in_the_corpus(bundle: Bundle) -> None:
    assert len(bundle.sources) >= 8
    assert {s.rights_review for s in bundle.sources} == {"project_owned"}


def test_every_runbook_has_the_required_sections(bundle: Bundle) -> None:
    runbooks = [s.source_id for s in bundle.sources if s.type == "internal_runbook"]
    assert len(runbooks) >= 6
    for doc_id in runbooks:
        slugs = {c.section_id.split("#", 1)[1] for c in bundle.chunks if c.doc_id == doc_id}
        assert slugs >= RUNBOOK_SECTIONS, f"{doc_id} lacks {RUNBOOK_SECTIONS - slugs}"


def test_chunks_fit_the_size_limit(bundle: Bundle) -> None:
    limit = bundle.manifest.chunker_config.max_tokens
    assert all(c.token_estimate <= limit for c in bundle.chunks)


@pytest.mark.parametrize("name", ["retrieval-dev-v1", "retrieval-holdout-v1"])
def test_relevance_judgments_point_at_real_sections(bundle: Bundle, name: str) -> None:
    sections = {c.section_id for c in bundle.chunks}
    queries = {}
    for line in (DATASETS / name / "queries.jsonl").read_text("utf-8").splitlines():
        query = json.loads(line)
        queries[query["_id"]] = query
    with (DATASETS / name / "qrels.tsv").open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle, delimiter="\t"))

    assert len(queries) >= 30
    seen = set()
    for row in rows:
        assert row["query-id"] in queries
        assert row["section-id"] in sections, row["section-id"]
        assert row["score"] in {"1", "2", "3"}
        pair = (row["query-id"], row["section-id"])
        assert pair not in seen
        seen.add(pair)

    relevant = {row["query-id"] for row in rows if int(row["score"]) >= 2}
    for query_id, query in queries.items():
        assert (query_id in relevant) == query["answerable"], query_id


@pytest.mark.parametrize("name", ["investigations-dev-v1", "investigations-holdout-v1"])
def test_investigation_cases_are_well_formed(name: str) -> None:
    presets = {path.stem for path in (REPO / "data" / "scenarios" / "presets").glob("*.yaml")}
    cases = load_cases(DATASETS / name)
    assert len(cases) >= 16
    assert len({case.case_id for case in cases}) == len(cases)
    statuses = {"answered", "partial", "insufficient_evidence", "needs_clarification"}
    for case in cases:
        assert set(case.expect_status) <= statuses and case.expect_status, case.case_id
        if case.scenario and case.scenario.preset:
            assert case.scenario.preset in presets, case.case_id
        if case.corpus_fixture:
            assert (REPO / "evals" / "fixtures" / f"{case.corpus_fixture}.md").exists()
