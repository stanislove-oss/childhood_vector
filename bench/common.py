from __future__ import annotations

import json
from pathlib import Path

from vector.catalog import DATA, by_id, load_cards
from vector.filters import apply
from vector.schema import Card, Family

BENCH = Path(__file__).resolve().parent
LABELING = BENCH / "labeling"
RESULTS = BENCH / "results"
MAX_CANDIDATES = 12  # больше 12 вариантов человеку размечать тяжело


def load_profiles() -> list[tuple[str, Family]]:
    raw = json.loads((DATA / "profiles.json").read_text(encoding="utf-8"))["profiles"]
    out = []
    for p in raw:
        p = dict(p)
        pid = p.pop("id")
        out.append((pid, Family(**p)))
    return out


def load_candidates() -> dict:
    """Замороженные наборы кандидатов: все методы ранжируют одни и те же варианты."""
    return json.loads((LABELING / "candidates.json").read_text(encoding="utf-8"))


def groups() -> list[tuple[str, Family, list[Card], dict[str, int | None]]]:
    cards = by_id(load_cards())
    profiles = dict(load_profiles())
    cand = load_candidates()["profiles"]
    out = []
    for pid, info in cand.items():
        fam = profiles[pid]
        cs = [cards[i] for i in info["card_ids"]]
        _, travel, _ = apply(cs, fam)
        out.append((pid, fam, cs, travel))
    return out
