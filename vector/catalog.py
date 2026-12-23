from __future__ import annotations

import hashlib
import json
import logging
import os
from collections import Counter
from functools import lru_cache
from pathlib import Path

from pydantic import ValidationError

from . import filters, rubric
from .schema import Card

DATA = Path(__file__).resolve().parents[1] / "data"


@lru_cache
def load_cards(path: str | None = None) -> tuple[Card, ...]:
    p = Path(path) if path else DATA / "catalog.json"
    return tuple(Card(**c) for c in json.loads(p.read_text(encoding="utf-8"))["cards"])


def by_id(cards) -> dict[str, Card]:
    return {c.id: c for c in cards}


def reviewed_venue_mode() -> bool:
    mode = os.getenv("VENUE_CATALOG", "reviewed")
    if mode not in ("reviewed", "demo"):
        raise ValueError(f"Неизвестный VENUE_CATALOG={mode}")
    return mode == "reviewed"


def reviewed_records(path: Path) -> list:
    records = json.loads(path.read_text(encoding="utf-8"))["cards"]
    if not isinstance(records, list):
        raise ValueError("Поле cards должно содержать список")
    return records


def duplicate_review_ids(records: list) -> set[str]:
    ids = Counter(r["id"] for r in records if isinstance(r, dict) and isinstance(r.get("id"), str))
    return {key for key, count in ids.items() if count > 1}


def reviewed_revision(cards: list[Card]) -> str | None:
    if not reviewed_venue_mode():
        return None
    digest = hashlib.sha256()
    now = filters.moscow_now()
    for card in cards:
        if not card.is_demo and card.kind != "home" and not filters.review_record_problem(card, now):
            digest.update(card.model_dump_json(exclude={"source_checks", "source_alerts"}).encode())
            digest.update(b"\n")
    return digest.hexdigest()


def venue_hold_path(card_id: str) -> Path:
    # Один маркер на площадку или сеанс. Изменение одного ID не затирает остальные блокировки.
    root = Path(os.getenv("DATA_DIR", ".")) / "venue-holds"
    return root / hashlib.sha256(card_id.encode()).hexdigest()


def venue_is_held(card_id: str) -> bool:
    try:
        venue_hold_path(card_id).stat()
    except FileNotFoundError:
        return False
    except OSError as exc:
        logging.getLogger(__name__).error("Не удалось прочитать блокировку %s: %s", card_id, exc)
    return True


def load_app_cards() -> tuple[Card, ...]:
    if not reviewed_venue_mode():
        return load_cards()
    return load_reviewed_cards()


def load_reviewed_cards() -> tuple[Card, ...]:
    homes = tuple(c for c in load_cards() if c.kind == "home")
    venues = []
    try:
        records = reviewed_records(DATA / "reviewed_venues.json")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        logging.getLogger(__name__).error("Каталог площадок недоступен: %s", exc)
        return homes
    duplicates = duplicate_review_ids(records)
    if duplicates:
        logging.getLogger(__name__).warning("Повторяющиеся ID площадок: %s", sorted(duplicates))
    for record in records:
        try:
            card = Card.model_validate(record)
        except ValidationError as exc:
            logging.getLogger(__name__).warning("Пропущена некорректная карточка: %s", exc)
            continue
        if not card.is_demo and card.kind != "home" and card.id not in duplicates and not venue_is_held(card.id):
            card.qualities = rubric.assessment(card)
            venues.append(card)
    return homes + tuple(venues)
