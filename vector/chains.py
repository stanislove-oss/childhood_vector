"""Цепочки развития: качество -> ритм -> домашние действия + места -> длительность -> обратная связь.

Цепочка — это шаблон (data/chains.json), который заполняется под конкретную семью:
домашние шаги — по баллу выбранного качества, места — через pipeline.recommend()
(фильтры + ранжирование), т.е. top-3 мест ранжируется ВНУТРИ цепочки.
"""
from __future__ import annotations

import json
from functools import lru_cache

from . import filters
from .catalog import DATA
from .pipeline import recommend
from .rankers import Ranker
from .schema import QUALITY_RU, Card, Family


@lru_cache
def load_templates() -> tuple[dict, ...]:
    return tuple(json.loads((DATA / "chains.json").read_text(encoding="utf-8"))["chains"])


def template(chain_id: str) -> dict:
    for t in load_templates():
        if t["id"] == chain_id:
            return t
    raise KeyError(chain_id)


def _home_queue(fam: Family, cards: list[Card]) -> list[Card]:
    home, _, _ = filters.apply(cards, fam, {"home"})
    return sorted(home, key=lambda c: (-c.quality(fam.goal_quality), c.prep_min, c.id))


def _card_brief(c: Card) -> dict:
    return {
        "card_id": c.id,
        "title": c.title,
        "description": c.description,
        "duration_min": c.duration_min,
        "price_rub": c.price_rub,
        "address": c.address,
        "materials": c.materials,
        "prep_min": c.prep_min,
        "steps": c.steps,
        "why": c.why,
        "is_demo": c.is_demo,
    }


def _options(rec) -> list[dict]:
    return [{**_card_brief(s.card), "travel_min": s.travel_min, "reasons": s.reasons, "score": s.score}
            for s in rec.items]


def build_plan(fam: Family, cards: list[Card], chain_id: str, ranker: Ranker | None = None) -> dict:
    t = template(chain_id)
    queue = _home_queue(fam, cards)
    used_places: set[str] = set()
    weeks = []
    hi = 0
    for w in range(1, t["weeks"] + 1):
        steps = []
        for i in range(t["per_week"].get("home", 0)):
            if not queue:
                break
            c = queue[hi % len(queue)]
            hi += 1
            steps.append({"id": f"w{w}h{i + 1}", "kind": "home", "minutes": t.get("minutes_per_home", 15), **_card_brief(c)})
        for kind in ("place", "club"):
            n = t["per_week"].get(kind, 0) + (t.get("once", {}).get(kind, 0) if w == 1 else 0)
            for i in range(n):
                rec = recommend(fam, cards, ranker, k=3, kinds={kind}, exclude=used_places)
                if not rec.items:
                    continue
                used_places.add(rec.items[0].card.id)
                steps.append({"id": f"w{w}{kind[0]}{i + 1}", "kind": kind, "options": _options(rec)})
        weeks.append({"week": w, "steps": steps})
    counts = {k: sum(1 for wk in weeks for s in wk["steps"] if s["kind"] == k) for k in ("home", "place", "club")}
    return {
        "chain_id": t["id"],
        "title": t["title"],
        "tagline": t["tagline"],
        "goal": fam.goal_quality,
        "goal_ru": QUALITY_RU[fam.goal_quality],
        "weeks_total": t["weeks"],
        "result": t.get("result", ""),
        "counts": counts,
        "weeks": weeks,
    }


def refresh_plan(plan: dict, fam: Family, cards: list[Card], done: dict[str, str],
                 ranker: Ranker | None = None) -> dict:
    """Пересобирает только НЕвыполненные выходы/кружки сохранённого плана.

    done — {step_id: card_id, который родитель реально выбрал}.
    Выполненные шаги и домашние игры не трогаем. Из следующих недель исключаем
    места, которые родитель фактически выбрал, а также лучшие варианты предыдущих недель
    (чтобы одно место не стояло первым два раза подряд).
    Вызывается, когда уточнился профиль (микро-вопрос) или выбран вариант в шаге.
    """
    used: set[str] = set()
    for wk in plan["weeks"]:
        for s in wk["steps"]:
            if s["kind"] == "home":
                continue
            if s["id"] in done:
                used.add(done[s["id"]])
                continue
            rec = recommend(fam, cards, ranker, k=3, kinds={s["kind"]}, exclude=used)
            if rec.items:  # если вдруг вариантов не осталось — оставляем прежние
                s["options"] = _options(rec)
            if s["options"]:
                used.add(s["options"][0]["card_id"])
    return plan


def offer(fam: Family, cards: list[Card], ranker: Ranker | None = None) -> list[dict]:
    """3 цепочки на выбор (разный ритм для одной цели) — экран после онбординга."""
    out = []
    for t in load_templates():
        plan = build_plan(fam, cards, t["id"], ranker)
        first = next((s for s in plan["weeks"][0]["steps"]), None)
        out.append({k: plan[k] for k in ("chain_id", "title", "tagline", "goal_ru", "weeks_total", "counts", "result")}
                   | {"first_step": first})
    return out
