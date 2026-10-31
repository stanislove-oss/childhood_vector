"""Baseline без ML: взвешенная сумма признаков.

Веса — экспертные (первая версия), их можно поменять в одном месте.
Именно с этим методом сравниваются CatBoost и LLM: если они не лучше на 5 п.п.,
в MVP остаётся формула.
"""
from __future__ import annotations

from .. import features
from ..schema import Card, Family
from .base import Ranker, RankResult

DEFAULT_WEIGHTS = {
    "goal_quality": 0.40,
    "proximity": 0.20,
    "price_fit": 0.15,
    "interest": 0.15,
    "comfort": 0.05,
    "other_qualities": 0.05,
}


class FormulaRanker(Ranker):
    name = "formula"

    def __init__(self, weights: dict[str, float] | None = None):
        self.weights = weights or DEFAULT_WEIGHTS

    def score(self, fam: Family, card: Card, travel_min: int | None) -> float:
        f = dict(zip(features.FEATURE_NAMES, features.build(card, fam, travel_min)))
        s = sum(w * f[k] for k, w in self.weights.items())
        if fam.needs_comfort:
            s += 0.1 * f["comfort"]
        return round(s, 4)

    def rank(self, fam: Family, cands: list[Card], travel: dict[str, int | None]) -> RankResult:
        scores = {c.id: self.score(fam, c, travel.get(c.id)) for c in cands}
        order = sorted(scores, key=lambda i: (-scores[i], i))
        return RankResult(order=order, scores=scores)
