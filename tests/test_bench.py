from openpyxl import load_workbook

from bench import aggregate
from bench.common import LABELING, load_candidates
from bench.metrics import ndcg_at_k, pairwise_overlap, percentile, precision_at_k


def test_precision_and_ndcg():
    assert precision_at_k(["a", "b", "c", "d"], {"a", "c", "z"}) == 2 / 3
    assert ndcg_at_k(["a", "b", "c"], {"a": 3, "b": 2, "c": 1}) == 1.0
    assert ndcg_at_k(["c", "b", "a"], {"a": 3, "b": 2, "c": 1}) < 1.0


def test_overlap_and_percentile():
    assert pairwise_overlap([{"a", "b", "c"}, {"a", "b", "c"}]) == 1.0
    assert pairwise_overlap([{"a", "b", "c"}, {"d", "e", "f"}]) == 0.0
    assert percentile([1, 2, 3, 4, 5], 50) == 3


def test_aggregate_borda(tmp_path, monkeypatch):
    """Проверка механики сборки эталона на ИСКУССТВЕННОЙ разметке (только для теста кода)."""
    cand = load_candidates()["profiles"]
    for name, shift in (("A", 0), ("B", 0), ("C", 1)):
        wb = load_workbook(LABELING / "labeling_Стас.xlsx")
        ws = wb["Разметка"]
        for row in ws.iter_rows(min_row=2):
            pid, cid = row[0].value, row[1].value
            if not cid:
                continue
            ids = cand[pid]["card_ids"]
            pos = ids.index(cid) - shift
            if 0 <= pos < 3:
                row[9].value = pos + 1
        wb.save(tmp_path / f"labeling_{name}.xlsx")
    monkeypatch.setattr(aggregate, "LABELING", tmp_path)
    aggregate.main(str(tmp_path))
    import json

    ref = json.loads((tmp_path / "reference.json").read_text(encoding="utf-8"))
    p = ref["profiles"]["P01"]
    ids = cand["P01"]["card_ids"]
    assert p["top3"][0] == ids[0] or p["top3"][0] == ids[1]
    assert set(p["top3"]) <= set(ids[:4])
    assert 0 < ref["mean_agreement"] < 1


def test_blank_is_not_consensus(tmp_path, monkeypatch):
    import pytest
    monkeypatch.setattr(aggregate, "LABELING", tmp_path)
    with pytest.raises(SystemExit, match="Эталон не создан"):
        aggregate.main(str(LABELING))
    assert not (tmp_path / "reference.json").exists()


def test_audit_and_agreement():
    from bench.audit import comparison, controls, continuation
    from bench.suitability import kappa
    assert kappa([["0"] * 3, ["1"] * 3]) == 1
    assert kappa([["1"] * 3]) is None
    assert kappa([["0", "1", "?"]] * 3) < 0
    rows, profiles = comparison()
    assert len(rows) == sum(r["eligible"] for r in rows) == 225
    assert len(profiles) == 20
    assert all(r["correct"] for r in controls() + continuation())


def test_ranker_importance_after_reload(tmp_path):
    """Проверяем полный путь до раздела отчёта без передачи обучающего пула."""
    import math

    from bench.common import groups
    from vector.features import FEATURE_NAMES
    from vector.rankers.catboost_ranker import CatBoostRanker

    synthetic = [
        (family, cards, travel, {c.id: 3 - i for i, c in enumerate(cards[:3])})
        for _, family, cards, travel in groups()[:4]
    ]
    ranker = CatBoostRanker(iterations=6).fit(synthetic)
    path = tmp_path / "test.cbm"
    ranker.save(path)
    importance = CatBoostRanker.load(path).feature_importance()
    assert list(importance) == list(FEATURE_NAMES)
    assert all(math.isfinite(value) for value in importance.values())
    assert math.isclose(sum(importance.values()), 100, rel_tol=1e-6)
