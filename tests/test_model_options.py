import json
import sys

import httpx
import pytest

from bench import cost, run
from vector.rankers.llm import LLMClient, price_rub


def test_cost_shortlist_uses_frozen_profiles_without_touching_reports(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(cost, "RESULTS", tmp_path)
    monkeypatch.setattr(sys, "argv", ["bench.cost", "--shortlist"])
    cost.main()
    output = capsys.readouterr().out
    assert "Профилей 20" in output
    assert "| DeepSeek V4.1 Flash | 0.047 | 0.043 | 1.79 |" in output
    assert "| YandexGPT Pro 5.1 | 1.090 | 0.986 | 41.53 |" in output
    assert list(tmp_path.iterdir()) == []
    assert price_rub("deepseek-chat", 1000, 100) == pytest.approx(0.0342)


@pytest.mark.parametrize(("base", "model", "scheme", "price_id", "extra"), [
    ("https://api.deepseek.com", "deepseek-flash", "Bearer", "deepseek-flash-peak",
     {"thinking": {"type": "disabled"}}),
    ("https://ai.api.cloud.yandex.net/v1", "gpt://folder/qwen3.6-35b-a3b", "Api-Key", "qwen3.6-35b-a3b",
     {"reasoning_effort": "none"}),
    ("https://ai.api.cloud.yandex.net/v1", "gpt://folder/yandexgpt-5.1", "Api-Key", "yandexgpt-5.1", {}),
])
def test_shortlisted_provider_request(monkeypatch, base, model, scheme, price_id, extra):
    monkeypatch.setenv("LLM_PROVIDER", "openai_compat")
    monkeypatch.setenv("LLM_BASE_URL", base)
    monkeypatch.setenv("LLM_MODEL", model)
    monkeypatch.setenv("LLM_PRICE_ID", price_id)
    monkeypatch.setenv("LLM_AUTH_SCHEME", scheme)
    monkeypatch.setenv("LLM_API_KEY", "test-key")
    response = {"model": "returned-version", "choices": [{"message": {"content": "ответ"}}],
                "usage": {"prompt_tokens": 50, "completion_tokens": 12}}

    def post(url, *, headers, json, **kwargs):
        assert url == base + "/chat/completions"
        assert headers["Authorization"] == scheme + " test-key"
        assert headers.get("OpenAI-Project") == ("folder" if model.startswith("gpt://") else None)
        assert json == {"model": model, "messages": [{"role": "system", "content": "s"},
                                                     {"role": "user", "content": "u"}],
                        "temperature": 0, "max_tokens": 300, **extra}
        return httpx.Response(200, request=httpx.Request("POST", url), json=response)

    monkeypatch.setattr(httpx, "post", post)
    client = LLMClient(require_accounting=True)
    assert client.chat("s", "u") == ("ответ", 50, 12)
    assert client.reported_models == {"returned-version"}
    del response["usage"]
    with pytest.raises(ValueError, match="расход токенов"):
        client.chat("s", "u")
    monkeypatch.setenv("LLM_PRICE_ID", "unknown")
    with pytest.raises(ValueError, match="LLM_PRICE_ID"):
        LLMClient(require_accounting=True)


def test_qualified_hybrid_at_margin_beats_ineligible_direct_model():
    methods = [
        {"method": "formula", "P@3": 0.70, "p95_ms": 1, "cost_rub": 0},
        {"method": "llm", "P@3": 0.80, "p95_ms": 4000, "cost_rub": 1.09},
        {"method": "hybrid", "P@3": 0.75, "p95_ms": 4000, "cost_rub": 0.986},
    ]
    assert run.decide(methods)[1] == "hybrid"


def test_benchmark_keeps_model_metadata_in_requested_directory(monkeypatch, tmp_path):
    monkeypatch.setenv("LLM_API_KEY", "test-key")
    monkeypatch.setenv("LLM_PROVIDER", "openai_compat")
    monkeypatch.setenv("LLM_BASE_URL", "https://api.deepseek.com")
    monkeypatch.setenv("LLM_MODEL", "deepseek-flash")
    monkeypatch.setenv("LLM_PRICE_ID", "deepseek-flash-peak")
    monkeypatch.setattr(run, "RESULTS", tmp_path / "original")
    output = tmp_path / "flash"
    monkeypatch.setattr(sys, "argv", ["bench.run", "--latency-only", "--repeats", "1", "--output-dir", str(output)])
    group = run.groups()[0]
    monkeypatch.setattr(run, "groups", lambda: [group])
    monkeypatch.setattr(run, "catboost_cv", lambda *args, **kwargs: (
        lambda pid, fam, cands, travel, cards: run.FormulaRanker().rank(fam, cands, travel), {}))

    def post(url, **kwargs):
        ids = [card.id for card in group[2][:3]]
        body = {"model": "test-flash-version", "choices": [{"message": {"content": json.dumps({"top3": ids})}}],
                "usage": {"prompt_tokens": 100, "completion_tokens": 10}}
        return httpx.Response(200, request=httpx.Request("POST", url), json=body)

    monkeypatch.setattr(httpx, "post", post)
    run.main()
    result = json.loads((output / "latency.json").read_text())
    assert result["configuration"]["llm"] == {
        "provider": "openai_compat", "requested_model": "deepseek-flash",
        "price_id": "deepseek-flash-peak", "reported_models": ["test-flash-version"],
    }
    assert result["details"]["llm"][0]["cost_rub"] == pytest.approx(0.00378)
    assert "test-flash-version" in (output / "latency.md").read_text()
    assert not run.RESULTS.exists()
