"""Цепочки развития: качество -> ритм -> домашние действия + места -> длительность -> обратная связь.

Цепочка — это шаблон (data/chains.json), который заполняется под конкретную семью:
домашние шаги — по баллу выбранного качества, места — через pipeline.recommend()
(фильтры + ранжирование), т.е. top-3 мест ранжируется ВНУТРИ цепочки.
"""
from __future__ import annotations

import hashlib
import json
import time
from datetime import date, timedelta
from functools import lru_cache

from . import filters
from .catalog import DATA, reviewed_revision
from .pipeline import reasons, recommend
from .rankers import Ranker
from .routing import UNKNOWN_ROUTE, RouteTimes, routing_provider
from .schema import DAYS_RU, QUALITY_RU, Card, Family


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


def _options(rec, provider: str) -> list[dict]:
    options = []
    for item in rec.items:
        option = {**_card_brief(item.card), "travel_min": item.travel_min,
                  "reasons": item.reasons, "score": item.score}
        if provider == "yandex":
            option["route_to"] = [item.card.lat, item.card.lon]
        if not item.card.is_demo:
            option.update(_review_details(item.card))
        options.append(option)
    return options


def _review_details(card: Card) -> dict:
    # Дата очередной сверки может меняться без изменения условий для родителя.
    terms = card.model_dump(mode="json", include={
        "id", "title", "address", "lat", "lon", "age_min", "age_max", "price_rub", "price_basis",
        "days", "time_from", "time_to", "duration_min", "schedule_type", "event_date", "source_url", "terms_url",
    })
    version = hashlib.sha256(json.dumps(terms, sort_keys=True).encode()).hexdigest()
    return {
        "review_version": version,
        "source_url": card.source_url, "terms_url": card.terms_url,
        "verified_at": card.verified_at, "valid_until": card.valid_until,
        "price_basis": card.price_basis, "osm_id": card.osm_id,
        "lat": card.lat, "lon": card.lon, "arrival": card.arrival, "arrival_url": card.arrival_url,
        "event_date": card.event_date.isoformat() if card.event_date else None,
        "visit_days": ", ".join(DAYS_RU[d] for d in card.days),
        "time_from": card.time_from, "time_to": card.time_to,
    }


def _week_start(plan: dict, week: int) -> date:
    return date.fromisoformat(plan["starts_on"]) + timedelta(weeks=week - 1)


def build_plan(fam: Family, cards: list[Card], chain_id: str, ranker: Ranker | None = None,
               routes: RouteTimes | None = None) -> dict:
    routes = routes or RouteTimes(fam, routing_provider())
    t = template(chain_id)
    queue = _home_queue(fam, cards)
    used_places: set[str] = set()
    starts_on = filters.moscow_today()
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
                rec = recommend(fam, cards, ranker, k=3, kinds={kind}, exclude=used_places,
                                week_start=starts_on + timedelta(weeks=w - 1), routes=routes)
                if rec.items:
                    used_places.add(rec.items[0].card.id)
                steps.append({"id": f"w{w}{kind[0]}{i + 1}", "kind": kind, "options": _options(rec, routes.provider),
                              "routes_unknown": rec.rejected.get(UNKNOWN_ROUTE, 0)})
        weeks.append({"week": w, "steps": steps})
    available = [s for wk in weeks for s in wk["steps"] if s["kind"] == "home" or s["options"]]
    counts = {k: sum(s["kind"] == k for s in available) for k in ("home", "place", "club")}
    return {
        "starts_on": starts_on.isoformat(),
        "reviewed_revision": reviewed_revision(cards),
        "routing_provider": routes.provider, "routing_checked_at": int(time.time()),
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


def adapt_next_home(plan: dict, fam: Family, cards: list[Card], completed_id: str, done: dict) -> dict | None:
    """После отрицательного отзыва меняем местами две будущие игры того же плана."""
    homes = [s for week in plan["weeks"] for s in week["steps"] if s["kind"] == "home"]
    index = next(i for i, step in enumerate(homes) if step["id"] == completed_id)
    played = homes[index]
    pending = [s for s in homes[index + 1:] if s["id"] not in done]
    if len(pending) < 2:
        return None
    by_id = {c.id: c for c in cards if c.kind == "home"}
    previous = by_id.get(played["card_id"])
    target = pending[0]
    planned = by_id.get(target["card_id"])
    if (not previous or not previous.play_format or not planned
            or previous.play_format != planned.play_format or not filters.check(planned, fam)[0]):
        return None

    tried = {event["card_id"] for event in done.values()} | {previous.id}
    min_score = max(1, planned.quality(fam.goal_quality))
    for later in pending[1:]:
        candidate = by_id.get(later["card_id"])
        if (not candidate or candidate.id in tried or not candidate.play_format
                or candidate.play_format == previous.play_format or candidate.quality(fam.goal_quality) < min_score
                or not filters.check(candidate, fam)[0] or candidate.duration_min > target["minutes"]
                or planned.duration_min > later["minutes"]):
            continue
        change = {
            "rule": "home_format_v1", "after_step_id": completed_id, "after_title": played["title"],
            "target_step_id": target["id"], "from_step_id": later["id"],
            "old_card_id": planned.id, "new_card_id": candidate.id,
            "old_title": target["title"], "new_title": later["title"],
            "old_format": previous.play_format, "new_format": candidate.play_format,
        }
        # Переносим сохранённые карточки целиком. Номер шага и его длительность принадлежат слоту.
        target_card = dict(target)
        target.update(later, id=target["id"], minutes=target["minutes"], adaptation=change)
        later.update(target_card, id=later["id"], minutes=later["minutes"])
        later.pop("adaptation", None)
        return change
    return None


def refresh_plan(plan: dict, fam: Family, cards: list[Card], done: dict[str, str],
                 ranker: Ranker | None = None) -> dict:
    """Пересобирает только НЕвыполненные выходы/кружки сохранённого плана.

    done — {step_id: card_id, который родитель реально выбрал}.
    Выполненные шаги и домашние игры не трогаем. Из следующих недель исключаем
    места, которые родитель фактически выбрал, а также лучшие варианты предыдущих недель
    (чтобы одно место не стояло первым два раза подряд).
    Вызывается, когда уточнился профиль (микро-вопрос) или выбран вариант в шаге.
    """
    plan.setdefault("starts_on", filters.moscow_today().isoformat())
    routes = RouteTimes(fam, routing_provider())
    used = set(done.values())
    for wk in plan["weeks"]:
        for s in wk["steps"]:
            if s["kind"] == "home":
                continue
            if s["id"] in done:
                continue
            rec = recommend(fam, cards, ranker, k=3, kinds={s["kind"]}, exclude=used,
                            week_start=_week_start(plan, wk["week"]), routes=routes)
            s["options"] = _options(rec, routes.provider)
            s["routes_unknown"] = rec.rejected.get(UNKNOWN_ROUTE, 0)
            if s["options"]:
                used.add(s["options"][0]["card_id"])
    plan.update(routing_provider=routes.provider, routing_checked_at=int(time.time()), reviewed_revision=reviewed_revision(cards))
    return plan


def routes_need_refresh(plan: dict, done: dict) -> bool:
    provider = routing_provider()
    if plan.get("routing_provider", "estimate") != provider:
        return True
    if provider == "estimate":
        return False
    pending = [s for w in plan["weeks"] for s in w["steps"] if s["kind"] != "home" and s["id"] not in done]
    ttl = 30 if any(s.get("routes_unknown") for s in pending) else 600
    return bool(pending) and time.time() - plan.get("routing_checked_at", 0) >= ttl


def check_saved_options(plan: dict, fam: Family, cards: list[Card], done: dict, reviewed: bool):
    """Проверка перед показом или выбором. Снимок выполненного шага хранит историю."""
    current = {c.id: c for c in cards}
    plan.setdefault("starts_on", filters.moscow_today().isoformat())
    for wk in plan["weeks"]:
        for step in wk["steps"]:
            if step["kind"] == "home" or step["id"] in done:
                continue
            visible = []
            for option in step["options"]:
                if option.get("is_demo") and plan.get("routing_provider", "estimate") == "estimate":
                    if not reviewed:
                        visible.append(option)
                    continue
                card = current.get(option["card_id"])
                if card is None or card.kind != step["kind"] or (card.is_demo and reviewed):
                    continue
                if plan.get("routing_provider") == "yandex":
                    if filters.eligibility_problem(card, fam, _week_start(plan, wk["week"])):
                        continue
                    travel = option.get("travel_min")
                    if (travel is None or travel > fam.travel_limit()
                            or option.get("route_to") != [card.lat, card.lon]):
                        continue
                else:
                    ok, _, travel = filters.check(card, fam, _week_start(plan, wk["week"]))
                    if not ok:
                        continue
                if card.is_demo:
                    visible.append(option)
                else:
                    visible.append({**option, **_card_brief(card), **_review_details(card),
                                    "travel_min": travel, "reasons": reasons(card, fam, travel)})
            step["options"] = visible


def offer(fam: Family, cards: list[Card], ranker: Ranker | None = None) -> list[dict]:
    """3 цепочки на выбор (разный ритм для одной цели) — экран после онбординга."""
    out = []
    routes = RouteTimes(fam, routing_provider())
    for t in load_templates():
        plan = build_plan(fam, cards, t["id"], ranker, routes)
        first = next((s for s in plan["weeks"][0]["steps"]), None)
        out.append({k: plan[k] for k in ("chain_id", "title", "tagline", "goal_ru", "weeks_total", "counts", "result")}
                   | {"first_step": first})
    return out
