"""Обновить автономный снимок демокаталога: python -m scripts.build_prototype_data."""
import json
from pathlib import Path

from vector.catalog import DATA, load_cards
from vector.chains import build_plan, load_templates
from vector.geo import DISTRICTS, travel_minutes
from vector.rankers.formula import FormulaRanker
from vector.routing import RouteTimes
from vector.schema import QUALITIES, Family


def main():
    cards = list(load_cards())
    fields = {"id", "kind", "title", "description", "age_min", "age_max", "district",
              "duration_min", "price_rub", "days", "time_from", "time_to", "why",
              "materials", "steps", "qualities", "prep_min", "play_format"}
    snapshot = {
        "questions": json.loads((DATA / "questions.json").read_text())["onboarding"],
        "chains": load_templates(),
        "cards": {c.id: c.model_dump(include=fields, exclude_none=True) for c in cards},
        "home": {}, "travel": {}, "order": {},
    }
    ranker = FormulaRanker()
    venues = [c for c in cards if c.kind != "home"]
    for district in DISTRICTS:
        for mode in ("walk", "transit", "car"):
            minutes = {c.id: travel_minutes(district, c.lat, c.lon, mode) for c in venues}
            snapshot["travel"][f"{district}/{mode}"] = minutes
            for quality in QUALITIES:
                fam = Family(child_age=5, district=district, goal_quality=quality, transport=mode)
                snapshot["order"][f"{district}/{mode}/{quality}"] = ranker.rank(fam, venues, minutes).order
    for age in (4, 5, 6):
        for quality in QUALITIES:
            fam = Family(child_age=age, district="Зюзино", goal_quality=quality)
            plan = build_plan(fam, cards, "deep", ranker, RouteTimes(fam, "estimate"))
            snapshot["home"][f"{age}/{quality}"] = [s["card_id"] for week in plan["weeks"]
                                                    for s in week["steps"] if s["kind"] == "home"]
    path = Path(__file__).resolve().parents[1] / "app/static/prototype/catalog.js"
    path.write_text("const catalog = " + json.dumps(snapshot, ensure_ascii=False, separators=(",", ":")) + ";\n")


if __name__ == "__main__":
    main()
