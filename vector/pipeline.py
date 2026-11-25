"""Онлайн-подбор: фильтры (код) -> ранжирование -> top-3 с объяснением «почему подходит».

Объяснение (trust layer) строится из фактов карточки, а не генерируется:
родитель видит, по каким проверяемым условиям вариант прошёл отбор.
"""
from __future__ import annotations

import time
from datetime import date
from dataclasses import dataclass, field

from . import filters
from .rankers import Ranker
from .rankers.factory import get_ranker
from .routing import RouteTimes
from .schema import DAYS_RU, QUALITY_RU, Card, Family, Scored


def reasons(card: Card, fam: Family, travel: int | None) -> list[str]:
    r = [f"подходит для {fam.child_age} лет (возраст {card.age_min}–{card.age_max})"]
    q = card.quality(fam.goal_quality)
    if q:
        r.append(f"развивает {QUALITY_RU[fam.goal_quality]}: {q} из 5")
    if travel is not None:
        how = {"walk": "пешком", "transit": "на транспорте", "car": "на машине"}[fam.transport]
        r.append(f"≈{travel} мин {how}")
    price = "бесплатно" if card.price_rub == 0 else f"{card.price_rub} ₽"
    if card.price_basis:
        price += f" ({card.price_basis})"
    if fam.budget_rub is not None:
        price += f" — в рамках бюджета {fam.budget_rub} ₽"
    r.append(price)
    if card.kind == "place" and fam.day in card.days:
        r.append(f"работает в {DAYS_RU[fam.day]}")
    if not card.is_demo and card.kind != "home":
        if fam.budget_rub is None:
            r.append("Бюджет семьи пока не указан.")
        if fam.day is None or fam.time is None:
            r.append("Для выбора даты и времени сверьтесь с расписанием ниже.")
    common = set(card.interests) & set(fam.interests)
    if common:
        r.append("совпадает с интересом ребёнка: " + ", ".join(sorted(common)))
    if card.food_nearby and card.toilet:
        r.append("рядом есть где перекусить и туалет")
    return r


@dataclass
class Recommendation:
    items: list[Scored]
    candidates: int
    rejected: dict[str, int]
    latency_ms: float
    cost_rub: float = 0.0
    extra: dict = field(default_factory=dict)


def recommend(
    fam: Family,
    cards: list[Card],
    ranker: Ranker | None = None,
    k: int = 3,
    kinds: set[str] | None = None,
    exclude: set[str] | None = None,
    week_start: date | None = None,
    routes: RouteTimes | None = None,
) -> Recommendation:
    ranker = ranker or get_ranker()  # метод задаётся переменной RANKER
    t0 = time.perf_counter()
    pool = [c for c in cards if not exclude or c.id not in exclude]
    cands, travel, rejected = filters.apply(pool, fam, kinds, week_start, routes)
    res = ranker.rank(fam, cands, travel) if cands else None
    byid = {c.id: c for c in cands}
    items = []
    for cid in (res.order[:k] if res else []):
        c = byid[cid]
        rs = reasons(c, fam, travel.get(cid))
        if res.explanations.get(cid):
            rs.append(res.explanations[cid])
        items.append(Scored(card=c, score=res.scores.get(cid, 0.0), travel_min=travel.get(cid), reasons=rs))
    latency = (time.perf_counter() - t0) * 1000
    return Recommendation(items, len(cands), rejected, latency, res.cost_rub if res else 0.0)
