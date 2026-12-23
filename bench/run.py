"""Шаг 3 бенчмарка: сравнение методов ранжирования на эталоне.

Методы:
  random   — случайный порядок (нижняя граница: что даёт «угадывание»)
  formula  — взвешенная сумма признаков, без ML (baseline)
  catboost — CatBoost YetiRank, кросс-валидация по профилям (обучение на 16, проверка на 4, ×5)
  llm      — LLM выбирает top-3 из всех кандидатов           (нужен LLM_API_KEY)
  hybrid   — формула отбирает top-10, LLM выбирает top-3      (нужен LLM_API_KEY)

Метрики: Precision@3, NDCG@3, p50/p95 задержки (мс), стоимость запроса (₽).
Правило решения (гипотеза Стаса):
  1) хотя бы один метод: P@3 ≥ 0,70, p95 ≤ 5 с, ≤ 1 ₽/запрос;
  2) 5 п.п. — ориентир повторной проверки. Решения о внедрении здесь нет.

Запуск:
  python -m bench.run                 # полный прогон (нужен bench/labeling/reference.json)
  python -m bench.run --latency-only  # только скорость, без эталона
"""
from __future__ import annotations

import argparse
import json
import math
import os
import random
import statistics
import time
from datetime import datetime, timezone
from pathlib import Path

from vector.catalog import load_cards
from vector.filters import apply
from vector.rankers.formula import FormulaRanker

from .common import LABELING, RESULTS, groups
from .metrics import ndcg_at_k, percentile, precision_at_k

THRESH_P3, THRESH_P95_MS, THRESH_COST, MARGIN = 0.70, 5000.0, 1.0, 0.05


def timed(fn, repeats: int):
    times, res = [], None
    for _ in range(repeats):
        t0 = time.perf_counter()
        res = fn()
        times.append((time.perf_counter() - t0) * 1000)
    return res, times


def online_path(ranker, fam, cands, travel, all_cards):
    """То, что реально происходит на сервере: фильтры по всему каталогу + ранжирование кандидатов."""
    apply(all_cards, fam, {"place"})
    return ranker.rank(fam, cands, travel)


class RandomRanker:
    name = "random"

    def __init__(self, seed=0):
        self.rng = random.Random(seed)

    def rank(self, fam, cands, travel):
        from vector.rankers.base import RankResult

        ids = [c.id for c in cands]
        self.rng.shuffle(ids)
        return RankResult(order=ids)


def evaluate(name, rank_fn, G, ref, repeats, all_cards):
    rows = []
    for pid, fam, cands, travel in G:
        res, times = timed(lambda: rank_fn(pid, fam, cands, travel, all_cards), repeats)
        row = {"profile": pid, "top3": res.order[:3], "latency_ms": times, "cost_rub": res.cost_rub,
               "tokens_in": res.tokens_in, "tokens_out": res.tokens_out}
        if ref:
            r = ref["profiles"][pid]
            # При ничьей считаем ожидаемое пересечение по всем равновероятным разрешениям.
            if r.get("disputed"):
                above={cid for cid,v in r["gains"].items() if v>r["cutoff"]}
                edge=set(r["boundary"])
                chosen=set(res.order[:3])
                row["p3"]=(len(above&chosen)+len(edge&chosen)*(3-len(above))/len(edge))/3
            else:
                row["p3"] = precision_at_k(res.order, set(r["top3"]))
            row["ndcg3"] = ndcg_at_k(res.order, r["gains"])
        rows.append(row)
    lat = [t for r in rows for t in r["latency_ms"]]
    summary = {
        "method": name,
        "p50_ms": percentile(lat, 50),
        "p95_ms": percentile(lat, 95),
        "cost_rub": statistics.mean(r["cost_rub"] for r in rows),
        "tokens_in": statistics.mean(r["tokens_in"] for r in rows),
        "tokens_out": statistics.mean(r["tokens_out"] for r in rows),
    }
    if ref:
        summary["P@3"] = statistics.mean(r["p3"] for r in rows)
        summary["NDCG@3"] = statistics.mean(r["ndcg3"] for r in rows)
    return summary, rows


def catboost_cv(G, ref, folds=5, pseudo=False):
    """Возвращает функцию ранжирования, где для каждого профиля используется модель,
    обученная БЕЗ этого профиля (честная оценка на неизвестных семьях)."""
    from vector.rankers.catboost_ranker import CatBoostRanker

    pids = [g[0] for g in G]
    fold_of = {pid: i % folds for i, pid in enumerate(pids)}
    formula = FormulaRanker()

    def labels(pid, fam, cands, travel):
        if pseudo:  # только для замера скорости без эталона
            sc = formula.rank(fam, cands, travel).order[:3]
            return {c: 3 - i for i, c in enumerate(sc)}
        return ref["profiles"][pid]["gains"]

    models = {}
    for f in range(folds):
        train = [(fam, cands, travel, labels(pid, fam, cands, travel)) for pid, fam, cands, travel in G if fold_of[pid] != f]
        models[f] = CatBoostRanker().fit(train)

    def rank_fn(pid, fam, cands, travel, all_cards):
        return online_path(models[fold_of[pid]], fam, cands, travel, all_cards)

    return rank_fn, models


def decide(summaries):
    ok = lambda s: s.get("P@3", 0) >= THRESH_P3 and s["p95_ms"] <= THRESH_P95_MS and s["cost_rub"] <= THRESH_COST  # noqa
    cheap = [s for s in summaries if s["method"] in ("formula", "catboost")]
    smart = [s for s in summaries if s["method"] in ("llm", "hybrid")]
    best_cheap = max(cheap, key=lambda s: s["P@3"])
    lines = []
    any_ok = [s["method"] for s in summaries if ok(s) and s["method"] != "random"]
    lines.append(f"Условие 1 (P@3 ≥ {THRESH_P3}, p95 ≤ {THRESH_P95_MS / 1000:.0f} с, ≤ {THRESH_COST} ₽): "
                 + (f"выполнено для: {', '.join(any_ok)}" if any_ok else "не выполнено ни одним методом"))
    choice = best_cheap
    if smart:
        best_smart = max(smart, key=lambda s: s["P@3"])
        gain = best_smart["P@3"] - best_cheap["P@3"]
        lines.append(f"Лучший дешёвый метод: {best_cheap['method']} (P@3 = {best_cheap['P@3']:.2f}); "
                     f"лучший LLM-метод: {best_smart['method']} (P@3 = {best_smart['P@3']:.2f}); разница {gain * 100:+.1f} п.п.")
        for candidate in sorted(smart, key=lambda s: s["P@3"], reverse=True):
            margin = candidate["P@3"] - best_cheap["P@3"]
            if ok(candidate) and (margin >= MARGIN or math.isclose(margin, MARGIN)):
                choice = candidate
                break
    else:
        lines.append("LLM-ветки не запускались (нет LLM_API_KEY) — решение предварительное, только среди дешёвых методов.")
    lines.append(f"Кандидат для повторной проверки: **{choice['method']}**. Порог 5 п.п. не определяет внедрение.")
    return lines, choice["method"]


def table(summaries, quality=True):
    head = "| Метод | P@3 | NDCG@3 | p50, мс | p95, мс | ₽/запрос |\n|---|---|---|---|---|---|"
    if not quality:
        head = "| Метод | p50, мс | p95, мс | ₽/запрос |\n|---|---|---|---|"
    rows = []
    for s in summaries:
        if quality:
            rows.append(f"| {s['method']} | {s['P@3']:.2f} | {s['NDCG@3']:.2f} | {s['p50_ms']:.2f} | {s['p95_ms']:.2f} | {s['cost_rub']:.3f} |")
        else:
            rows.append(f"| {s['method']} | {s['p50_ms']:.2f} | {s['p95_ms']:.2f} | {s['cost_rub']:.3f} |")
    return head + "\n" + "\n".join(rows)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--latency-only", action="store_true")
    ap.add_argument("--repeats", type=int, default=100)
    ap.add_argument("--llm-repeats", type=int, default=1)
    ap.add_argument("--output-dir", type=Path, default=RESULTS, help="каталог отчётов этого прогона")
    args = ap.parse_args()

    G = groups()
    all_cards = list(load_cards())
    ref = None
    if not args.latency_only:
        path = LABELING / "reference.json"
        if not path.exists():
            raise SystemExit("Нет эталона bench/labeling/reference.json — сначала разметка и python -m bench.aggregate "
                             "(или запустите с --latency-only)")
        ref = json.loads(path.read_text(encoding="utf-8"))
        if len(ref["experts"])!=3 or any(r.get("experts")!=3 or (r.get("disputed") and "boundary" not in r)
                                         for r in ref["profiles"].values()):
            raise SystemExit("Требуется новый полный эталон bench.aggregate")

    formula = FormulaRanker()
    rnd = RandomRanker()
    methods = [
        ("random", lambda pid, f, c, t, a: online_path(rnd, f, c, t, a), args.repeats),
        ("formula", lambda pid, f, c, t, a: online_path(formula, f, c, t, a), args.repeats),
    ]
    cb_fn, models = catboost_cv(G, ref, pseudo=args.latency_only)
    methods.append(("catboost", cb_fn, args.repeats))
    llm = None
    if os.getenv("LLM_API_KEY"):
        from vector.rankers.llm import HybridRanker, LLMClient, LLMRanker

        llm = LLMRanker(client=LLMClient(require_accounting=True), fallback=formula)
        hyb = HybridRanker(formula, llm, n=10)
        methods.append(("llm", lambda pid, f, c, t, a: online_path(llm, f, c, t, a), args.llm_repeats))
        methods.append(("hybrid", lambda pid, f, c, t, a: online_path(hyb, f, c, t, a), args.llm_repeats))

    summaries, details = [], {}
    for name, fn, rep in methods:
        s, rows = evaluate(name, fn, G, ref, rep, all_cards)
        summaries.append(s)
        details[name] = rows
        print(name, {k: (round(v, 3) if isinstance(v, float) else v) for k, v in s.items()})

    args.output_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    configuration = {"finished_at": stamp, "local_repeats": args.repeats, "llm_repeats": args.llm_repeats,
                     "llm": None}
    md = [f"# Результаты бенчмарка ранжирования ({stamp})", ""]
    if llm:
        client = llm.client
        reported = sorted(client.reported_models)
        configuration["llm"] = {"provider": client.provider, "requested_model": client.model,
                                "reported_models": reported, "price_id": client.price_id}
        md += [f"Модель в запросе `{client.model}`, тариф `{client.price_id}`. "
               f"В ответах провайдера — {', '.join(reported) or 'идентификатор отсутствует'}.", ""]
    md.append(f"Профилей: {len(G)}; кандидатов на профиль: {min(len(g[2]) for g in G)}–{max(len(g[2]) for g in G)}; "
              f"повторов для замера скорости: {args.repeats}. Каталог: {len(all_cards)} карточек (демо).")
    md.append("")
    if ref:
        md.append(f"Эталон: {', '.join(ref['experts'])}; средняя согласованность экспертов top-3: {ref['mean_agreement']:.2f}.")
        md.append("")
        md.append(table(summaries))
        md.append("")
        from .audit import paired
        lines, _ = decide(summaries)
        for method,rows in details.items():
            if method=="formula":
                continue
            d,lo,hi=paired([a["p3"]-b["p3"] for a,b in zip(rows,details["formula"],strict=True)])
            lines.append(f"{method} относительно формулы, Δ пересечения: {100*d:+.1f} п.п. (парный бутстрэп 95% [{lo*100:.1f}, {hi*100:.1f}]).")
        lines.append("Разбиение по профилям. Интервалы описывают данный набор сценариев. Для выбора метода нужны новые семьи и отдельное испытание.")
        md += ["## Решение по гипотезе", ""] + [f"- {x}" for x in lines]
        # финальная модель на ВСЕХ профилях — для использования в приложении (RANKER=catboost)
        from vector.rankers.catboost_ranker import CatBoostRanker
        from vector.rankers.factory import MODEL_PATH

        CatBoostRanker().fit([(f, c, t, ref["profiles"][pid]["gains"]) for pid, f, c, t in G]).save(MODEL_PATH)
        md += ["", f"Финальная модель CatBoost сохранена: {MODEL_PATH.name} (включается RANKER=catboost)."]
        imp = models[0].feature_importance()
        md += ["", "## Важность признаков CatBoost (PredictionValuesChange, фолд 1)", ""] + [f"- {k}: {v:.1f}" for k, v in sorted(imp.items(), key=lambda x: -x[1])]
    else:
        md.append("**Режим «только скорость»**: эталонной разметки ещё нет, поэтому качество (P@3) не считается. "
                  "CatBoost для замера обучен на псевдометках формулы — его качество здесь не оценивается.")
        md.append("")
        md.append(table(summaries, quality=False))
    md.append("")
    md.append("Задержка включает фильтры по каталогу и ранжирование, для внешних моделей также вызов API.")
    out = args.output_dir / ("latency.md" if args.latency_only else "results.md")
    out.write_text("\n".join(md) + "\n", encoding="utf-8")
    (args.output_dir / ("latency.json" if args.latency_only else "results.json")).write_text(
        json.dumps({"configuration": configuration, "summaries": summaries, "details": details},
                   ensure_ascii=False, indent=1),
        encoding="utf-8")
    print("->", out)


if __name__ == "__main__":
    main()
