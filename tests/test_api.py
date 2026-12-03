import importlib

import pytest
from fastapi.testclient import TestClient


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "t.db"))
    monkeypatch.setenv("ADMIN_TOKEN", "secret")
    monkeypatch.setenv("VENUE_CATALOG", "demo")
    import app.db
    import app.main

    importlib.reload(app.db)
    importlib.reload(app.main)
    with TestClient(app.main.app) as c:
        yield c


def test_landing_and_waitlist(client):
    r = client.get("/")
    assert r.status_code == 200 and "Вектор детства" in r.text
    assert 'href="/prototype/"' in r.text
    assert client.post("/api/waitlist", json={"email": "bad", "consent": True}).status_code == 422
    assert client.post("/api/waitlist", json={"email": "a@b.ru"}).status_code == 422
    r = client.post("/api/waitlist", json={"email": "A@b.ru", "consent": True, "pain": "Выбрать кружок"})
    assert r.json() == {"ok": True, "new": True}
    assert client.post("/api/waitlist", json={"email": "a@b.ru", "consent": True}).json()["new"] is False
    assert client.get("/api/admin/waitlist.csv?token=wrong").status_code == 403
    csv = client.get("/api/admin/waitlist.csv?token=secret").text
    assert "a@b.ru" in csv and "Выбрать кружок" in csv


def test_core_flow(client):
    assert len(client.get("/api/onboarding").json()) == 3
    uid = client.post("/api/users", json={"child_age": 5, "district": "Отрадное", "goal_quality": "courage"}).json()["user_id"]
    chains = client.get(f"/api/users/{uid}/chains").json()
    assert [c["chain_id"] for c in chains] == ["light", "balance", "deep"]
    assert client.get(f"/api/users/{uid}/plan").status_code == 409
    client.post(f"/api/users/{uid}/chain", json={"chain_id": "balance"})
    plan = client.get(f"/api/users/{uid}/plan").json()
    step = plan["weeks"][0]["steps"][0]
    client.post(f"/api/users/{uid}/steps/done", json={"step_id": step["id"], "card_id": step["card_id"], "liked": True})
    place = next(s for s in plan["weeks"][0]["steps"] if s["kind"] == "place")
    fb = {"step_id": place["id"], "ratings": {place["options"][0]["card_id"]: 5}, "chosen": place["options"][0]["card_id"],
          "skills_useful": 4}
    assert client.post(f"/api/users/{uid}/feedback", json=fb).status_code == 200
    assert client.get(f"/api/users/{uid}/plan").json()["progress"]["done"] == 1

    # повторный вход -> микро-вопрос -> профиль уточняется
    v = client.post(f"/api/users/{uid}/visit").json()
    assert v["visits"] == 2 and v["micro_question"]["id"] == "has_car"
    prof = client.post(f"/api/users/{uid}/answer", json={"question_id": "has_car", "yes": True}).json()["profile"]
    assert prof["transport"] == "car"
    v = client.post(f"/api/users/{uid}/visit").json()
    assert v["micro_question"]["id"] == "budget_1000"
    stats = client.get("/api/admin/stats?token=secret").json()
    assert stats["beta_users"] == 1 and stats["returning_users"] == 1


def test_validation(client):
    assert client.post("/api/users", json={"child_age": 9, "district": "Зюзино", "goal_quality": "courage"}).status_code == 422
    assert client.post("/api/users", json={"child_age": 5, "district": "Марс", "goal_quality": "courage"}).status_code == 422
    assert client.get("/api/users/nope/chains").status_code == 404


def _start(client, chain="balance", district="Зюзино"):
    uid = client.post("/api/users", json={"child_age": 5, "district": district, "goal_quality": "curiosity"}).json()["user_id"]
    client.post(f"/api/users/{uid}/chain", json={"chain_id": chain})
    return uid


def _place_steps(plan):
    return [s for w in plan["weeks"] for s in w["steps"] if s["kind"] == "place"]


def test_plan_is_frozen_when_catalog_changes(client, monkeypatch):
    import app.main as m

    uid = _start(client)
    before = client.get(f"/api/users/{uid}/plan").json()
    top = _place_steps(before)[0]["options"][0]["card_id"]
    # «Саша обновила каталог»: лучшее место исчезло
    reduced = tuple(c for c in m.load_cards() if c.id != top)
    monkeypatch.setattr(m, "load_cards", lambda: reduced)
    after = client.get(f"/api/users/{uid}/plan").json()
    assert after["weeks"] == before["weeks"]  # родитель видит тот же план


def test_chosen_place_is_excluded_from_next_weeks(client):
    uid = _start(client)
    plan = client.get(f"/api/users/{uid}/plan").json()
    w1 = _place_steps(plan)[0]
    second = w1["options"][1]["card_id"]  # родитель выбрал НЕ первый вариант
    client.post(f"/api/users/{uid}/steps/done", json={"step_id": w1["id"], "card_id": second})
    plan = client.get(f"/api/users/{uid}/plan").json()
    later = [o["card_id"] for s in _place_steps(plan)[1:] for o in s["options"]]
    assert second not in later
    first_step = _place_steps(plan)[0]
    assert first_step["done"] and first_step["chosen_card_id"] == second


def test_micro_answer_refreshes_only_unfinished_steps(client):
    uid = _start(client, district="Отрадное")
    plan = client.get(f"/api/users/{uid}/plan").json()
    w1 = _place_steps(plan)[0]
    client.post(f"/api/users/{uid}/steps/done", json={"step_id": w1["id"], "card_id": w1["options"][0]["card_id"]})
    client.post(f"/api/users/{uid}/visit")
    client.post(f"/api/users/{uid}/answer", json={"question_id": "has_car", "yes": True})
    new = client.get(f"/api/users/{uid}/plan").json()
    assert _place_steps(new)[0]["options"] == w1["options"]  # выполненный шаг не изменился
    assert all("на машине" in r for s in _place_steps(new)[1:] for o in s["options"]
               for r in o["reasons"] if "мин" in r)  # остальные пересчитаны под машину


@pytest.fixture()
def reviewed_catalog(monkeypatch, tmp_path):
    import json
    from datetime import datetime
    from pathlib import Path
    from vector import catalog, filters

    monkeypatch.setenv("VENUE_CATALOG", "reviewed")
    source = Path(__file__).parent / "fixtures" / "reviewed_november.json"
    path = tmp_path / "reviewed_venues.json"
    path.write_bytes(source.read_bytes())
    # Демо-каталог домашних занятий загружается из того же каталога.
    (tmp_path / "catalog.json").write_bytes((catalog.DATA / "catalog.json").read_bytes())
    monkeypatch.setattr(catalog, "DATA", tmp_path)
    monkeypatch.setattr(filters, "moscow_now", lambda: datetime(2026, 11, 24, 9))
    return path, json.loads(path.read_text())["cards"][0]


def test_reviewed_museum_visit_then_expiry(client, reviewed_catalog, monkeypatch):
    from datetime import datetime
    from vector import filters

    _, card = reviewed_catalog
    uid = _start(client)
    completed_uid = _start(client)
    step = _place_steps(client.get(f"/api/users/{uid}/plan").json())[0]
    assert [o["card_id"] for o in step["options"]] == [card["id"]]
    option = step["options"][0]
    assert option["source_url"] == card["source_url"] and option["price_rub"] == 600
    assert option["valid_until"] == "2026-11-30" and option["visit_days"] == "сб, вс"
    action = {"step_id": step["id"], "card_id": card["id"]}
    assert client.post(f"/api/users/{completed_uid}/steps/done", json=action).status_code == 200

    monkeypatch.setattr(filters, "moscow_now", lambda: datetime(2026, 12, 1, 9))
    assert all(not s["options"] for s in _place_steps(client.get(f"/api/users/{uid}/plan").json()))
    assert client.post(f"/api/users/{uid}/steps/done", json=action).status_code == 409
    response = client.post(f"/api/users/{uid}/feedback", json={"step_id": step["id"], "chosen": card["id"]})
    assert response.status_code == 409
    assert all(not s["options"] for s in _place_steps(client.get(f"/api/users/{_start(client)}/plan").json()))
    history = _place_steps(client.get(f"/api/users/{completed_uid}/plan").json())[0]
    assert history["done"] and history["chosen_card_id"] == card["id"]


@pytest.mark.parametrize("change", ["withdrawn", "missing_price", "missing_coordinates", "source", "future", "time"])
def test_saved_plan_rechecks_reviewed_source(client, reviewed_catalog, change):
    import json

    path, card = reviewed_catalog
    uid = _start(client)
    if change == "missing_price":
        del card["price_rub"]
    if change == "missing_coordinates":
        del card["lat"]
    if change == "source":
        card["source_url"] = ""
    if change == "future":
        card["verified_at"] = "2026-11-26"
    if change == "time":
        card["time_to"] = "25:00"
    path.write_text(json.dumps({"cards": [] if change == "withdrawn" else [card]}))
    p = client.get(f"/api/users/{uid}/plan").json()
    assert p["counts"]["place"] == 0
    assert all(not s["options"] for s in _place_steps(p))


def test_reviewed_eligibility_before_ranking(reviewed_catalog):
    from datetime import date
    from vector.catalog import load_app_cards
    from vector.filters import check
    from vector.pipeline import recommend
    from vector.schema import Family

    card = next(c for c in load_app_cards() if c.kind == "place")
    fam = Family(child_age=5, district="Зюзино", goal_quality="curiosity", budget_rub=600, day=5, time="17:00")
    assert recommend(fam, [card], week_start=date(2026, 11, 24)).items
    for fields, reason in [({"child_age": 4}, "возраст"), ({"budget_rub": 599}, "бюджет"),
                           ({"day": 0}, "день"), ({"time": "17:01"}, "время")]:
        assert check(card, fam.model_copy(update=fields))[1] == reason
    assert not recommend(fam, [card], week_start=date(2026, 11, 30)).items


def test_updated_review_is_kept_in_completed_history(client, reviewed_catalog):
    import json

    path, card = reviewed_catalog
    uid = _start(client)
    card["price_rub"] = 650
    path.write_text(json.dumps({"cards": [card]}))
    step = _place_steps(client.get(f"/api/users/{uid}/plan").json())[0]
    assert step["options"][0]["price_rub"] == 650
    action = {"card_id": card["id"], "step_id": step["id"]}
    assert client.post(f"/api/users/{uid}/steps/done", json=action).status_code == 200
    path.write_text('{"cards":[]}')
    history = _place_steps(client.get(f"/api/users/{uid}/plan").json())[0]
    assert history["done"] and history["options"][0]["price_rub"] == 650


@pytest.mark.parametrize("liked", [True, False, None])
def test_home_feedback_changes_next_game_only_for_dislike(client, liked):
    uid = _start(client)
    url = f"/api/users/{uid}"
    before = client.get(url + "/plan").json()
    payload = {"step_id": "w1h2", "card_id": "home-01", "liked": liked}
    assert client.post(url + "/steps/done", json=payload).status_code == 200
    after = client.get(url + "/plan").json()
    steps = {s["id"]: s for w in after["weeks"] for s in w["steps"]}
    assert steps["w1h2"]["done"]
    if liked is False:
        change = steps["w1h3"]["adaptation"]
        assert (change["old_title"], change["new_title"]) == ("Звук за ширмой", "Дневник растения")
        assert steps["w1h3"]["card_id"] == "home-12" and steps["w2h1"]["card_id"] == "home-02"
        assert client.post(url + "/steps/done", json={"step_id": "w1h3", "card_id": "home-02"}).status_code == 409
    else:
        assert steps["w1h3"]["card_id"] == "home-02" and "adaptation" not in steps["w1h3"]
    for wk in before["weeks"]:
        for s in wk["steps"]:
            if s["id"] not in ("w1h2", "w1h3", "w2h1"):
                assert steps[s["id"]] == s
    assert client.post(url + "/steps/done", json=payload).status_code == 200
    assert client.get(url + "/plan").json() == after
    assert after["progress"] == {"done": 1, "total": before["progress"]["total"]}


def test_home_feedback_skips_completed_and_ends_at_last_game(client):
    uid = _start(client)
    url = f"/api/users/{uid}"
    for sid, cid in [("w2h1", "home-12"), ("w1h2", "home-01")]:
        assert client.post(url + "/steps/done", json={"step_id": sid, "card_id": cid, "liked": False}).is_success
    plan = client.get(url + "/plan").json()
    assert plan["weeks"][1]["steps"][0]["card_id"] == "home-12"
    assert plan["weeks"][0]["steps"][2]["title"] == "Клад по карте"
    last_home = [s for s in plan["weeks"][-1]["steps"] if s["kind"] == "home"][-1]
    assert client.post(url + "/steps/done", json={"step_id": last_home["id"], "card_id": last_home["card_id"],
                                                 "liked": False}).is_success
    client.post(url + "/chain", json={"chain_id": "balance"})
    fresh = client.get(url + "/plan").json()
    assert fresh["progress"]["done"] == 0 and fresh["weeks"][0]["steps"][2]["title"] == "Звук за ширмой"


def test_duplicate_home_feedback_is_atomic(client):
    from concurrent.futures import ThreadPoolExecutor
    import json

    import app.db

    uid = _start(client)
    url = f"/api/users/{uid}/steps/done"
    payload = {"step_id": "w1h2", "card_id": "home-01", "liked": False}
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda _: client.post(url, json=payload), range(2)))
    assert all(r.is_success for r in responses)
    with app.db.conn() as c:
        rows = c.execute("SELECT payload FROM events WHERE user_id=? AND type='step_done'", (uid,)).fetchall()
    assert len(rows) == 1
    assert json.loads(rows[0]["payload"])["adaptation"]["rule"] == "home_format_v1"


def test_home_feedback_keeps_plan_without_eligible_alternative(client, monkeypatch):
    import app.main as main

    uid = _start(client, chain="light")
    # Единственная более поздняя альтернатива доступна с шести лет.
    cards = [c.model_copy(update={"age_min": 6}) if c.id == "home-12" else c for c in main.load_cards()]
    monkeypatch.setattr(main, "load_cards", lambda: cards)
    url = f"/api/users/{uid}"
    assert client.post(url + "/steps/done", json={"step_id": "w1h2", "card_id": "home-01", "liked": False}).is_success
    next_step = client.get(url + "/plan").json()["weeks"][1]["steps"][0]
    assert next_step["card_id"] == "home-02" and "adaptation" not in next_step


def test_outing_preferences_change_reviewed_plan(client, reviewed_catalog):
    url = f"/api/users/{_start(client)}"
    before = client.get(url + "/plan").json()
    assert before["outing"]["sources"] == {"budget_rub": "unknown", "day": "unknown", "time": "unknown",
                                          "transport": "default", "max_travel_min": "default", "route_origin": "default"}
    assert before["outing"]["travel_limit"] == 40
    assert client.patch(url + "/outing", json={"day": 5, "time": "11:00", "budget_rub": 599}).is_success
    limited = client.get(url + "/plan").json()
    assert limited["counts"]["place"] == 0 and limited["outing"]["sources"]["budget_rub"] == "manual"
    for change, expected in [({"budget_rub": 600}, 1), ({"time": "17:01"}, 0), ({"time": None}, 1),
                             ({"day": 0}, 0), ({"day": 5, "transport": "walk"}, 0), ({"transport": None}, 1)]:
        assert client.patch(url + "/outing", json=change).is_success
        plan = client.get(url + "/plan").json()
        assert plan["counts"]["place"] == expected
    place = _place_steps(plan)[0]
    assert client.post(url + "/steps/done", json={"step_id": place["id"], "card_id": place["options"][0]["card_id"]}).is_success
    assert client.patch(url + "/outing", json={"budget_rub": 0, "max_travel_min": 5}).is_success
    final = client.get(url + "/plan").json()
    assert final["outing"]["budget_rub"] == 0 and final["outing"]["travel_limit"] == 5
    assert _place_steps(final)[0]["done"] and _place_steps(final)[0]["options"] == place["options"]


def test_outing_manual_takes_priority_and_budget_no_stays_unknown(client):
    url = f"/api/users/{_start(client)}"
    assert client.post(url + "/answer", json={"question_id": "budget_1000", "yes": False}).json()["profile"]["budget_rub"] is None
    client.post(url + "/answer", json={"question_id": "weekend", "yes": True})
    assert client.get(url + "/plan").json()["outing"]["sources"]["day"] == "question"
    client.patch(url + "/outing", json={"transport": "walk"})
    client.post(url + "/answer", json={"question_id": "has_car", "yes": True})
    outing = client.get(url + "/plan").json()["outing"]
    assert outing["transport"] == "walk" and outing["sources"]["transport"] == "manual" and outing["travel_limit"] == 25
    client.patch(url + "/outing", json={"transport": None})
    outing = client.get(url + "/plan").json()["outing"]
    assert outing["transport"] == "transit" and outing["sources"]["transport"] == "default"


def test_outing_legacy_and_validation(client):
    from app.outing import outing_details

    p = {"child_age": 5, "district": "Зюзино", "goal_quality": "curiosity", "budget_rub": 500}
    assert outing_details(p, ["budget_1000"])["sources"]["budget_rub"] == "legacy_estimate"
    url = f"/api/users/{_start(client)}"
    for invalid in [{"time": "24:00"}, {"time": "09:2"}, {"budget_rub": -1}, {"day": 7}, {"transport": "bus"},
                    {"max_travel_min": 0}, {"budget_rub": True}, {"goal_quality": "teamwork"}]:
        assert client.patch(url + "/outing", json=invalid).status_code == 422
    assert client.get(url + "/plan").json()["outing"]["budget_rub"] is None


def test_outing_rebuild_failure_preserves_profile_and_plan(client, monkeypatch):
    from vector import chains

    url = f"/api/users/{_start(client)}"
    before = client.get(url + "/plan").json()

    def fail(*args):
        raise RuntimeError("ranker unavailable")

    monkeypatch.setattr(chains, "refresh_plan", fail)
    with pytest.raises(RuntimeError, match="ranker unavailable"):
        client.patch(url + "/outing", json={"budget_rub": 599})
    assert client.get(url + "/plan").json() == before


def test_health_distinguishes_requested_and_loaded_ranker(client, monkeypatch):
    from vector.rankers.factory import get_ranker

    monkeypatch.setenv("RANKER", "hybrid")
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    get_ranker.cache_clear()
    try:
        report = client.get("/health").json()
        assert report["ranker_requested"] == "hybrid"
        assert report["ranker_loaded"] == "formula"
    finally:
        get_ranker.cache_clear()


def test_route_matrix_changes_a_frozen_plan_and_checks_limit(client, reviewed_catalog, monkeypatch):
    import httpx

    uid = _start(client)
    url = f"/api/users/{uid}"
    card_id = reviewed_catalog[1]["id"]
    assert _place_steps(client.get(url + "/plan").json())[0]["options"]
    monkeypatch.setenv("ROUTING_PROVIDER", "yandex")
    monkeypatch.setenv("YANDEX_MATRIX_API_KEY", "test")
    seconds = 25 * 60 + 1
    calls = []

    def get(endpoint, *, params, timeout):
        calls.append(params)
        elements = [{"status": "OK", "duration": {"value": seconds}}]
        return httpx.Response(200, request=httpx.Request("GET", endpoint), json={"rows": [{"elements": elements}]})

    monkeypatch.setattr(httpx, "get", get)
    plan = client.get(url + "/plan").json()
    assert plan["routing_provider"] == "yandex"
    assert _place_steps(plan)[0]["options"][0]["travel_min"] == 26
    assert len(calls) == 1 and calls[0]["origins"] == "55.656,37.592"
    assert client.patch(url + "/outing", json={"max_travel_min": 25, "route_origin": [55.7, 37.5]}).is_success
    assert calls[-1]["origins"] == "55.7,37.5" and calls[-1]["mode"] == "transit"
    assert client.get(url + "/plan").json()["counts"]["place"] == 0
    assert client.post(url + "/steps/done", json={"step_id": "w1p1", "card_id": card_id}).status_code == 409
    seconds = 25 * 60
    assert client.patch(url + "/outing", json={"transport": "walk"}).is_success
    plan = client.get(url + "/plan").json()
    assert calls[-1]["mode"] == "walking" and _place_steps(plan)[0]["options"][0]["travel_min"] == 25
    assert client.patch(url + "/outing", json={"route_origin": [91, 37]}).status_code == 422
    before = len(calls)
    assert client.patch(url + "/outing", json={"budget_rub": 1, "route_origin": None}).is_success
    assert not client.get(url + "/plan").json()["outing"]["route_origin"]
    assert len(calls) == before


def test_unavailable_matrix_recovers_on_next_due_read(client, reviewed_catalog, monkeypatch):
    import json
    import httpx
    from app import db

    monkeypatch.setenv("ROUTING_PROVIDER", "yandex")
    monkeypatch.delenv("YANDEX_MATRIX_API_KEY", raising=False)
    uid = _start(client)
    url = f"/api/users/{uid}/plan"
    plan = client.get(url).json()
    assert plan["counts"]["home"] and not plan["counts"]["place"]
    assert _place_steps(plan)[0]["routes_unknown"] == 1
    monkeypatch.setenv("YANDEX_MATRIX_API_KEY", "test")
    def available(endpoint, **kwargs):
        return httpx.Response(200, request=httpx.Request("GET", endpoint),
                              json={"rows": [{"elements": [{"status": "OK", "duration": {"value": 1200}}]}]})
    monkeypatch.setattr(httpx, "get", available)
    with db.conn() as c:
        stored = json.loads(c.execute("SELECT plan FROM users WHERE id=?", (uid,)).fetchone()[0])
        stored["routing_checked_at"] -= 31
        c.execute("UPDATE users SET plan=? WHERE id=?", (json.dumps(stored), uid))
    restored = _place_steps(client.get(url).json())[0]
    assert not restored["routes_unknown"] and restored["options"][0]["travel_min"] == 20


def test_session_date_and_start_apply_to_new_and_saved_plans(client, reviewed_catalog, monkeypatch):
    import json
    from datetime import datetime
    from vector import filters

    path, card = reviewed_catalog
    card.update(schedule_type="session", event_date="2026-11-28", days=[5], time_from="10:15", time_to="10:15",
                valid_until="2026-12-20")
    path.write_text(json.dumps({"cards": [card]}))
    uid = _start(client)
    url = f"/api/users/{uid}"
    slots = _place_steps(client.get(url + "/plan").json())
    assert slots[0]["options"][0]["event_date"] == "2026-11-28"
    assert not any(s["options"] for s in slots[1:])
    action = {"step_id": slots[0]["id"], "card_id": card["id"]}
    before = datetime(2026, 11, 28, 10, 14, 59)
    monkeypatch.setattr(filters, "moscow_now", lambda: before)
    assert _place_steps(client.get(url + "/plan").json())[0]["options"]
    monkeypatch.setattr(filters, "moscow_now", lambda: before.replace(minute=15, second=0))
    for key in (uid, _start(client)):
        assert not any(s["options"] for s in _place_steps(client.get(f"/api/users/{key}/plan").json()))
    assert client.post(url + "/steps/done", json=action).status_code == 409


@pytest.mark.parametrize("change", [{"review_status": "pending"}, {"review_status": "withdrawn"},
                                    {"schedule_type": "session"}, {"event_date": "2026-11-28"}])
def test_unconfirmed_or_incomplete_session_disappears(client, reviewed_catalog, change):
    import json

    path, card = reviewed_catalog
    uid = _start(client)
    card.update(change)
    path.write_text(json.dumps({"cards": [card]}))
    assert client.get(f"/api/users/{uid}/plan").json()["counts"]["place"] == 0
    assert client.post(f"/api/users/{uid}/feedback", json={"step_id": "w1p1", "chosen": card["id"]}).status_code == 409


def test_changed_conditions_require_new_choice_in_beta(client, reviewed_catalog):
    import json

    path, card = reviewed_catalog
    url = f"/api/users/{_start(client)}"
    def option():
        return _place_steps(client.get(url + "/plan").json())[0]["options"][0]

    version = option()["review_version"]
    card["price_rub"] += 150
    path.write_text(json.dumps({"cards": [card]}))
    latest = option()
    assert latest["price_rub"] == 750 and latest["review_version"] != version
    action = {"step_id": "w1p1", "review_version": version}
    assert client.post(url + "/feedback", json={**action, "chosen": card["id"]}).status_code == 409
    assert client.post(url + "/steps/done", json={**action, "card_id": card["id"]}).status_code == 409
    action["review_version"] = latest["review_version"]
    assert client.post(url + "/steps/done", json={**action, "card_id": card["id"]}).is_success
    card["review_status"] = "withdrawn"
    path.write_text(json.dumps({"cards": [card]}))
    assert option()["price_rub"] == 750


def test_source_hold_blocks_pending_choices_until_editor_releases_them(client, reviewed_catalog, monkeypatch):
    import json
    from datetime import datetime
    import httpx
    from scripts.review_venues import main, report

    path, card = reviewed_catalog
    monkeypatch.setenv("DB_PATH", str(path.parent / "pilot.db"))
    url = f"/api/users/{_start(client)}"
    frozen = f"/api/users/{_start(client)}"
    action = {"step_id": "w1p1", "card_id": card["id"]}
    assert client.post(frozen + "/steps/done", json=action).is_success
    card["source_checks"] = {"source_url": ["программа"], "terms_url": ["600 ₽"]}
    path.write_text(json.dumps({"cards": [card]}))
    page = "<p>программа</p><del>600 ₽</del>"
    transport = httpx.MockTransport(lambda req: httpx.Response(200, text=page))
    with httpx.Client(transport=transport) as web:
        at = datetime(2026, 11, 24, 12)
        assert report([card], at, web, hold=True) == 1
        assert client.get(url + "/plan").json()["counts"]["place"] == 0
        assert client.post(url + "/steps/done", json=action).status_code == 409
        created_during_hold = f"/api/users/{_start(client)}/plan"
        assert client.get(created_during_hold).json()["counts"]["place"] == 0
        assert _place_steps(client.get(frozen + "/plan").json())[0]["options"][0]["price_rub"] == 600
        page = "<p>программа</p><p>600&nbsp;₽</p>"
        assert report([card], at, web, hold=True) == 1  # автоматическая проверка не возвращает карточку
        assert main(["--catalog", str(path), "--release", card["id"]]) == 0
        assert report([card], at, web, hold=True) == 0
        assert client.get(url + "/plan").json()["counts"]["place"] == 1
        assert client.get(created_during_hold).json()["counts"]["place"] == 1


@pytest.mark.parametrize("contents", ["{", '{"cards": {}}', "duplicate"])
def test_broken_catalog_keeps_home_steps_available(client, reviewed_catalog, contents):
    import json

    path, card = reviewed_catalog
    uid = _start(client)
    path.write_text(json.dumps({"cards": [card, card]}) if contents == "duplicate" else contents)
    plan = client.get(f"/api/users/{uid}/plan").json()
    assert plan["counts"]["place"] == 0 and plan["counts"]["home"] > 0


def test_prototype_serves_assets_and_exports_offline(client, tmp_path):
    from scripts.export_prototype import export

    page = client.get("/prototype")
    assert page.status_code == 200 and page.url.path == "/prototype/"
    for name in ("guide.css", "catalog.js", "journey.js", "family.webp", "nunito.ttf"):
        assert client.get("/prototype/" + name).status_code == 200
    target = tmp_path / "prototype.html"
    export(target)
    html = target.read_text()
    assert "data:image/webp;base64," in html and "data:font/ttf;base64," in html
    assert '<script src=' not in html and 'href="./guide.css"' not in html
    assert html.index("const catalog =") < html.index("(function journey()")


def test_account_across_devices_logout_and_stale_write(client):
    from fastapi.testclient import TestClient
    import app.db

    a = TestClient(client.app)
    b = TestClient(client.app)
    other = TestClient(client.app)
    credentials = {"email": "Parent@Example.org", "password": "example passphrase"}
    plan = {"name": "Семья", "done": {}}
    first = a.post("/api/family/register", json={**credentials, "plan": plan})
    assert first.status_code == 201 and "httponly" in first.headers["set-cookie"].lower()
    owner = first.json()["owner"]
    assert b.post("/api/family/login", json={**credentials, "password": "incorrect"}).status_code == 401
    assert b.post("/api/family/login", json={**credentials, "email": "parent@example.org"}).json()["plan"] == plan
    changed = {**plan, "done": {"w1h1": "liked"}}
    update = {"owner": owner, "revision": 1, "plan": changed}
    assert a.put("/api/family/plan", json=update).json() == {"revision": 2}
    assert b.put("/api/family/plan", json=update).status_code == 409
    assert b.get("/api/family/session").json()["plan"] == changed
    assert other.put("/api/family/plan", json=update).status_code == 401
    other.post("/api/family/register", json={**credentials, "email": "other@example.org", "plan": plan})
    assert other.put("/api/family/plan", json=update).status_code == 401
    assert a.post("/api/family/logout", headers={"Origin": "https://unrelated.example"}).status_code == 403
    assert a.post("/api/family/logout").is_success
    assert a.get("/api/family/session").json()["owner"] is None
    assert b.get("/api/family/session").json()["owner"] == owner
    with app.db.conn() as c:
        saved = c.execute("SELECT verifier FROM family_accounts WHERE id=?", (owner,)).fetchone()[0]
        assert isinstance(saved, bytes) and saved != credentials["password"].encode()


def test_beta_profile_belongs_to_signed_in_parent(client):
    from fastapi.testclient import TestClient
    profile = {"district": "Зюзино", "goal_quality": "curiosity", "child_age": 5}
    creds = {"email": "beta@example.org", "password": "long example password"}
    client.post("/api/family/register", json={**creds, "plan": {"name": "Семья"}}).raise_for_status()
    uid = client.post("/api/users", json=profile).json()["user_id"]
    second = TestClient(client.app)
    assert second.get(f"/api/users/{uid}/chains").status_code == 403
    assert second.post(f"/api/users/{uid}/visit").status_code == 403
    assert second.post("/api/family/login", json=creds).json()["beta_uid"] == uid
    assert second.post("/api/users", json=profile).json()["user_id"] == uid
    assert second.get(f"/api/users/{uid}/chains").is_success
    assert second.get("/api/family/session").headers["cache-control"] == "no-store"
