"""Жёсткие фильтры обычным кодом — без AI.

Если вариант не подходит по возрасту, бюджету, дню/времени или расстоянию,
его не нужно «ранжировать»: он просто исключается. Это бесплатно и мгновенно.
"""
from __future__ import annotations

from .geo import travel_minutes
from .schema import Card, Family


def _hhmm(s: str) -> int:
    h, m = s.split(":")
    return int(h) * 60 + int(m)


def check(card: Card, fam: Family) -> tuple[bool, str | None, int | None]:
    """Возвращает (прошёл ли, причина отказа, время в пути в минутах)."""
    if not (card.age_min <= fam.child_age <= card.age_max):
        return False, "возраст", None
    if fam.budget_rub is not None and card.price_rub > fam.budget_rub:
        return False, "бюджет", None
    if card.kind == "home":
        return True, None, None
    # День/время относятся к разовому выходу; кружок — регулярный, расписание выбирают отдельно.
    if card.kind == "place" and fam.day is not None and card.days and fam.day not in card.days:
        return False, "день", None
    if card.kind == "place" and fam.time is not None and card.time_from and card.time_to:
        t = _hhmm(fam.time)
        if not (_hhmm(card.time_from) <= t <= _hhmm(card.time_to)):
            return False, "время", None
    travel = None
    if card.lat is not None and card.lon is not None:
        travel = travel_minutes(fam.district, card.lat, card.lon, fam.transport)
        if travel > fam.travel_limit():
            return False, "расстояние", travel
    return True, None, travel


def apply(cards: list[Card], fam: Family, kinds: set[str] | None = None):
    """Оставляет только подходящие карточки. Возвращает (кандидаты, {card_id: travel_min}, статистика отказов)."""
    passed: list[Card] = []
    travel: dict[str, int | None] = {}
    rejected: dict[str, int] = {}
    for c in cards:
        if kinds and c.kind not in kinds:
            continue
        ok, reason, t = check(c, fam)
        if ok:
            passed.append(c)
            travel[c.id] = t
        else:
            rejected[reason] = rejected.get(reason, 0) + 1
    return passed, travel, rejected
