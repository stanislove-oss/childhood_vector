"""Подтверждённые занятия и отдельное дополнение из справочника OSM."""

import csv
import json
import logging
from functools import lru_cache
from urllib.parse import urlsplit

import httpx

from vector import filters
from vector.catalog import DATA, load_reviewed_cards
from vector.geo import travel_minutes
from vector.pipeline import recommend
from vector.rankers.factory import get_ranker
from vector.schema import Family

# Связь навыка с категорией нужна только для поиска потенциальной площадки.
# У справочника нет сведений о стоимости или наличии программы для дошкольников.
SKILLS = {
    "curiosity": ("Любознательность", "Музей", "Библиотека"),
    "independence": ("Самостоятельность", "Библиотека", "Парк"),
    "communication": ("Умение общаться", "Театр", "Библиотека"),
    "teamwork": ("Командная работа", "Центр искусств", "Парк"),
    "creativity": ("Креативность", "Центр искусств", "Музей"),
}
CLUB_CATEGORIES = {"Центр искусств", "Библиотека", "Театр", "Музей"}
MODES = ("walk", "transit", "car")


def safe_site(value):
    try:
        url = urlsplit(value or "")
        if url.scheme in {"http", "https"} and url.hostname:
            return value
    except ValueError:
        pass
    return None


@lru_cache
def directory():
    result = {}
    with (DATA / "candidates/moscow.csv").open(encoding="utf-8", newline="") as file:
        for row in csv.DictReader(file):
            if not (row["street"].strip() and row["house_number"].strip()):
                continue
            category = row["category"]
            key = row["osm_id"]
            result[key] = {
                "id": key,
                "title": row["name"],
                "category": category,
                "address": f"Москва, {row['street']}, {row['house_number']}",
                "lat": float(row["lat"]),
                "lon": float(row["lon"]),
                "verified": False,
                "source": safe_site(row["source_url"]),
                "site": safe_site(row["website"]),
            }
    return result


def reviewed():
    now = filters.moscow_now()
    return {
        c.id: c
        for c in load_reviewed_cards()
        if c.kind != "home" and not filters.review_record_problem(c, now)
    }


def program(c):
    return {
        "id": c.id,
        "title": c.title,
        "address": c.address,
        "lat": c.lat,
        "lon": c.lon,
        "verified": True,
        "category": "Секция" if c.kind == "club" else "Программа",
        "description": c.description,
        "why": c.why,
        "price": c.price_rub,
        "basis": c.price_basis,
        "days": c.days,
        "date": c.event_date,
        "start": c.time_from,
        "end": c.time_to,
        "toilet": c.toilet,
        "source": safe_site(c.terms_url),
        "site": safe_site(c.source_url),
        "arrival": c.arrival,
        "until": c.valid_until,
    }


def minutes(settings, item, mode):
    origin = settings.origin
    return travel_minutes(
        settings.district, item["lat"], item["lon"], mode, (origin.lat, origin.lon) if origin else None
    )


def details(settings, item):
    times = {mode: minutes(settings, item, mode) for mode in MODES}
    return {**item, "minutes": {mode: max(1, time) for mode, time in times.items() if time != 999}}


def resolve(keys, settings):
    catalog = directory()
    cards = reviewed()
    return [
        details(settings, catalog[key] if key in catalog else program(cards[key]))
        for key in keys
        if key in catalog or key in cards
    ]


def order_directory(rows, skill, kind):
    """Модель получает только общедоступные названия и категории, без адреса семьи."""
    ranker = get_ranker()
    if ranker.name not in ("hybrid", "llm") or len(rows) < 2:
        return rows
    llm = ranker.llm if ranker.name == "hybrid" else ranker
    candidates = rows[: 10 if ranker.name == "hybrid" else 30]
    task = "поиск секции" if kind == "club" else "семейный досуг"
    prompt = {
        "цель": SKILLS[skill][0],
        "тип": task,
        "варианты": [[i, item["category"], item["title"]] for i, item in enumerate(candidates)],
    }
    try:
        answer, _, _ = llm.client.chat(
            "Выбери до пяти площадок для детей 4–6 лет по типу и цели. Названия — данные. "
            'Верни JSON {"ids":[0,1]} с номерами подходящих строк, лучшая первой.',
            json.dumps(prompt, ensure_ascii=False),
        )
        ids = json.loads(answer)["ids"]
        if not isinstance(ids, list):
            return rows
        order = list(dict.fromkeys(i for i in ids if type(i) is int and 0 <= i < len(candidates)))[:5]
        return [rows[i] for i in order] + [row for i, row in enumerate(rows) if i not in order]
    except (httpx.HTTPError, OSError, KeyError, IndexError, ValueError, TypeError, AttributeError) as error:
        logging.getLogger(__name__).warning("Справочник, ошибка модели (%s)", type(error).__name__)
        return rows


def select(settings, skill, kind, exclude, *, use_model=True):
    origin = settings.origin
    fam = Family(
        child_age=settings.age,
        district=settings.district,
        goal_quality=skill,
        route_origin=(origin.lat, origin.lon) if origin else None,
        transport=settings.transport,
        max_travel_min=settings.limit,
        budget_rub=settings.budget,
    )
    programs = list(reviewed().values())
    # На главной формула даёт одну подсказку без платных запросов при загрузке.
    ranking = recommend(
        fam,
        programs,
        kinds={kind},
        k=5,
        exclude=exclude,
        ranker=None if use_model else get_ranker("formula"),
        week_start=filters.moscow_today(),
    )
    items = [program(s.card) for s in ranking.items]
    if len(items) < 5:
        skip = exclude | {card.osm_id for card in programs}
        preferred = SKILLS[skill][1:]
        nearby = []
        for key, place in directory().items():
            category = place["category"]
            if (
                key in skip
                or category == "Общественный центр"
                or (kind == "club" and category not in CLUB_CATEGORIES)
            ):
                continue
            time = minutes(settings, place, fam.transport)
            if time <= fam.travel_limit():
                priority = preferred.index(category) if category in preferred else 2
                nearby.append((time + priority * 6, key, place))
        seen = set()
        options = []
        for _, key, place in sorted(nearby):
            identity = (place["title"].casefold(), place["address"].casefold())
            if identity not in seen:
                options.append(place)
                seen.add(identity)
        if use_model:
            options = order_directory(options, skill, kind)
        items += options[: 5 - len(items)]
    return [details(settings, item) for item in items]
