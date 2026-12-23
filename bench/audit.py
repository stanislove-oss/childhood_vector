"""Проверки без экспертных меток. Запуск из корня: python -m bench.audit."""

import csv
import json
import random
from datetime import datetime
from statistics import mean
from unittest.mock import patch

from app import games
from vector import filters
from vector.catalog import load_reviewed_cards
from vector.rankers.formula import FormulaRanker
from vector.schema import Family

from .common import RESULTS, groups
from .metrics import percentile

OUT = RESULTS / "audit"


def write_csv(path, rows):
    with path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=rows[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def paired(deltas, repeats=10000):
    """Ресемплируем профили, а не строки карточек."""
    rng = random.Random(20261223)
    draws = [mean(rng.choices(deltas, k=len(deltas))) for _ in range(repeats)]
    return [round(x, 5) for x in (mean(deltas), percentile(draws, 2.5), percentile(draws, 97.5))]


def controls():
    # Состояние источника на дату аудита, фиксированные московские часы.
    base = next(c for c in load_reviewed_cards() if c.id == "darwin-labels-dec26-27")
    fam = Family(
        child_age=5, district="Зюзино", goal_quality="curiosity", day=5, time="11:00", budget_rub=600
    )
    cases = [
        ("проходит", {}, {}, None),
        ("граница возраста и часа", {}, {"child_age": 6, "time": "17:00"}, None),
        ("программа закрыта", {"review_status": "withdrawn"}, {}, "снято с публикации"),
        ("нет подтверждения", {"review_status": "pending"}, {}, "ожидает сверки"),
        ("просрочено", {"valid_until": "2026-12-22"}, {}, "вне срока проверки"),
        ("проверка в будущем", {"verified_at": "2026-12-25"}, {}, "вне срока проверки"),
        ("источник отсутствует", {"source_url": None}, {}, "нет источника"),
        ("нет состава билета", {"price_basis": None}, {}, "неполные условия"),
        ("нет часов", {"time_from": None}, {}, "неполные условия"),
        ("дошкольник младше", {}, {"child_age": 4}, "возраст"),
        ("старше", {}, {"child_age": 7}, "возраст"),
        ("выше лимита на рубль", {}, {"budget_rub": 599}, "бюджет"),
        ("только бесплатно", {}, {"budget_rub": 0}, "бюджет"),
        ("другой день", {}, {"day": 4}, "день"),
        ("раньше на минуту", {}, {"time": "09:59"}, "время"),
        ("позже на минуту", {}, {"time": "17:01"}, "время"),
        ("далеко", {}, {"max_travel_min": 1}, "расстояние"),
        (
            "устаревший сеанс",
            {
                "schedule_type": "session",
                "event_date": datetime(2026, 12, 19).date(),
                "days": [5],
                "time_to": "10:00",
            },
            {},
            "сеанс начался",
        ),
    ]
    rows = []
    with patch.object(filters, "moscow_now", return_value=datetime(2026, 12, 23, 10)):
        for name, card, user, want in cases:
            ok, reason, _ = filters.check(base.model_copy(update=card), fam.model_copy(update=user))
            rows.append(
                {
                    "case": name,
                    "expected": want or "допуск",
                    "actual": reason or "допуск",
                    "correct": int(want == reason and ok == (want is None)),
                }
            )
    return rows


def continuation():
    rows = []
    for skill in games.SKILLS:
        for game in skill["games"]:
            k = game["id"]
            regular = games.next_game({k}, k)["id"]
            new = games.next_game({k}, k, "shorter")["id"]
            alternatives = [g for g in skill["games"] if g["minutes"] < game["minutes"]]
            ok = (
                new != k
                and games.CARDS[new]["skill_id"] == skill["id"]
                and (
                    games.CARDS[new]["minutes"] == min(g["minutes"] for g in alternatives)
                    if alternatives
                    else new == regular
                )
            )
            rows.append(
                {
                    "game": k,
                    "minutes": game["minutes"],
                    "default_next": regular,
                    "request_shorter": new,
                    "next_minutes": games.CARDS[new]["minutes"],
                    "available": int(bool(alternatives)),
                    "changed": int(regular != new),
                    "correct": int(ok),
                }
            )
    return rows


def comparison():
    pairs, profiles = [], []
    for pid, fam, cards, travel in groups():
        ids = [c.id for c in cards]
        if set(ids) != set(travel):
            raise ValueError(f"Изменились ограничения для {pid}, нужна новая версия среза")
        ranks = FormulaRanker().rank(fam, cards, travel).order
        near = sorted(ids, key=lambda k: (travel[k], k))
        strong = {c.id for c in cards if c.quality(fam.goal_quality) >= 3}
        for c in cards:
            pairs.append(
                {
                    "profile": pid,
                    "card": c.id,
                    "quality": fam.goal_quality,
                    "level": c.quality(fam.goal_quality),
                    "minutes": travel[c.id],
                    "cost": c.price_rub,
                    "eligible": int(filters.check(c, fam)[0]),
                    "goal_ge_3": int(c.id in strong),
                    "nearest_rank": near.index(c.id) + 1,
                    "formula_rank": ranks.index(c.id) + 1,
                }
            )
        profiles.append(
            {
                "profile": pid,
                "n": len(cards),
                "random_overlap": 3 / len(cards),
                "random_proxy": len(strong) / len(cards),
                "nearest_proxy": len(strong.intersection(near[:3])) / 3,
                "formula_proxy": len(strong.intersection(ranks[:3])) / 3,
                "formula_nearest_overlap": len(set(near[:3]).intersection(ranks[:3])) / 3,
            }
        )
    return pairs, profiles


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    pairs, profiles = comparison()
    checks, steps = controls(), continuation()
    for name, rows in (
        ("constraints", checks),
        ("continuation", steps),
        ("pairs", pairs),
        ("profiles", profiles),
    ):
        write_csv(OUT / (name + ".csv"), rows)
    stats = {k: round(mean(p[k] for p in profiles), 5) for k in list(profiles[0])[2:]}
    stats.update(
        profiles=len(profiles),
        eligible=sum(p["eligible"] for p in pairs),
        pairs=len(pairs),
        paired_delta_95=paired([p["formula_proxy"] - p["nearest_proxy"] for p in profiles]),
        cases=len(checks),
        correct=sum(c["correct"] for c in checks),
        prohibited=sum(c["expected"] != "допуск" for c in checks),
        false_admissions=sum(c["expected"] != "допуск" and c["actual"] == "допуск" for c in checks),
        games=len(steps),
        shorter_available=sum(s["available"] for s in steps),
        changed=sum(s["changed"] for s in steps),
        step_correct=sum(s["correct"] for s in steps),
    )
    report = json.dumps(stats, indent=2, ensure_ascii=False)
    print(report)
    (OUT / "technical.json").write_text(report + "\n", encoding="utf-8")
    if not all(r["correct"] for r in checks + steps):
        raise SystemExit("Проверка не пройдена")


if __name__ == "__main__":
    main()
