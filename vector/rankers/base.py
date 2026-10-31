from __future__ import annotations

from dataclasses import dataclass, field

from ..schema import Card, Family


@dataclass
class RankResult:
    order: list[str]  # id карточек, лучшие первыми
    scores: dict[str, float] = field(default_factory=dict)
    cost_rub: float = 0.0  # стоимость одного запроса (для LLM)
    tokens_in: int = 0
    tokens_out: int = 0
    explanations: dict[str, str] = field(default_factory=dict)


class Ranker:
    name = "base"

    def rank(self, fam: Family, cands: list[Card], travel: dict[str, int | None]) -> RankResult:
        raise NotImplementedError
