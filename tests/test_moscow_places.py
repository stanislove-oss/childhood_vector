import csv

import pytest

pytest.importorskip("osmium")
pytest.importorskip("shapely")

from scripts.import_moscow_places import extract, save_csv


def test_city_boundary_and_source_ids(tmp_path):
    # Два раздельных участка города, между ними объект за границей.
    nodes = [(1, 1), (2, 1), (2, 2), (1, 2), (4, 1), (5, 1), (5, 2), (4, 2)]
    xml = [f'<node id="{i}" lon="{x}" lat="{y}"/>' for i, (x, y) in enumerate(nodes, 1)]
    for i, x in [(10, 1.5), (11, 3), (12, 4.5)]:
        xml.append(f'<node id="{i}" lon="{x}" lat="1.5"><tag k="name" v="Библиотека"/>'
                   '<tag k="amenity" v="library"/></node>')
    for i, start in [(10, 1), (20, 5)]:
        refs = "".join(f'<nd ref="{n}"/>' for n in [*range(start, start + 4), start])
        xml.append(f'<way id="{i}">{refs}<tag k="name" v="Парк"/><tag k="leisure" v="park"/></way>')
    relation = ('<relation id="102269"><member type="way" ref="10" role="outer"/>'
                '<member type="way" ref="20" role="outer"/><tag k="type" v="boundary"/>'
                '<tag k="boundary" v="administrative"/><tag k="ISO3166-2" v="RU-MOW"/></relation>')
    source = tmp_path / "city.osm"
    source.write_text('<osm version="0.6">' + "".join(xml) + relation + "</osm>", encoding="utf-8")
    rows = extract(source)
    assert [r["osm_id"] for r in rows] == ["node/10", "node/12", "way/10", "way/20"]
    assert rows[0]["source_url"] == "https://www.openstreetmap.org/node/10"
    output = tmp_path / "candidates.csv"
    save_csv(rows, output)
    with output.open(encoding="utf-8", newline="") as stream:
        assert all(row["opening_hours"] == "" for row in csv.DictReader(stream))

    source.write_text('<osm version="0.6">' + "".join(xml) + "</osm>", encoding="utf-8")
    with pytest.raises(ValueError, match="граница Москвы"):
        extract(source)
