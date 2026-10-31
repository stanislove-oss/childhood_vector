import importlib

import pytest
from fastapi.testclient import TestClient


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "t.db"))
    monkeypatch.setenv("ADMIN_TOKEN", "secret")
    import app.db
    import app.main

    importlib.reload(app.db)
    importlib.reload(app.main)
    with TestClient(app.main.app) as c:
        yield c


def test_landing_and_waitlist(client):
    r = client.get("/")
    assert r.status_code == 200 and "Вектор детства" in r.text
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
