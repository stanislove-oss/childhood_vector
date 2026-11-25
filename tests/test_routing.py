import httpx

from vector.routing import RouteTimes
from vector.schema import Card, Family


def test_matrix_chunks_deduplicates_and_rejects_unconfirmed_cells(monkeypatch):
    family = Family(child_age=5, district="Зюзино", goal_quality="curiosity", transport="car")
    cards = [Card(id=str(i), kind="place", title=str(i), description="", lat=55 + i / 1000, lon=37)
             for i in range(101)]
    duplicate = cards[2].model_copy(update={"id": "other"})
    sizes = []

    def get(url, *, params, timeout):
        count = len(params["destinations"].split("|"))
        sizes.append(count)
        assert params["mode"] == "driving"
        if count == 1:
            raise httpx.ReadTimeout("timeout")
        cells = [{"status": "OK", "duration": {"value": 59}} for _ in range(count)]
        cells[0] = {"status": "FAIL"}
        cells[1] = {"status": "OK", "duration": {}}
        return httpx.Response(200, request=httpx.Request("GET", url), json={"rows": [{"elements": cells}]})

    monkeypatch.setenv("YANDEX_MATRIX_API_KEY", "test")
    monkeypatch.setattr(httpx, "get", get)
    routes = RouteTimes(family, "yandex")
    result = routes.for_cards([*cards, duplicate])
    assert sizes == [100, 1]
    assert [result[str(i)] for i in (0, 1, 100)] == [None, None, None]
    assert result["2"] == result["other"] == 1
    assert routes.for_cards([duplicate]) == {"other": 1} and sizes == [100, 1]
