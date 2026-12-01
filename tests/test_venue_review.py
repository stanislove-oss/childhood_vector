from datetime import datetime
import json
from pathlib import Path

import httpx

from scripts.review_venues import report
from vector.catalog import venue_is_held


def test_queue_shares_source_fetch_and_exposes_unreachable_or_due_records(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "data.db"))
    card = json.loads((Path(__file__).parent / "fixtures/reviewed_november.json").read_text())["cards"][0]
    card["source_checks"] = {"source_url": ["программа"], "terms_url": ["600 ₽"]}
    card["source_alerts"] = ["занятие отменено"]
    ids = [card, {**card, "id": "second"}]
    calls = []

    def get(request):
        calls.append(str(request.url))
        if str(request.url) == card["terms_url"]:
            return httpx.Response(503)
        return httpx.Response(200, text="Программа. Занятие отменено.")

    with httpx.Client(transport=httpx.MockTransport(get)) as client:
        assert report(ids, datetime(2026, 11, 28), client) == 1
    assert calls == [card["source_url"], card["terms_url"]]
    assert not venue_is_held("second")
    output = capsys.readouterr().out
    assert "пора перепроверить" in output and "источник недоступен" in output
    assert "организатор опубликовал «занятие отменено»" in output
