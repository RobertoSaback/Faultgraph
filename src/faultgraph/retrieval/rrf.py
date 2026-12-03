from collections import defaultdict
from collections.abc import Mapping, Sequence


def rrf(
    rankings: Mapping[str, Sequence[str]],
    k: int = 60,
    weights: Mapping[str, float] | None = None,
) -> list[tuple[str, float, dict[str, int]]]:
    """Reciprocal Rank Fusion.

    Returns `(id, score, rank per method)` ordered by score, ties broken by id. Ranks start
    at 1. An id missing from a list contributes nothing for that list, and only its first
    position in a list counts.
    """
    if k <= 0:
        raise ValueError("k must be positive")
    weights = weights or dict.fromkeys(rankings, 1.0)
    if any(weights[method] < 0 for method in rankings):
        raise ValueError("weights must not be negative")
    scores: dict[str, float] = defaultdict(float)
    positions: dict[str, dict[str, int]] = defaultdict(dict)
    for method, ids in rankings.items():
        rank = 0
        for item in ids:
            if method in positions[item]:
                continue
            rank += 1
            scores[item] += weights[method] / (k + rank)
            positions[item][method] = rank
    order = sorted(scores, key=lambda item: (-scores[item], item))
    return [(item, scores[item], positions[item]) for item in order]
