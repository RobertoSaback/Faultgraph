import csv
import hashlib
import json
from pathlib import Path

from faultgraph.domain.models import StrictModel

POOLED = "qrels-pooled.tsv"  # judgments added after a run, for sections it retrieved unjudged


class Query(StrictModel):
    query_id: str
    text: str
    answerable: bool
    kind: str = ""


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
                Query(
                    query_id=raw["_id"],
                    text=raw["text"],
                    answerable=raw["answerable"],
                    kind=raw.get("kind", ""),
                )
            )
    judgments: dict[str, dict[str, int]] = {}
    # The author's judgments are read last, so they win over a pooled judgment of the same pair.
    for name in (POOLED, "qrels.tsv"):
        if not (directory / name).exists():
            continue
        with (directory / name).open(encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle, delimiter="\t"):
                judgments.setdefault(row["query-id"], {})[row["section-id"]] = int(row["score"])
    return RetrievalDataset(name=directory.name, queries=tuple(queries), judgments=judgments)


def fingerprint(directory: Path, names: tuple[str, ...] = ("queries.jsonl", "qrels.tsv")) -> str:
    """A digest of the dataset files, so a result names exactly what it was measured on."""
    digest = hashlib.sha256()
    for name in names:
        digest.update(name.encode())
        digest.update((directory / name).read_bytes())
    return "sha256:" + digest.hexdigest()[:16]


def pooled_count(directory: Path) -> int:
    path = directory / POOLED
    return max(len(path.read_text("utf-8").splitlines()) - 1, 0) if path.exists() else 0
