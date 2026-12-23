import json
from datetime import date, datetime, timedelta

import httpx
from fastapi.testclient import TestClient

from app import dashboard, db, leisure
from vector import filters
from vector.rankers.factory import get_ranker

ROOT = "/api/dashboard"
PICK = {"skill": "curiosity", "kind": "place"}


def state(client):
    response = client.get(ROOT)
    response.raise_for_status()
    return response.json()


def action(client, item, name, reasons=None):
    return client.post(ROOT + "/action", json={"item": item, "action": name, "reasons": reasons or []})


def test_launch_consent_uniqueness_and_export(client):
    assert "Скоро запускаемся" in client.get("/").text
    assert "family/app.js" in client.get("/app").text
    assert client.get("/plan").is_success
    entry = {"email": "person@example.com", "source": "=1+1"}
    for consent in (None, False, "true", 1):
        assert client.post("/api/waitlist", json={**entry, "consent": consent}).status_code == 422
    assert client.post("/api/waitlist", json={**entry, "consent": True}).json()["new"]
    assert not client.post("/api/waitlist", json={"email": " PERSON@example.com ", "consent": True}).json()[
        "new"
    ]
    export = "/api/admin/waitlist.csv"
    assert client.get(export).status_code == 403
    response = client.get(export, headers={"Authorization": "Bearer secret"})
    assert response.text.count("person@example.com") == 1 and "'=1+1" in response.text
    assert "consent_at" in response.text and response.text.count("UTC") == 2


def test_rhythm_guest_transfer_and_account_isolation(client, monkeypatch):
    monday = date(2026, 12, 7)
    monkeypatch.setattr(dashboard, "moscow_today", lambda: monday)
    data = state(client)
    assert len(data["games"]) == 15 and all(skill["games"] for skill in data["games"])
    assert len(dashboard.GAME_IDS) == sum(len(s["games"]) for s in data["games"])
    assert action(client, "invalid", "played").status_code == 422
    for _ in range(2):
        action(client, "leaf", "played").raise_for_status()
        action(client, data["suggestion"]["id"], "visited").raise_for_status()
    assert state(client)["game_count"] == 1 and state(client)["visit_count"] == 1
    settings = {**data["settings"], "games": 0}
    client.patch(ROOT + "/settings", json=settings).raise_for_status()
    credentials = {"email": "one@example.org", "password": "testing new profiles"}
    client.post(
        "/api/family/register", json={**credentials, "plan": {"name": "Семья"}, "import_guest": True}
    ).raise_for_status()
    second = TestClient(client.app)
    assert state(second)["played"] == []
    second.post("/api/family/login", json=credentials).raise_for_status()
    assert state(second)["played"] == ["leaf"] and state(second)["settings"] == settings
    client.post("/api/family/logout")
    assert state(client)["game_count"] == 0
    monkeypatch.setattr(dashboard, "moscow_today", lambda: monday + timedelta(days=7))
    assert state(second)["game_count"] == 0 and state(second)["visit_count"] == 1
    monkeypatch.setattr(dashboard, "moscow_today", lambda: monday + timedelta(days=14))
    assert state(second)["visit_count"] == 0


def test_places_and_ratings_are_independent(client):
    state(client)
    places = client.post(ROOT + "/places", json=PICK).json()
    ids = [p["id"] for p in places]
    assert len(set(ids)) == 5
    assert all("transit" in p["minutes"] and "car" in p["minutes"] for p in places)
    for p in places:
        if not p["verified"]:
            assert "price" not in p and "start" not in p
    action(client, ids[0], "starred").raise_for_status()
    assert state(client)["starred"] == [ids[0]]
    client.post(ROOT + "/rating", json={**PICK, "items": ids, "useful": True}).raise_for_status()
    action(client, ids[0], "dismissed", ["far", "time"]).raise_for_status()
    action(client, ids[1], "dismissed").raise_for_status()
    assert state(client)["starred"] == []
    assert not set(ids[:2]).intersection(p["id"] for p in client.post(ROOT + "/places", json=PICK).json())
    with db.conn() as c:
        rows = c.execute("SELECT type,payload FROM events ORDER BY id").fetchall()
    assert [r["type"] for r in rows] == ["starred", "selection_rating", "place_rejected", "place_rejected"]
    assert json.loads(rows[2]["payload"])["reasons"] == ["far", "time"]
    assert json.loads(rows[3]["payload"])["reasons"] == []
    assert client.post(ROOT + "/places", json={**PICK, "skill": "unknown"}).status_code == 422
    clubs = client.post(ROOT + "/places", json={**PICK, "kind": "club"}).json()
    assert clubs and all(p["verified"] or p["category"] in leisure.CLUB_CATEGORIES for p in clubs)


def test_reviewed_first_and_excluded_after_expiry(client, monkeypatch):
    monkeypatch.setattr(filters, "moscow_now", lambda: datetime(2026, 12, 2, 9))
    data = state(client)
    result = client.post(ROOT + "/places", json=PICK).json()
    assert result[0]["verified"] and any(not p["verified"] for p in result)
    settings = data["settings"]
    client.patch(ROOT + "/settings", json={**settings, "budget": 0}).raise_for_status()
    assert not any(p.get("price") for p in client.post(ROOT + "/places", json=PICK).json())
    monkeypatch.setattr(filters, "moscow_now", lambda: datetime(2026, 12, 30, 12))
    assert action(client, result[0]["id"], "starred").status_code == 409
    client.patch(ROOT + "/settings", json={**settings, "limit": 1}).raise_for_status()
    assert client.post(ROOT + "/places", json=PICK).json() == []


def test_origin_is_opt_in_and_can_be_cleared(client, monkeypatch):
    initial = state(client)
    addr = ROOT + "/address"
    local = client.post(addr, json={"query": "Краснобогатырская 87"}).json()
    assert local and local[0]["lat"] > 55
    monkeypatch.setenv("DADATA_TOKEN", "secret")

    def post(url, **args):
        assert args["json"]["query"] == "Тестовая 1" and args["headers"]["Authorization"] == "Token secret"
        return httpx.Response(
            200,
            request=httpx.Request("POST", url),
            json={
                "suggestions": [
                    {"value": "Москва", "data": {"geo_lat": "55.7", "geo_lon": "37.5", "qc_geo": "4"}},
                    {
                        "value": "Тестовая, 1",
                        "data": {"house": "1", "geo_lat": "55.68", "geo_lon": "37.58", "qc_geo": "0"},
                    },
                ]
            },
        )

    monkeypatch.setattr(httpx, "post", post)
    found = client.post(addr, json={"query": "Тестовая 1"}).json()
    assert len(found) == 1 and not state(client)["settings"]["origin"]
    settings = {**initial["settings"], "origin": found[0]}
    assert (
        client.patch(
            ROOT + "/settings", json=settings, headers={"Origin": "https://elsewhere.test"}
        ).status_code
        == 403
    )
    client.patch(ROOT + "/settings", json=settings).raise_for_status()
    assert state(client)["settings"]["origin"] == found[0]
    assert state(client)["suggestion"] != initial["suggestion"]
    client.patch(ROOT + "/settings", json=initial["settings"]).raise_for_status()
    assert state(client)["suggestion"] == initial["suggestion"]

    def fail(*a, **kw):
        raise httpx.ReadTimeout("offline")

    monkeypatch.setattr(httpx, "post", fail)
    assert client.post(addr, json={"query": "Тестовая 1"}).status_code == 503
    assert not state(client)["settings"]["origin"]


def test_address_without_coordinates_resolves_only_selected_house(client, monkeypatch):
    state(client)
    monkeypatch.setenv("DADATA_TOKEN", "test-key")
    address = ROOT + "/address"
    label = "г Москва, ул Вавилова, д 57"
    full = "117292, " + label
    calls = []

    def post(url, **args):
        body = args["json"]
        assert args["headers"]["Authorization"] == "Token test-key"
        assert body["to_bound"] == {"value": "house"} and len(body["locations"]) == 2
        calls.append((body["query"], body["count"]))
        if body["count"] == 5:
            rows = [
                {"value": "Москва", "unrestricted_value": "Москва", "data": {}},
                {
                    "value": label + ", кв 1",
                    "unrestricted_value": full + ", кв 1",
                    "data": {"house": "57", "flat": "1"},
                },
                {"value": "Другой дом", "unrestricted_value": "Другой дом", "data": {"house": "1"}},
                {
                    "value": label,
                    "unrestricted_value": full,
                    "data": {"house": "57", "geo_lat": None, "geo_lon": None, "qc_geo": None},
                },
            ]
        else:
            rows = [
                {
                    "value": label,
                    "unrestricted_value": full,
                    "data": {"house": "57", "geo_lat": "55.69", "geo_lon": "37.56", "qc_geo": "0"},
                }
            ]
        return httpx.Response(200, request=httpx.Request("POST", url), json={"suggestions": rows})

    monkeypatch.setattr(httpx, "post", post)
    choices = client.post(address, json={"query": "Вавилова 57"}).json()
    assert calls == [("Вавилова 57", 5)]
    assert len(choices) == 2 and choices[1] == {"label": label, "unrestricted_value": full}
    assert client.patch(ROOT + "/settings", json={"origin": choices[1]}).status_code == 422
    result = client.post(address + "/resolve", json={"unrestricted_value": choices[1]["unrestricted_value"]})
    assert result.json() == {"label": label, "lat": 55.69, "lon": 37.56}
    assert calls == [("Вавилова 57", 5), (full, 1)]
    assert state(client)["settings"]["origin"] is None
    client.patch(ROOT + "/settings", json={"origin": result.json()}).raise_for_status()
    assert state(client)["settings"]["origin"] == result.json()


def test_unresolved_house_keeps_previous_origin(client, monkeypatch):
    state(client)
    saved = {"label": "Исходный адрес", "lat": 55.7, "lon": 37.6}
    client.patch(ROOT + "/settings", json={"origin": saved}).raise_for_status()
    endpoint = ROOT + "/address/resolve"
    choice = {"unrestricted_value": "Москва, ул Вавилова, д 57"}
    assert client.post(endpoint, json=choice).status_code == 409
    monkeypatch.setenv("DADATA_TOKEN", "test-key")
    data = {"house": "57", "geo_lat": "55.69", "geo_lon": "37.56", "qc_geo": "0"}
    item = {**choice, "value": choice["unrestricted_value"], "data": data}

    def post(url, **kwargs):
        return httpx.Response(200, request=httpx.Request("POST", url), json={"suggestions": rows})

    monkeypatch.setattr(httpx, "post", post)
    for rows in [
        [],
        [{**item, "unrestricted_value": "Москва, ул Вавилова, д 59"}],
        [{**item, "data": {**data, "qc_geo": "2"}}],
        [{**item, "data": {**data, "flat": "1"}}],
        [{**item, "data": {**data, "geo_lon": None}}],
        [{**item, "data": {**data, "region_fias_id": "other-region"}}],
    ]:
        assert client.post(endpoint, json=choice).status_code == 422

    def offline(*args, **kwargs):
        raise httpx.ReadTimeout("offline")

    monkeypatch.setattr(httpx, "post", offline)
    assert client.post(endpoint, json=choice).status_code == 503
    assert state(client)["settings"]["origin"] == saved


def test_model_only_reorders_valid_ids_without_private_data(client, monkeypatch):
    monkeypatch.setattr(filters, "moscow_now", lambda: datetime(2026, 12, 30, 12))
    initial = state(client)
    settings = {**initial["settings"], "origin": {"lat": 55.656, "lon": 37.592, "label": "Личный адрес"}}
    client.patch(ROOT + "/settings", json=settings).raise_for_status()
    first = client.post(ROOT + "/places", json=PICK).json()
    for k, v in {
        "RANKER": "hybrid",
        "LLM_PROVIDER": "openai_compat",
        "LLM_MODEL": "example",
        "LLM_BASE_URL": "https://example.org/v1",
        "LLM_API_KEY": "test",
    }.items():
        monkeypatch.setenv(k, v)

    def post(url, **args):
        payload = json.dumps(args["json"], ensure_ascii=False)
        assert "Личный адрес" not in payload and "55.656" not in payload
        return httpx.Response(
            200,
            request=httpx.Request("POST", url),
            json={"choices": [{"message": {"content": '{"ids":[2,2,-1,9000]}'}}]},
        )

    monkeypatch.setattr(httpx, "post", post)
    get_ranker.cache_clear()
    try:
        new = client.post(ROOT + "/places", json=PICK).json()
        assert new[0] == first[2] and len({p["id"] for p in new}) == 5

        def fail(*args, **kw):
            raise httpx.ReadTimeout("temporarily unavailable")

        monkeypatch.setattr(httpx, "post", fail)
        assert client.post(ROOT + "/places", json=PICK).json() == first
        monkeypatch.setattr(filters, "moscow_now", lambda: datetime(2026, 12, 2, 9))
        assert client.post(ROOT + "/places", json=PICK).json()[0]["verified"]
    finally:
        get_ranker.cache_clear()


def test_selection_explains_missing_skill_and_filters_separately(client, monkeypatch):
    monkeypatch.setattr(filters, "moscow_now", lambda: datetime(2026, 12, 23, 12))
    settings = {**state(client)["settings"], "confirmed": True}
    client.patch(ROOT + "/settings", json=settings).raise_for_status()
    path = ROOT + "/selection"
    result = client.post(path, json={**PICK, "skill": "control"}).json()
    assert result["empty_state"] == "skill" and "Самоконтроль" in result["reason"]
    assert not result["selection_id"] and len(result["places"]) == 5
    assert not any(p["verified"] for p in result["places"])
    other = client.post(path, json=PICK).json()
    assert other["empty_state"] is None and other["places"][0]["verified"]
    client.patch(ROOT + "/settings", json={**settings, "budget": 0}).raise_for_status()
    excluded = client.post(path, json=PICK).json()
    assert excluded["empty_state"] == "filters" and "бюджет" in excluded["reason"]
    monkeypatch.setattr(filters, "moscow_now", lambda: datetime(2026, 12, 30, 12))
    assert client.post(path, json=PICK).json()["empty_state"] == "catalog"
