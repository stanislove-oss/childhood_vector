"""Шаг 1 бенчмарка: готовит листы разметки для трёх экспертов.

Для каждого из 20 профилей берём варианты, прошедшие жёсткие фильтры (только места),
перемешиваем (чтобы порядок не подсказывал ответ) и сохраняем:
  bench/labeling/candidates.json          — замороженные наборы кандидатов
  bench/labeling/labeling_<имя>.xlsx      — лист разметки для каждого эксперта

Запуск: python -m bench.make_labeling Иван Саша Стас
"""
from __future__ import annotations

import json
import random
import sys

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation

from vector.catalog import load_cards
from vector.filters import apply
from vector.rankers.llm import describe_family as family_text
from vector.schema import QUALITY_RU

from .common import LABELING, MAX_CANDIDATES, load_profiles

INSTRUCTION = [
    "Как размечать (≈40–60 минут):",
    "1. На листе «Разметка» блоки по профилям семей P01–P20. Профиль описан в серой строке.",
    "2. Все варианты в блоке УЖЕ подходят семье по возрасту, бюджету, дню и расстоянию.",
    "3. Представьте, что вы — эта семья. Выберите 3 лучших варианта и поставьте в колонке «Мой top-3» цифры 1, 2, 3 (1 — лучший).",
    "4. Остальные строки оставьте пустыми. Ровно три цифры в каждом блоке.",
    "5. Главное — цель семьи (качество, которое хотят развивать), затем удобство: время в пути, цена, интересы ребёнка.",
    "6. Размечайте самостоятельно, не советуясь с другими. Расхождения потом обсудим — это и есть часть исследования.",
    "7. Сохраните файл и положите в bench/labeling/filled/ (или пришлите Стасу).",
]


def main(names: list[str]):
    cards = list(load_cards())
    rng = random.Random(2026)
    data = {"_comment": "Наборы кандидатов для бенчмарка (после фильтров, перемешаны)", "profiles": {}}
    for pid, fam in load_profiles():
        cands, travel, rejected = apply(cards, fam, {"place"})
        rng.shuffle(cands)
        cands = cands[:MAX_CANDIDATES]
        data["profiles"][pid] = {
            "description": family_text(fam),
            "card_ids": [c.id for c in cands],
            "travel_min": {c.id: travel[c.id] for c in cands},
            "rejected_by_filters": rejected,
        }
    LABELING.mkdir(parents=True, exist_ok=True)
    (LABELING / "candidates.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    byid = {c.id: c for c in cards}

    for name in names:
        wb = Workbook()
        ws0 = wb.active
        ws0.title = "Инструкция"
        for i, line in enumerate(INSTRUCTION, 1):
            ws0.cell(i, 1, line).font = Font(bold=(i == 1))
        ws0.column_dimensions["A"].width = 130
        ws = wb.create_sheet("Разметка")
        head = ["Профиль", "ID карточки", "Название", "Мин. в пути", "Цена, ₽", "Возраст",
                "Качества (0–5)", "Интересы", "Описание", "Мой top-3 (1/2/3)"]
        ws.append(head)
        for cell in ws[1]:
            cell.font = Font(bold=True)
        dv = DataValidation(type="list", formula1='"1,2,3"', allow_blank=True)
        ws.add_data_validation(dv)
        grey = PatternFill("solid", fgColor="E8E8E8")
        for pid, info in data["profiles"].items():
            ws.append([pid, "", info["description"]])
            for cell in ws[ws.max_row]:
                cell.fill = grey
                cell.font = Font(bold=True)
            for cid in info["card_ids"]:
                c = byid[cid]
                q = ", ".join(f"{QUALITY_RU[k]} {v}" for k, v in c.qualities.items() if v)
                ws.append([pid, cid, c.title, info["travel_min"][cid], c.price_rub, f"{c.age_min}–{c.age_max}",
                           q, ", ".join(c.interests), c.description, None])
                dv.add(ws.cell(ws.max_row, 10))
        for col, w in zip("ABCDEFGHIJ", [8, 11, 48, 10, 9, 9, 45, 22, 60, 16]):
            ws.column_dimensions[col].width = w
        for row in ws.iter_rows(min_row=2):
            for cell in row:
                cell.alignment = Alignment(wrap_text=True, vertical="top")
        ws.freeze_panes = "A2"
        path = LABELING / f"labeling_{name}.xlsx"
        wb.save(path)
        print("->", path)
    sizes = [len(v["card_ids"]) for v in data["profiles"].values()]
    print(f"{len(sizes)} профилей, кандидатов на профиль: min {min(sizes)}, max {max(sizes)}, всего {sum(sizes)} строк")


if __name__ == "__main__":
    main(sys.argv[1:] or ["Иван", "Саша", "Стас"])
