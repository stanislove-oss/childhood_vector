"""Шаг 2 бенчмарка: собирает разметку экспертов в эталон.

Читает bench/labeling/filled/*.xlsx (заполненные листы), для каждого профиля:
  - баллы Борда: 1-е место = 3 балла, 2-е = 2, 3-е = 1; сумма по экспертам;
  - эталонный top-3 = три варианта с наибольшей суммой;
  - если на границе top-3 ничья — профиль помечается «спорный» (обсудить командой);
  - согласованность экспертов = средняя доля совпадения их top-3 попарно.
Результат: bench/labeling/reference.json (эталон + градуированные метки для CatBoost).

Запуск: python -m bench.aggregate
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from openpyxl import load_workbook

from .common import LABELING, load_candidates
from .metrics import pairwise_overlap


def read_sheet(path: Path) -> dict[str, dict[str, int]]:
    ws = load_workbook(path, data_only=True)["Разметка"]
    out: dict[str, dict[str, int]] = {}
    for row in ws.iter_rows(min_row=2, values_only=True):
        pid, cid, rank = row[0], row[1], row[9]
        if not pid or not cid or rank in (None, ""):
            continue
        try:
            r = int(rank)
        except (TypeError, ValueError):
            continue
        if r in (1, 2, 3):
            out.setdefault(pid, {})[cid] = r
    return out


def main(folder: str | None = None):
    folder = Path(folder) if folder else LABELING / "filled"
    files = sorted(folder.glob("*.xlsx"))
    if len(files) < 2:
        sys.exit(f"Нужно минимум 2 заполненных листа в {folder}, найдено {len(files)}")
    experts = {f.stem.replace("labeling_", ""): read_sheet(f) for f in files}
    cand = load_candidates()["profiles"]
    ref, problems = {}, []
    for pid, info in cand.items():
        borda: dict[str, int] = {cid: 0 for cid in info["card_ids"]}
        tops = []
        for name, marks in experts.items():
            m = marks.get(pid, {})
            if sorted(m.values()) != [1, 2, 3]:
                problems.append(f"{name}: профиль {pid} размечен некорректно ({m})")
                continue
            tops.append(set(m))
            for cid, r in m.items():
                borda[cid] += 4 - r
        order = sorted(borda, key=lambda c: -borda[c])
        tie = len(order) > 3 and borda[order[2]] == borda[order[3]] and borda[order[2]] > 0
        ref[pid] = {
            "top3": order[:3],
            "gains": {c: v for c, v in borda.items() if v > 0},
            "experts": len(tops),
            "agreement": pairwise_overlap(tops),
            "disputed": tie,
        }
    agree = [r["agreement"] for r in ref.values() if r["experts"] >= 2]
    out = {
        "experts": list(experts),
        "mean_agreement": sum(agree) / len(agree) if agree else None,
        "disputed": [p for p, r in ref.items() if r["disputed"]],
        "profiles": ref,
    }
    (LABELING / "reference.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"Эксперты: {', '.join(experts)}")
    print(f"Средняя согласованность top-3: {out['mean_agreement']:.2f}")
    print(f"Спорные профили (ничья на 3-м месте): {out['disputed'] or 'нет'}")
    for p in problems:
        print("!", p)
    print("->", LABELING / "reference.json")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else None)
