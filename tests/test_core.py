from vector import filters
from vector.catalog import load_cards
from vector.chains import build_plan, load_templates, offer
from vector.pipeline import recommend
from vector.rankers.formula import FormulaRanker
from vector.rankers.llm import LLMRanker, parse_top3
from vector.schema import Card, Family

CARDS = list(load_cards())


def fam(**kw):
    base = dict(child_age=5, district="Зюзино", goal_quality="curiosity")
    base.update(kw)
    return Family(**base)


def test_catalog_is_demo_and_valid():
    assert len(CARDS) >= 50
    assert all(c.is_demo for c in CARDS)
    assert {c.kind for c in CARDS} == {"home", "place", "club"}


def test_filters_age_budget_distance():
    f = fam(budget_rub=500)
    passed, travel, rejected = filters.apply(CARDS, f, {"place"})
    assert all(c.price_rub <= 500 for c in passed)
    assert all(travel[c.id] <= f.travel_limit() for c in passed)
    assert rejected.get("бюджет", 0) > 0 and rejected.get("расстояние", 0) > 0


def test_day_filter_skips_clubs():
    club = next(c for c in CARDS if c.kind == "club" and c.district == "Зюзино")
    wrong_day = next(d for d in range(7) if d not in club.days)
    ok, reason, _ = filters.check(club, fam(day=wrong_day))
    assert ok, reason


def test_recommend_top3_with_reasons():
    rec = recommend(fam(budget_rub=1000, day=5), CARDS, kinds={"place"})
    assert 1 <= len(rec.items) <= 3
    scores = [s.score for s in rec.items]
    assert scores == sorted(scores, reverse=True)
    assert any("любознательность" in r for r in rec.items[0].reasons)


def test_goal_changes_ranking():
    a = recommend(fam(goal_quality="curiosity"), CARDS, kinds={"place"})
    b = recommend(fam(goal_quality="courage"), CARDS, kinds={"place"})
    assert [s.card.id for s in a.items] != [s.card.id for s in b.items]


def test_three_chains_offered_and_built():
    f = fam(budget_rub=1500, day=5)
    assert len(load_templates()) == 3
    offers = offer(f, CARDS)
    assert len(offers) == 3
    plan = build_plan(f, CARDS, "deep")
    assert plan["counts"]["club"] == 1
    assert plan["counts"]["home"] == 20
    first_week_places = [s for s in plan["weeks"][0]["steps"] if s["kind"] == "place"]
    assert len(first_week_places[0]["options"]) == 3


def test_place_not_repeated_as_primary_across_weeks():
    plan = build_plan(fam(budget_rub=3000), CARDS, "balance")
    primaries = [s["options"][0]["card_id"] for w in plan["weeks"] for s in w["steps"] if s["kind"] == "place"]
    assert len(primaries) == len(set(primaries))


def test_parse_top3_filters_invalid_ids():
    top, why = parse_top3('Ответ: {"top3": ["a", "x", "b", "a"], "why": {"a": "ok", "x": "?"}}', {"a", "b", "c"})
    assert top == ["a", "b"] and why == {"a": "ok"}


class FakeClient:
    price_id = "gigachat-lite"

    def chat(self, system, user):
        ids = [line.split("]")[0][1:] for line in user.splitlines() if line.startswith("[")]
        return '{"top3": ["%s"], "why": {}}' % ids[-1], 1000, 100


def test_llm_ranker_with_fallback_and_cost():
    f = fam(budget_rub=1000, day=5)
    cands, travel, _ = filters.apply(CARDS, f, {"place"})
    res = LLMRanker(client=FakeClient(), fallback=FormulaRanker()).rank(f, cands, travel)
    assert res.order[0] == cands[-1].id
    assert len(res.order) == len(cands)
    assert abs(res.cost_rub - 0.0715) < 1e-6  # (1000 + 100) * 0.065 / 1000


def test_card_model_defaults():
    c = Card(id="x", kind="home", title="t", description="d")
    assert c.quality("curiosity") == 0


def test_ranker_factory_falls_back_to_formula(monkeypatch):
    from vector.rankers.factory import get_ranker

    get_ranker.cache_clear()
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    assert get_ranker("formula").name == "formula"
    assert get_ranker("llm").name == "formula"  # нет ключа -> формула
    assert get_ranker("nonsense").name == "formula"
    get_ranker.cache_clear()


def test_catboost_save_load(tmp_path):
    from vector.rankers.catboost_ranker import CatBoostRanker

    f = fam(budget_rub=1500, day=5)
    cands, travel, _ = filters.apply(CARDS, f, {"place"})
    labels = {c.id: (3 - i) for i, c in enumerate(cands[:3])}
    m = CatBoostRanker(iterations=20).fit([(f, cands, travel, labels)])
    m.save(tmp_path / "m.cbm")
    m2 = CatBoostRanker.load(tmp_path / "m.cbm")
    assert m2.rank(f, cands, travel).order == m.rank(f, cands, travel).order


def test_place_without_coordinates_is_rejected_at_load():
    import pytest
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        Card(id="p", kind="place", title="t", description="d")
    Card(id="h", kind="home", title="t", description="d")  # домашней игре координаты не нужны


def test_gigachat_lite_uses_current_endpoint(monkeypatch):
    import httpx
    from vector.rankers.llm import LLMClient

    monkeypatch.setenv("LLM_PROVIDER", "gigachat")
    monkeypatch.setenv("LLM_MODEL", "GigaChat-2")
    monkeypatch.setenv("LLM_API_KEY", "test-key")
    monkeypatch.delenv("LLM_BASE_URL", raising=False)
    urls = []

    def post(url, **kwargs):
        urls.append(url)
        if url.endswith("/oauth"):
            assert kwargs["headers"]["Authorization"] == "Basic test-key"
            body = {"access_token": "test-token", "expires_at": 9999999999000}
        else:
            assert kwargs["headers"]["Authorization"] == "Bearer test-token"
            assert kwargs["json"]["model"] == "GigaChat-2"
            body = {"choices": [{"message": {"content": "ответ"}}],
                    "usage": {"prompt_tokens": 17, "completion_tokens": 3}}
        return httpx.Response(200, request=httpx.Request("POST", url), json=body)

    monkeypatch.setattr(httpx, "post", post)
    assert LLMClient().chat("инструкция", "кандидаты") == ("ответ", 17, 3)
    assert urls == ["https://ngw.devices.sberbank.ru:9443/api/v2/oauth",
                    "https://api.giga.chat/v1/chat/completions"]
