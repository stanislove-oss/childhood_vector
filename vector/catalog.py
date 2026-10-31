from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from .schema import Card

DATA = Path(__file__).resolve().parents[1] / "data"


@lru_cache
def load_cards(path: str | None = None) -> tuple[Card, ...]:
    p = Path(path) if path else DATA / "catalog.json"
    return tuple(Card(**c) for c in json.loads(p.read_text(encoding="utf-8"))["cards"])


def by_id(cards) -> dict[str, Card]:
    return {c.id: c for c in cards}
