"""LLM-ранжирование: модель получает профиль семьи и список кандидатов, возвращает top-3 с объяснением.

Провайдер задаётся переменными окружения (см. .env.example):
  LLM_PROVIDER = openai_compat | gigachat
  LLM_MODEL    = идентификатор модели у провайдера (например deepseek-flash)
  LLM_BASE_URL = адрес OpenAI-совместимого API
  LLM_API_KEY  = ключ
  LLM_PRICE_ID = ключ из data/llm_prices.json для расчёта стоимости (по умолчанию = LLM_MODEL)
"""
from __future__ import annotations

import json
import logging
import math
import os
import re
import time
import uuid
from pathlib import Path

import httpx

from ..schema import DAYS_RU, QUALITY_RU, Card, Family
from .base import Ranker, RankResult

PRICES = json.loads((Path(__file__).resolve().parents[2] / "data" / "llm_prices.json").read_text(encoding="utf-8"))
TARIFFS = {**PRICES["models"], **PRICES["shortlist"]}

SYSTEM_PROMPT = (
    "Ты помогаешь родителям детей 4–6 лет выбрать занятие. "
    "Тебе дан профиль семьи и список вариантов, которые уже прошли проверку по возрасту, бюджету, дню и расстоянию. "
    "Выбери ровно 3 наиболее подходящих варианта для этой семьи, лучший первым. "
    "Главный критерий — насколько вариант развивает выбранное родителем качество, затем близость, цена и интересы ребёнка. "
    'Ответь строго JSON без пояснений вокруг: {"top3": ["id", "id", "id"], "why": {"id": "одно короткое предложение"}}'
)


def describe_family(f: Family) -> str:
    parts = [
        f"ребёнку {f.child_age} лет",
        f"цель: развивать {QUALITY_RU.get(f.goal_quality, f.goal_quality)}",
        {"walk": "передвигаются пешком", "transit": "на общественном транспорте", "car": "есть машина"}[f.transport],
        f"готовы ехать до {f.travel_limit()} мин",
    ]
    if f.district:
        parts.insert(1, f"район: {f.district}")
    if f.budget_rub is not None:
        parts.append(f"бюджет до {f.budget_rub} ₽")
    if f.day is not None:
        parts.append(f"день: {DAYS_RU[f.day]}")
    if f.interests:
        parts.append("интересы ребёнка: " + ", ".join(f.interests))
    if f.needs_comfort:
        parts.append("важно, чтобы рядом были кафе и туалет")
    return "; ".join(parts)


def describe_card(c: Card, travel: int | None) -> str:
    q = ", ".join(f"{QUALITY_RU.get(k,k)[:5]}={v}" for k, v in c.qualities.items() if v is not None)
    t = f"{travel} мин в пути" if travel is not None else "дома"
    return f"[{c.id}] {c.title} | {t} | {c.price_rub} ₽ | {c.age_min}-{c.age_max} лет | качества: {q} | {c.description[:160]}"


def ranking_prompt(fam: Family, cands: list[Card], travel: dict[str, int | None]) -> str:
    return "Семья: " + describe_family(fam) + "\n\nВарианты:\n" + "\n".join(
        describe_card(c, travel.get(c.id)) for c in cands
    )


def price_rub(price_id: str, tin: float, tout: float) -> float:
    p = TARIFFS.get(price_id)
    if p is None:
        return 0.0
    if "in_usd_per_m" in p:
        rate = PRICES["usd_rub"]
        return (tin * p["in_usd_per_m"] + tout * p["out_usd_per_m"]) / 1e6 * rate
    return (tin * p["in"] + tout * p["out"]) / 1000


def parse_top3(text: str, valid: set[str]) -> tuple[list[str], dict[str, str]]:
    m = re.search(r"\{.*\}", text, re.DOTALL)
    if not m:
        return [], {}
    try:
        data = json.loads(m.group(0))
    except json.JSONDecodeError:
        return [], {}
    if not isinstance(data, dict) or not isinstance(data.get("top3"), list):
        return [], {}
    top = [i for i in data["top3"] if isinstance(i, str) and i in valid]
    reasons = data.get("why")
    why = {k: v for k, v in reasons.items() if k in valid and isinstance(v, str)} if isinstance(reasons, dict) else {}
    return list(dict.fromkeys(top))[:3], why


class LLMClient:
    """Минимальный клиент для OpenAI-совместимых API и GigaChat."""

    def __init__(self, *, require_accounting: bool = False):
        self.provider = os.getenv("LLM_PROVIDER", "openai_compat")
        self.model = os.getenv("LLM_MODEL", "")
        self.base_url = os.getenv("LLM_BASE_URL", "").rstrip("/")
        self.api_key = os.getenv("LLM_API_KEY", "")
        self.auth_scheme = os.getenv("LLM_AUTH_SCHEME", "Bearer")  # для Yandex: Api-Key
        self.price_id = os.getenv("LLM_PRICE_ID", self.model)
        self.require_accounting = require_accounting
        self.timeout = float(os.getenv("LLM_TIMEOUT_SECONDS", "60" if require_accounting else "8"))
        if not math.isfinite(self.timeout) or not 0 < self.timeout <= 120:
            raise ValueError("Проверьте LLM_TIMEOUT_SECONDS")
        self.reported_models: set[str] = set()
        self._token, self._token_exp = None, 0.0
        if not self.api_key:
            raise RuntimeError("LLM_API_KEY не задан")
        if not self.model:
            raise ValueError("LLM_MODEL не задан")
        if self.provider not in ("gigachat", "openai_compat"):
            raise ValueError("Неизвестный LLM_PROVIDER")
        if self.provider == "openai_compat" and not self.base_url:
            raise ValueError("LLM_BASE_URL не задан")
        if require_accounting and self.price_id not in TARIFFS:
            raise ValueError(f"Неизвестный тариф {self.price_id!r}. Задайте LLM_PRICE_ID из data/llm_prices.json")

    def _gigachat_token(self) -> str:
        if self._token and time.time() < self._token_exp - 60:
            return self._token
        r = httpx.post(
            "https://ngw.devices.sberbank.ru:9443/api/v2/oauth",
            headers={"Authorization": f"Basic {self.api_key}", "RqUID": str(uuid.uuid4())},
            data={"scope": os.getenv("GIGACHAT_SCOPE", "GIGACHAT_API_PERS")},
            verify=os.getenv("GIGACHAT_CA") or True,
            timeout=self.timeout,
        )
        r.raise_for_status()
        js = r.json()
        self._token, self._token_exp = js["access_token"], js["expires_at"] / 1000
        return self._token

    def chat(self, system: str, user: str) -> tuple[str, int, int]:
        if self.provider == "gigachat":
            url = (self.base_url or "https://api.giga.chat/v1") + "/chat/completions"
            headers = {"Authorization": f"Bearer {self._gigachat_token()}"}
            verify = os.getenv("GIGACHAT_CA") or True
        else:
            url = f"{self.base_url}/chat/completions"
            headers = {"Authorization": f"{self.auth_scheme} {self.api_key}"}
            if self.base_url == "https://ai.api.cloud.yandex.net/v1" and self.model.startswith("gpt://"):
                headers["OpenAI-Project"] = self.model.split("/")[2]
            verify = True
        body = {
            "model": self.model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "temperature": 0,
            "max_tokens": 300,
        }
        if self.model == "deepseek-flash" and self.base_url in ("https://api.deepseek.com", "https://api.deepseek.com/v1"):
            body["thinking"] = {"type": "disabled"}
        if self.base_url == "https://ai.api.cloud.yandex.net/v1" and self.model.endswith("/qwen3.6-35b-a3b"):
            body["reasoning_effort"] = "none"
        r = httpx.post(url, headers=headers, json=body, timeout=self.timeout, verify=verify)
        r.raise_for_status()
        js = r.json()
        if js.get("model"):
            self.reported_models.add(js["model"])
        usage = js.get("usage") or {}
        tin, tout = usage.get("prompt_tokens"), usage.get("completion_tokens")
        if self.require_accounting and (tin is None or tout is None):
            raise ValueError("Провайдер не вернул расход токенов для расчёта стоимости")
        return js["choices"][0]["message"]["content"], tin or 0, tout or 0


class LLMRanker(Ranker):
    name = "llm"

    def __init__(self, client: LLMClient | None = None, fallback: Ranker | None = None):
        self.client = client or LLMClient()
        self.fallback = fallback  # чем дополнить, если модель вернула меньше 3 валидных id

    def rank(self, fam: Family, cands: list[Card], travel: dict[str, int | None]) -> RankResult:
        # Для зафиксированных синтетических профилей сохраняем исходный протокол бенчмарка.
        profile = fam if getattr(self.client, "require_accounting", False) else fam.model_copy(update={"district": ""})
        user = ranking_prompt(profile, cands, travel)
        try:
            text, tin, tout = self.client.chat(SYSTEM_PROMPT, user)
            top, why = parse_top3(text, {c.id for c in cands})
        except (httpx.HTTPError, OSError, ValueError, TypeError, IndexError, KeyError, AttributeError) as exc:
            if not self.fallback or getattr(self.client, "require_accounting", False):
                raise
            logging.getLogger(__name__).warning("Ошибка LLM (%s), используется формула", type(exc).__name__)
            return self.fallback.rank(fam, cands, travel)
        rest = [c.id for c in cands if c.id not in top]
        if self.fallback and rest:
            fb = self.fallback.rank(fam, [c for c in cands if c.id in rest], travel).order
            rest = fb
        return RankResult(
            order=top + rest,
            cost_rub=price_rub(self.client.price_id, tin, tout),
            tokens_in=tin,
            tokens_out=tout,
            explanations=why,
        )


class HybridRanker(Ranker):
    """Дешёвый ранкер отбирает top-N кандидатов, LLM выбирает из них 3 и пишет объяснение."""

    name = "hybrid"

    def __init__(self, pre: Ranker, llm: LLMRanker, n: int = 10):
        self.pre, self.llm, self.n = pre, llm, n

    def rank(self, fam: Family, cands: list[Card], travel: dict[str, int | None]) -> RankResult:
        pre = self.pre.rank(fam, cands, travel).order
        by_id = {c.id: c for c in cands}
        short = [by_id[key] for key in pre[:self.n]]
        res = self.llm.rank(fam, short, travel)
        tail = [i for i in pre if i not in res.order]
        res.order = res.order + tail
        return res
