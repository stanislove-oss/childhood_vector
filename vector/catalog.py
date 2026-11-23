from __future__ import annotations

import json
import logging
import os
from functools import lru_cache
from pathlib import Path

from pydantic import ValidationError

from .schema import Card

DATA = Path(__file__).resolve().parents[1] / "data"


@lru_cache
def load_cards(path: str | None = None) -> tuple[Card, ...]:
    p = Path(path) if path else DATA / "catalog.json"
    return tuple(Card(**c) for c in json.loads(p.read_text(encoding="utf-8"))["cards"])


def by_id(cards) -> dict[str, Card]:
    return {c.id: c for c in cards}


def reviewed_venue_mode() -> bool:
    mode = os.getenv("VENUE_CATALOG", "demo")
    if mode not in ("reviewed", "demo"):
        raise ValueError(f"Неизвестный VENUE_CATALOG={mode}")
    return mode == "reviewed"


def load_app_cards() -> tuple[Card, ...]:
    if not reviewed_venue_mode():
        return load_cards()
    homes = tuple(c for c in load_cards() if c.kind == "home")
    venues = []
    for record in json.loads((DATA / "reviewed_venues.json").read_text(encoding="utf-8"))["cards"]:
        try:
            card = Card.model_validate(record)
        except ValidationError as exc:
            logging.getLogger(__name__).warning("Пропущена некорректная карточка: %s", exc)
            continue
        if not card.is_demo and card.kind != "home":
            venues.append(card)
    return homes + tuple(venues)
