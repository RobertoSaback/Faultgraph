"""Collects retrieved sections that have no Relevance Judgment, for a judge to grade.

A metric counts an unjudged section as irrelevant. Judging what the configurations
actually retrieved removes that bias against any configuration the author did not
have in mind when writing the judgments.
"""

import json
import random
from pathlib import Path

from faultgraph.evaluation.dataset import RetrievalDataset
from faultgraph.ingestion.bundle import Bundle


def unjudged_pairs(
    dataset: RetrievalDataset, bundle: Bundle, per_case: Path, seed: int = 0
) -> list[dict[str, str]]:
    """Every (query, section) in some top 10 without a judgment, shuffled.

    The order is random and no rank or configuration is included, so the judge cannot
    tell which configuration retrieved a section or how highly.
    """
    text: dict[str, list[str]] = {}
    for chunk in bundle.chunks:
        text.setdefault(chunk.section_id, []).append(chunk.text)
    question = {query.query_id: query.text for query in dataset.queries}
    pairs: set[tuple[str, str]] = set()
    for line in per_case.read_text("utf-8").splitlines():
        case = json.loads(line)
        grades = dataset.grades(case["query_id"])
        pairs.update(
            (case["query_id"], section)
            for section in case["ranked_sections"]
            if section not in grades
        )
    ordered = sorted(pairs)
    random.Random(seed).shuffle(ordered)
    return [
        {
            "query_id": query_id,
            "question": question[query_id],
            "section_id": section,
            "section_text": "\n\n".join(text[section]),
        }
        for query_id, section in ordered
    ]
