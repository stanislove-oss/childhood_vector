"""Жёсткие фильтры обычным кодом — без AI.

Если вариант не подходит по возрасту, бюджету, дню/времени или расстоянию,
он исключается до ранжирования. Время в пути может поступать из внешней матрицы.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
import re
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from .routing import UNKNOWN_ROUTE, RouteTimes
from .schema import Card, Family


def _hhmm(s: str) -> int:
    h, m = s.split(":")
    return int(h) * 60 + int(m)


def moscow_today() -> date:
    return datetime.now(ZoneInfo("Europe/Moscow")).date()


def review_problem(card: Card, fam: Family, week_start: date | None = None) -> str | None:
    if card.is_demo or card.kind == "home":
        return None
    # У старых карточек возраст 4–6 и нулевая цена могли появиться из значений по умолчанию.
    required = {"age_min", "age_max", "price_rub", "duration_min"}
    if (not required <= card.model_fields_set or not card.address or not card.days or not card.price_basis
            or card.age_min < 0 or card.age_min > card.age_max or card.price_rub < 0 or card.duration_min <= 0):
        return "неполные условия"
    try:
        for url in (card.source_url, card.terms_url):
            parts = urlsplit(url or "")
            if parts.scheme not in ("http", "https") or not parts.hostname:
                return "нет источника"
        verified = date.fromisoformat(card.verified_at or "")
        until = date.fromisoformat(card.valid_until or "")
        if not all(re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", t or "") for t in (card.time_from, card.time_to)):
            return "неполные условия"
        if card.time_from > card.time_to or not all(0 <= day <= 6 for day in card.days):
            return "неполные условия"
    except ValueError:
        return "неполные условия"
    today = moscow_today()
    if not verified <= today <= until:
        return "вне срока проверки"
    if week_start is not None:
        first = max(today, week_start)
        last = min(until, week_start + timedelta(days=6))
        days = set(card.days)
        if card.kind == "place" and fam.day is not None:
            days.intersection_update([fam.day])
        if not any(first + timedelta(days=(d - first.weekday()) % 7) <= last for d in days):
            return "нет подтверждённого дня на этой неделе"
    return None


def eligibility_problem(card: Card, fam: Family, week_start: date | None = None) -> str | None:
    problem = review_problem(card, fam, week_start)
    if problem:
        return problem
    if not (card.age_min <= fam.child_age <= card.age_max):
        return "возраст"
    if fam.budget_rub is not None and card.price_rub > fam.budget_rub:
        return "бюджет"
    if card.kind == "home":
        return None
    # День/время относятся к разовому выходу; кружок — регулярный, расписание выбирают отдельно.
    if card.kind == "place" and fam.day is not None and card.days and fam.day not in card.days:
        return "день"
    if card.kind == "place" and fam.time is not None and card.time_from and card.time_to:
        t = _hhmm(fam.time)
        if not (_hhmm(card.time_from) <= t <= _hhmm(card.time_to)):
            return "время"
    return None


def check(card: Card, fam: Family, week_start: date | None = None) -> tuple[bool, str | None, int | None]:
    """Проверка одной карточки в автономном режиме, в том числе для бенчмарка."""
    problem = eligibility_problem(card, fam, week_start)
    if problem or card.kind == "home":
        return problem is None, problem, None
    minutes = RouteTimes(fam, "estimate").for_cards([card])[card.id]
    if minutes > fam.travel_limit():
        return False, "расстояние", minutes
    return True, None, minutes


def apply(cards: list[Card], fam: Family, kinds: set[str] | None = None, week_start: date | None = None,
          routes: RouteTimes | None = None):
    """Одинаковый набор допустимых кандидатов для всех методов ранжирования."""
    eligible = []
    rejected: dict[str, int] = {}
    for card in cards:
        if kinds and card.kind not in kinds:
            continue
        problem = eligibility_problem(card, fam, week_start)
        if problem:
            rejected[problem] = rejected.get(problem, 0) + 1
        else:
            eligible.append(card)
    minutes = (routes or RouteTimes(fam, "estimate")).for_cards(eligible)
    passed = []
    travel = {}
    for card in eligible:
        duration = minutes.get(card.id)
        if card.kind != "home" and (duration is None or duration > fam.travel_limit()):
            problem = UNKNOWN_ROUTE if duration is None else "расстояние"
            rejected[problem] = rejected.get(problem, 0) + 1
        else:
            passed.append(card)
            travel[card.id] = duration
    return passed, travel, rejected
