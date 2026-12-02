"""Расчёт технической стоимости для юнит-экономики (передаётся Ивану).

Считает по РЕАЛЬНЫМ промптам из бенчмарка (20 профилей), сколько токенов уходит на запрос,
и переводит в рубли по тарифам из data/llm_prices.json.

Допущения (явно, чтобы их можно было оспорить):
  - 1 токен ≈ 2,5 символа русского текста (консервативно; точное число даст API в usage);
  - ответ модели ≈ 120 токенов (JSON с 3 id и тремя короткими объяснениями);
  - офлайн-разметка 1 карточки: промпт с матрицей качеств ≈ 1100 токенов, ответ ≈ 200 токенов;
  - запросов ранжирования на активного пользователя в месяц: 5 / 10 / 30 (сценарии).

Запуск: python -m bench.cost
"""
from __future__ import annotations

import argparse
import json
import statistics

from vector.rankers.formula import FormulaRanker
from vector.rankers.llm import PRICES, SYSTEM_PROMPT, price_rub, ranking_prompt

from .common import RESULTS, groups

CHARS_PER_TOKEN = 2.5
OUT_TOKENS = 120
TAG_IN, TAG_OUT = 1100, 200
SCENARIOS = [5, 10, 30]


def prompt_tokens(fam, cands, travel) -> int:
    text = SYSTEM_PROMPT + ranking_prompt(fam, cands, travel)
    return int(len(text) / CHARS_PER_TOKEN)


def main():
    parser = argparse.ArgumentParser(description="Оценка стоимости ранжирования на профилях НИР")
    parser.add_argument("--shortlist", action="store_true", help="напечатать смету для нового сравнения моделей")
    args = parser.parse_args()
    G = groups()
    formula = FormulaRanker()
    full = [prompt_tokens(f, c, t) for _, f, c, t in G]
    short = []
    for _, f, c, t in G:
        top10 = set(formula.rank(f, c, t).order[:10])
        short.append(prompt_tokens(f, [x for x in c if x.id in top10], t))
    tin_llm, tin_hyb = statistics.mean(full), statistics.mean(short)
    if args.shortlist:
        print(f"Тарифы на {PRICES['shortlist_date']}. Профилей {len(G)}. Оценка токенов на запрос:")
        print(f"вход {tin_llm:.0f} (все места) / {tin_hyb:.0f} (до 10 мест), выход {OUT_TOKENS}.")
        print("| Модель | Прямой запрос, ₽ | Гибрид, ₽ | Два прогона по всем профилям, ₽ |")
        print("|---|---:|---:|---:|")
        for price_id, tariff in PRICES["shortlist"].items():
            direct = price_rub(price_id, tin_llm, OUT_TOKENS)
            hybrid = price_rub(price_id, tin_hyb, OUT_TOKENS)
            print(f"| {tariff['name']} | {direct:.3f} | {hybrid:.3f} | {(direct + hybrid) * len(G):.2f} |")
        print(f"Сценарный курс {PRICES['usd_rub']:g} ₽/USD. Только расход токенов, без минимального платежа.")
        return

    rows = []
    for model in PRICES["models"]:
        llm = price_rub(model, tin_llm, OUT_TOKENS)
        hyb = price_rub(model, tin_hyb, OUT_TOKENS)
        tag = price_rub(model, TAG_IN, TAG_OUT)
        rows.append({"model": model, "llm_rub": llm, "hybrid_rub": hyb, "tag_card_rub": tag,
                     **{f"user_month_{n}": llm * n for n in SCENARIOS}})

    md = ["# Техническая стоимость ранжирования (для юнит-экономики)", "",
          f"Средний промпт LLM по 20 профилям: ≈{tin_llm:.0f} токенов на вход (все кандидаты), "
          f"≈{tin_hyb:.0f} для гибрида (top-10), ответ ≈{OUT_TOKENS} токенов.",
          f"Тарифы: data/llm_prices.json (собраны 31.10.2026, курс USD = {PRICES['usd_rub']} ₽; сверить перед защитой).", "",
          "## Онлайн: стоимость одного запроса ранжирования", "",
          "| Модель | LLM, ₽/запрос | Гибрид, ₽/запрос | ₽/польз./мес (5 запр.) | (10 запр.) | (30 запр.) |",
          "|---|---|---|---|---|---|"]
    for r in rows:
        md.append(f"| {r['model']} | {r['llm_rub']:.3f} | {r['hybrid_rub']:.3f} | {r['user_month_5']:.2f} | "
                  f"{r['user_month_10']:.2f} | {r['user_month_30']:.2f} |")
    md += ["| formula / CatBoost | 0 | — | 0 | 0 | 0 |", "",
           "Формула и CatBoost работают на нашем сервере: отдельной платы за запрос нет, "
           "стоимость входит в аренду сервера (фиксированный расход).", "",
           "## Офлайн: разметка каталога качествами (LLM один раз на карточку)", "",
           "| Модель | ₽ за 1 карточку | ₽ за 100 карточек | ₽ за 1000 карточек |", "|---|---|---|---|"]
    for r in rows:
        md.append(f"| {r['model']} | {r['tag_card_rub']:.3f} | {r['tag_card_rub'] * 100:.1f} | {r['tag_card_rub'] * 1000:.0f} |")
    md += ["", "## Вывод для юнит-экономики", "",
           "- Если в MVP идёт формула/CatBoost, переменная стоимость AI на пользователя ≈ 0 ₽; "
           "AI-расход — только разовая разметка новых карточек.",
           "- Если в MVP идёт LLM онлайн — в юнит-экономику закладывается «₽/польз./мес» из таблицы выше "
           "для выбранной модели и сценария активности.",
           "- Цифры — оценка по размеру промптов; после подключения ключа API бенчмарк запишет фактические токены (usage)."]
    RESULTS.mkdir(parents=True, exist_ok=True)
    (RESULTS / "cost.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    (RESULTS / "cost.json").write_text(json.dumps({"tokens_in_llm": tin_llm, "tokens_in_hybrid": tin_hyb, "rows": rows},
                                                  ensure_ascii=False, indent=1), encoding="utf-8")
    print("\n".join(md))


if __name__ == "__main__":
    main()
