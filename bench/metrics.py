from __future__ import annotations

import math
from itertools import combinations


def precision_at_k(pred: list[str], relevant: set[str], k: int = 3) -> float:
    """Доля из первых k рекомендаций, попавших в эталонный top-k."""
    return len(set(pred[:k]) & relevant) / k


def ndcg_at_k(pred: list[str], gains: dict[str, float], k: int = 3) -> float:
    """Учитывает и порядок: эталонный №1 на первом месте ценнее, чем на третьем."""
    dcg = sum(gains.get(p, 0) / math.log2(i + 2) for i, p in enumerate(pred[:k]))
    ideal = sorted(gains.values(), reverse=True)[:k]
    idcg = sum(g / math.log2(i + 2) for i, g in enumerate(ideal))
    return dcg / idcg if idcg else 0.0


def percentile(values: list[float], p: float) -> float:
    if not values:
        return float("nan")
    s = sorted(values)
    idx = (len(s) - 1) * p / 100
    lo, hi = math.floor(idx), math.ceil(idx)
    return s[lo] + (s[hi] - s[lo]) * (idx - lo)


def pairwise_overlap(tops: list[set[str]], k: int = 3) -> float:
    """Согласованность экспертов: средняя доля совпадения top-k между парами (1.0 = полностью совпали)."""
    pairs = list(combinations(tops, 2))
    if not pairs:
        return float("nan")
    return sum(len(a & b) / k for a, b in pairs) / len(pairs)
