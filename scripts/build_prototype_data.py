"""Собрать московский справочник и снимок проверенных занятий для прототипа."""
import csv
import json
from pathlib import Path

from vector.catalog import DATA, load_reviewed_cards
from vector.filters import moscow_now, review_record_problem
from vector.chains import build_plan, load_templates
from vector.geo import DISTRICTS, travel_minutes
from vector.rankers.formula import FormulaRanker
from vector.routing import RouteTimes
from vector.schema import QUALITIES, Family


def main():
    now = moscow_now()
    all_cards = load_reviewed_cards()
    cards = [c for c in all_cards if c.kind == "home" or not review_record_problem(c, now)]
    fields = {"id", "kind", "title", "description", "age_min", "age_max", "district",
              "duration_min", "price_rub", "days", "time_from", "time_to", "why",
              "materials", "steps", "qualities", "prep_min", "play_format", "address", "lat", "lon", "osm_id",
              "arrival", "arrival_url", "price_basis", "verified_at", "valid_until", "event_date", "source_url", "terms_url"}
    snapshot = {
        "questions": json.loads((DATA / "questions.json").read_text())["onboarding"],
        "chains": load_templates(),
        "cards": {c.id: c.model_dump(mode="json", include=fields, exclude_none=True) for c in cards},
        "home": {}, "travel": {}, "order": {},
    }
    reviewed_addresses = {c.osm_id: c for c in all_cards
                          if c.review_status == "verified" and c.osm_id and c.address}
    directory = []
    with (DATA / "candidates/moscow.csv").open(encoding="utf-8", newline="") as source:
        for row in csv.DictReader(source):
            reviewed = reviewed_addresses.get(row["osm_id"])
            if not reviewed and not (row["street"].strip() and row["house_number"].strip()):
                continue
            place = {"name": row["name"], "kind": row["category"], "osm_id": row["osm_id"],
                     "lat": float(row["lat"]), "lon": float(row["lon"]),
                     "address": reviewed.address if reviewed else f"Москва, {row['street']}, {row['house_number']}"}
            if reviewed:
                place.update(arrival=reviewed.arrival, arrival_url=reviewed.arrival_url)
            directory.append(place)
    snapshot["directory"] = sorted(directory, key=lambda v: (v["osm_id"] not in reviewed_addresses, v["name"]))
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
