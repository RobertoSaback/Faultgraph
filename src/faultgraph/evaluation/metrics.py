import math
import random
from collections.abc import Mapping, Sequence


def _unique(ranked: Sequence[str]) -> list[str]:
    return list(dict.fromkeys(ranked))


def precision_at_k(ranked: Sequence[str], relevant: set[str], k: int) -> float:
    """Relevant items in the top `k`, divided by `k`. Missing positions count as misses."""
    return sum(item in relevant for item in _unique(ranked)[:k]) / k


def recall_at_k(ranked: Sequence[str], relevant: set[str], k: int) -> float | None:
    """`None` when nothing is relevant: such a query is reported apart, not averaged."""
    if not relevant:
        return None
    return sum(item in relevant for item in _unique(ranked)[:k]) / len(relevant)


def reciprocal_rank(ranked: Sequence[str], relevant: set[str], k: int) -> float:
    for rank, item in enumerate(_unique(ranked)[:k], 1):
        if item in relevant:
            return 1 / rank
    return 0.0


def _dcg(grades: Sequence[int], k: int) -> float:
    return float(sum((2**grade - 1) / math.log2(i + 2) for i, grade in enumerate(grades[:k])))


def ndcg_at_k(ranked: Sequence[str], grades: Mapping[str, int], k: int) -> float | None:
    """Graded nDCG. Unjudged items count as grade 0. `None` when the ideal gain is zero."""
    ideal = _dcg(sorted(grades.values(), reverse=True), k)
    if ideal == 0:
        return None
    return _dcg([grades.get(item, 0) for item in _unique(ranked)], k) / ideal


def percentile(values: Sequence[float], q: float) -> float:
    """Nearest-rank percentile, `q` in [0, 100]."""
    if not values:
        raise ValueError("no values")
    ordered = sorted(values)
    return ordered[max(0, math.ceil(q / 100 * len(ordered)) - 1)]


def bootstrap_interval(
    values: Sequence[float], resamples: int = 2000, seed: int = 0
) -> tuple[float, float]:
    """A 95% percentile interval for the mean, by resampling the cases with replacement.

    With a few dozen cases the interval is wide. That width is the point of reporting it.
    """
    if not values:
        raise ValueError("no values")
    rng = random.Random(seed)
    n = len(values)
    means = sorted(sum(rng.choices(values, k=n)) / n for _ in range(resamples))
    return means[int(0.025 * resamples)], means[int(0.975 * resamples) - 1]
