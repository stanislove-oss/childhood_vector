"""Независимые оценки всех пар: 1 подходит, 0 не подходит, ? недостаточно данных."""

import csv
import json
from statistics import mean

from .common import LABELING, RESULTS, groups


def kappa(rows):
    """Каппа Флейсса для трёх оценок, включая отдельную категорию неопределённости."""
    labels = ("0", "1", "?")
    observed = mean(sum(r.count(label) * (r.count(label) - 1) for label in labels) / 6 for r in rows)
    expected = sum((sum(r.count(label) for r in rows) / (3 * len(rows))) ** 2 for label in labels)
    return (observed - expected) / (1 - expected) if expected < 1 else None


def read(path, keys):
    values = {}
    with path.open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            k = row["profile"], row["card"]
            if k in values or row["suitable"] not in ("0", "1", "?"):
                raise ValueError(f"Проверьте {path.name}: {k}")
            values[k] = row["suitable"]
    if set(values) != set(keys):
        raise ValueError(f"Неверный набор пар в {path.name}")
    return values


def main():
    keys = [(p, c.id) for p, f, cards, t in groups() for c in cards]
    files = sorted((LABELING / "filled").glob("suitability_*.csv"))
    if len(files) != 3:
        raise SystemExit("Нужны три независимых файла suitability_*.csv")
    raters = [read(file, keys) for file in files]
    rows = {k: [r[k] for r in raters] for k in keys}
    ratings = {k: 1 if r.count("1") >= 2 else 0 if r.count("0") >= 2 else None for k, r in rows.items()}
    output = {
        "fleiss_kappa": kappa(list(rows.values())),
        "pairs": len(keys),
        "unresolved": sum(v is None for v in ratings.values()),
        "methods": {},
    }
    # Предпочтения могут быть ещё не собраны. Тогда доступны только детерминированные порядки.
    path = RESULTS / "results.json"
    if path.exists():
        orders = {
            m: [(r["profile"], cid) for r in reports for cid in r["top3"]]
            for m, reports in json.loads(path.read_text())["details"].items()
        }
    else:
        with (RESULTS / "audit/pairs.csv").open(encoding="utf-8-sig") as file:
            pairs = list(csv.DictReader(file))
        orders = {
            name: [(r["profile"], r["card"]) for r in pairs if int(r[name + "_rank"]) <= 3]
            for name in ("formula", "nearest")
        }
    for name, items in orders.items():
        known = [ratings[k] for k in items if ratings[k] is not None]
        output["methods"][name] = {
            "known": len(known),
            "shown": len(items),
            "suitable": sum(known),
            "suitable_share_known": mean(known) if known else None,
        }
    (RESULTS / "suitability.json").write_text(json.dumps(output, indent=2, allow_nan=False) + "\n")
    print(output)


if __name__ == "__main__":
    main()
