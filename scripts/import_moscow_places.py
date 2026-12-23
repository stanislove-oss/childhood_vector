"""Выгрузка кандидатов из локального снимка OpenStreetMap в границах Москвы."""
import argparse
import csv
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import osmium
import shapely
from shapely.geometry import Point

MOSCOW_RELATION = 102269
CATEGORIES = {
    "amenity": {
        "library": "Библиотека", "theatre": "Театр", "cinema": "Кинотеатр",
        "arts_centre": "Центр искусств", "community_centre": "Общественный центр",
    },
    "tourism": {"museum": "Музей"},
    "leisure": {"park": "Парк"},
}
OUTPUT = Path(__file__).resolve().parents[1] / "data" / "candidates" / "moscow.csv"
FIELDS = ["osm_id", "name", "category", "lat", "lon", "street", "house_number",
          "website", "opening_hours", "source_url"]


def extract(pbf):
    factory = osmium.geom.WKBFactory()
    # Osmium собирает замкнутые линии и мультиполигоны из узлов исходного снимка.
    objects = (osmium.FileProcessor(pbf).with_areas()
               .with_filter(osmium.filter.EntityFilter(osmium.osm.NODE | osmium.osm.AREA))
               .with_filter(osmium.filter.KeyFilter("ISO3166-2", *CATEGORIES)))
    boundary = None
    candidates = []
    for obj in objects:
        tags = obj.tags
        if (obj.is_area() and not obj.from_way() and obj.orig_id() == MOSCOW_RELATION
                and tags.get("ISO3166-2") == "RU-MOW"):
            boundary = shapely.from_wkb(factory.create_multipolygon(obj))
            continue
        name = tags.get("name:ru") or tags.get("name")
        category = next((values[tags[key]] for key, values in CATEGORIES.items()
                         if tags.get(key) in values), None)
        if not name or not category:
            continue
        if obj.is_node():
            point = Point(obj.location.lon, obj.location.lat)
            osm_id = f"node/{obj.id}"
        else:
            osm_type = "way" if obj.from_way() else "relation"
            osm_id = f"{osm_type}/{obj.orig_id()}"
            try:
                geom = shapely.from_wkb(factory.create_multipolygon(obj))
            except RuntimeError as exc:
                print(f"Пропущен объект {osm_id}: {exc}", file=sys.stderr)
                continue
            point = geom.representative_point()
        candidates.append((point, {
            "osm_id": osm_id, "name": name, "category": category,
            "lat": round(point.y, 7), "lon": round(point.x, 7),
            "street": tags.get("addr:street"), "house_number": tags.get("addr:housenumber"),
            "website": tags.get("contact:website") or tags.get("website"),
            "opening_hours": tags.get("opening_hours"),
            "source_url": f"https://www.openstreetmap.org/{osm_id}",
        }))

    if boundary is None or boundary.is_empty or not boundary.is_valid:
        raise ValueError("В снимке отсутствует полная корректная граница Москвы (relation 102269)")
    shapely.prepare(boundary)
    rows = [row for point, row in candidates if boundary.covers(point)]
    if not rows:
        raise ValueError("В границах Москвы не найдено ни одного кандидата")
    return sorted(rows, key=lambda row: row["osm_id"])


def save_csv(rows, output):
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as tmp:
        path = Path(tmp) / output.name
        with path.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, FIELDS, lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
        path.replace(output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pbf", type=Path, help="Файл .osm.pbf со всей Москвой")
    parser.add_argument("--output", type=Path, default=OUTPUT, help="Выходной CSV")
    args = parser.parse_args()
    rows = extract(args.pbf)
    save_csv(rows, args.output)
    print(f"{len(rows)} объектов OSM → {args.output}")


if __name__ == "__main__":
    main()
