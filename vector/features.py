"""Признаки пары (семья, карточка) — общие для формулы и CatBoost.

Все признаки нормированы в [0, 1], чтобы формулу было легко объяснить:
«чем ближе к 1, тем лучше подходит по этому критерию».

Признака «кружок или место» нет намеренно: места и кружки ранжируются в разных слотах
цепочки, поэтому внутри одного ранжирования он одинаков у всех кандидатов и ничего не даёт.
"""
from __future__ import annotations

from .schema import QUALITIES, Card, Family

FEATURE_NAMES = [
    "goal_quality",  # насколько карточка развивает выбранное качество (0..5 -> 0..1)
    "proximity",  # 1 = рядом, 0 = на пределе допустимого времени в пути
    "price_fit",  # 1 = бесплатно, 0 = ровно на границе бюджета
    "interest",  # совпадение с интересами ребёнка
    "comfort",  # еда/туалет рядом
    "other_qualities",  # средний балл остальных качеств
    "age_center",  # 1 = возраст ребёнка в середине диапазона карточки
    "duration",  # длительность, норм. к 180 мин
]


def build(card: Card, fam: Family, travel_min: int | None) -> list[float]:
    goal = card.quality(fam.goal_quality) / 5
    limit = fam.travel_limit()
    proximity = 1.0 if travel_min is None else max(0.0, 1 - travel_min / max(limit, 1))
    if fam.budget_rub:
        price_fit = max(0.0, 1 - card.price_rub / fam.budget_rub)
    else:
        price_fit = max(0.0, 1 - card.price_rub / 3000)
    if fam.interests:
        interest = 1.0 if set(card.interests) & set(fam.interests) else 0.0
    else:
        interest = 0.5  # интересы не известны — нейтрально
    vals = [x for x in (card.food_nearby, card.toilet) if x is not None]
    comfort = sum(vals) / 2 if vals else 0.5
    others = [card.quality(q) / 5 for q in QUALITIES if q != fam.goal_quality]
    other_q = sum(others) / len(others)
    span = max(card.age_max - card.age_min, 1)
    mid = (card.age_min + card.age_max) / 2
    age_center = max(0.0, 1 - abs(fam.child_age - mid) / span)
    return [
        goal,
        proximity,
        price_fit,
        interest,
        comfort,
        other_q,
        age_center,
        min(card.duration_min / 180, 1.0),
    ]
