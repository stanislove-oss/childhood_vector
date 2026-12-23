"""Версионный каталог. Исторические задания не присваивают отметки новой редакции."""

import json
import re
from pathlib import Path

CONTENT = Path(__file__).parent / "content"
VERSION = "4.2"
legacy = json.loads((CONTENT / "games.json").read_text(encoding="utf-8"))
LEGACY = {g["id"]: g for s in legacy for g in s["games"]}


def build():
    catalog = json.loads((CONTENT / f"catalog-{VERSION}.json").read_text(encoding="utf-8"))
    path = json.loads((CONTENT / "path-v4.json").read_text(encoding="utf-8"))
    by_id = {g["id"]: g for g in catalog["games"]}
    if (
        str(catalog["schema_version"]) != VERSION
        or len(by_id) != len(catalog["games"])
        or len(by_id) != 600
    ):
        raise ValueError("Проверьте редакцию и уникальность ID игр")
    summaries, details = [], {}
    for skill, quality in zip(legacy, path["qualities"], strict=True):
        if skill["title"] != quality["name"] or len(quality["gameIds"]) != 40:
            raise ValueError("Расхождение навыков в схеме и каталоге")
        rows = []
        for key in quality["gameIds"]:
            g = by_id[key]
            if key in details or g["quality_id"] != quality["id"] or not g["family_pilot_eligible"]:
                raise ValueError(f"Проверьте карточку {key}")
            steps = re.split(r"(?m)^\s*\d+\.\s+", g["instructions"])[1:]
            if not steps or not all(s["url"].startswith("https://") for s in g["sources"]):
                raise ValueError(f"Проверьте инструкцию и источники {key}")
            brief = {
                "id": key,
                "title": g["title"],
                "minutes": g["duration_minutes"],
                "summary": g["mechanic_signature"],
            }
            rows.append(brief)
            details[key] = {**g, **brief, "steps": steps, "skill_id": skill["id"], "version": VERSION}
        summaries.append({**skill, "quality_id": quality["id"], "games": rows})
    return summaries, details


SKILLS, CARDS = build()


def next_game(played, previous=None, preference=None, skill_id=None):
    """Следующее занятие объяснимо. Семья выбирает, нужен ли более короткий вариант."""
    last = CARDS.get(previous)
    skill_id = skill_id or (last and last["skill_id"]) or "curiosity"
    pool = [g for g in CARDS.values() if g["skill_id"] == skill_id and g["id"] not in played]
    if not pool:
        return {
            "id": None,
            "reason": "Все 40 игр уже знакомы. Выберите другой навык или повторите любимую игру.",
        }
    if preference == "shorter" and last:
        shorter = [g for g in pool if g["minutes"] < last["minutes"]]
        if shorter:
            best = min(shorter, key=lambda g: g["minutes"])
            return {
                "id": best["id"],
                "reason": f"Вы просили покороче. На эту игру нужно около {best['minutes']} мин вместо {last['minutes']}.",
            }
        return {
            "id": pool[0]["id"],
            "reason": "Более коротких новых игр нет. Вот другой вариант на тот же навык.",
        }
    return {
        "id": pool[0]["id"],
        "reason": "Ещё одна игра на тот же навык."
        if last and last["skill_id"] == skill_id
        else "Начните с этой игры.",
    }
