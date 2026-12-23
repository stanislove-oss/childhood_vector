"""Матрица А. Щегловского v1. Текст основания проверяет редактор, связи и диапазоны — код."""

from .schema import QUALITIES, Card


def supported_score(card: Card, quality: str) -> int | None:
    if quality not in QUALITIES:
        return None
    levels = card.evidence.get(quality, {})
    if quality == "courage" and not (card.safe and card.can_decline):
        levels = {k: v for k, v in levels.items() if k == 0}
    # Ключ 0 требует явной разметки отсутствия поведения при достаточном описании.
    return max(
        (
            level
            for level, quote in levels.items()
            if 0 <= level <= 5 and quote.strip() and quote in card.description
        ),
        default=None,
    )


def assessment(card: Card):
    return {quality: supported_score(card, quality) for quality in QUALITIES}
