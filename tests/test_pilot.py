from datetime import datetime
from uuid import uuid4

from app import games
from vector import filters
from vector.rubric import assessment
from vector.schema import Card

ROOT = "/api/dashboard"


def test_context_not_name():
    card = Card(
        id="scenario",
        kind="home",
        title="Квест",
        description="Дети сравнивают признаки и согласуют, кто проверит ответ. Можно отказаться.",
        evidence={
            "curiosity": {
                2: "сравнивают признаки",
                3: "Дети сравнивают признаки",
                5: "меняют гипотезу",
            },
            "teamwork": {3: "согласуют, кто проверит ответ"},
            "courage": {2: "Можно отказаться"},
            "creativity": {0: "сравнивают признаки"},
        },
    )
    assert assessment(card) == {
        "curiosity": 3,
        "teamwork": 3,
        "courage": None,
        "creativity": 0,
        "humanity": None,
    }
    card.safe = card.can_decline = True
    assert assessment(card)["courage"] == 2
    card.description = "Музей"
    assert all(level is None for level in assessment(card).values())


def test_sessions_and_continuation(client):
    state = lambda: client.get(ROOT).json()
    data = state()
    assert client.get("/health").json()["games"] == 600
    assert client.get("/favicon.ico").headers["content-type"] == "image/svg+xml"
    assert len({g["id"] for g in games.CARDS.values()}) == 600
    assert all(len(s["games"]) == 40 for s in data["games"])
    assert data["next"]["id"] == "Q01-G01"
    assert client.get(ROOT + "/games/Q01-G01").json()["sources"]
    assert state()["game_count"] == 0
    body = {"item": "Q01-G01", "action": "played", "session_id": str(uuid4()), "preference": "shorter"}
    for _ in range(2):
        client.post(ROOT + "/action", json=body).raise_for_status()
    assert state()["game_count"] == 1
    assert state()["next"]["id"] == "Q01-G03"
    assert client.post(ROOT + "/action", json={**body, "item": "Q01-G02"}).status_code == 409
    body.update(session_id=str(uuid4()), preference="same")
    client.post(ROOT + "/action", json=body).raise_for_status()
    data = state()
    assert data["next"]["id"] == "Q01-G02"
    assert data["game_count"] == 2 and data["played"] == ["Q01-G01"]
    assert data["history"][0]["version"] == "4.2"


def test_split_and_rating(client, monkeypatch):
    monkeypatch.setattr(filters, "moscow_now", lambda: datetime(2026, 12, 23, 12))
    settings = client.get(ROOT).json()["settings"]
    body = {"kind": "place", "skill": "curiosity"}
    pick = lambda: client.post(ROOT + "/selection", json=body)
    assert pick().status_code == 409
    settings.update(confirmed=True, budget=600, day=5, time="11:00", visits_weekly=3)
    client.patch(ROOT + "/settings", json=settings).raise_for_status()
    data = pick().json()
    assert len(data["places"]) == 5
    assert all(p["minutes"].get("walk", 0) < 60 for p in data["places"])
    ids = [i["id"] for i in data["places"] if i["verified"]]
    assert ids == ["darwin-labels-dec26-27"]
    rate = {**body, "selection_id": data["selection_id"], "items": ids, "useful": True}
    assert (
        client.post(ROOT + "/rating", json={**rate, "items": [data["places"][1]["id"]]}).status_code == 409
    )
    assert client.post(ROOT + "/rating", json=rate).is_success
    assert client.post(ROOT + "/rating", json=rate).status_code == 409
    for key, value in (("age", 4), ("day", 2), ("time", "09:30"), ("budget", 599)):
        client.patch(ROOT + "/settings", json={**settings, key: value}).raise_for_status()
        assert pick().json()["selection_id"] is None
    client.patch(ROOT + "/settings", json=settings).raise_for_status()
    body["skill"] = "teamwork"
    assert "недостаточно данных" in pick().json()["reason"]
    body["skill"] = "curiosity"
    for _ in range(2):
        visit = {"item": ids[0], "session_id": str(uuid4()), "action": "visited"}
        for retry in range(2):
            client.post(ROOT + "/action", json=visit).raise_for_status()
    assert client.get(ROOT).json()["visit_count"] == 2
    assert pick().json()["selection_id"] is None
