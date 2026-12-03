import csv
import json
from pathlib import Path

from faultgraph.domain.models import StrictModel


class Query(StrictModel):
    query_id: str
    text: str
    answerable: bool


class RetrievalDataset(StrictModel):
    """Queries and section-level Relevance Judgments."""

    name: str
    queries: tuple[Query, ...]
    judgments: dict[str, dict[str, int]]

    def grades(self, query_id: str) -> dict[str, int]:
        return self.judgments.get(query_id, {})


def load_dataset(directory: Path) -> RetrievalDataset:
    queries = []
    for line in (directory / "queries.jsonl").read_text("utf-8").splitlines():
        if line.strip():
            raw = json.loads(line)
            queries.append(
                Query(query_id=raw["_id"], text=raw["text"], answerable=raw["answerable"])
            )
    judgments: dict[str, dict[str, int]] = {}
    with (directory / "qrels.tsv").open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle, delimiter="\t"):
            judgments.setdefault(row["query-id"], {})[row["section-id"]] = int(row["score"])
    return RetrievalDataset(name=directory.name, queries=tuple(queries), judgments=judgments)
