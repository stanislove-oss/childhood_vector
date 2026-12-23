"""Выбор метода ранжирования по переменной RANKER.

formula используется по умолчанию. Для catboost нужен файл models/catboost_ranker.cbm,
для llm и hybrid требуется LLM_API_KEY. При недоступности выбранного метода
сервер записывает предупреждение в журнал и применяет формулу.
"""
from __future__ import annotations

import logging
import os
from functools import lru_cache
from pathlib import Path

from .base import Ranker
from .formula import FormulaRanker

MODEL_PATH = Path(__file__).resolve().parents[2] / "models" / "catboost_ranker.cbm"
log = logging.getLogger(__name__)


@lru_cache
def get_ranker(name: str | None = None) -> Ranker:
    name = (name or os.getenv("RANKER", "formula")).lower()
    formula = FormulaRanker()
    try:
        if name == "formula":
            return formula
        if name == "catboost":
            from .catboost_ranker import CatBoostRanker

            return CatBoostRanker.load(MODEL_PATH)
        if name in ("llm", "hybrid"):
            from .llm import HybridRanker, LLMRanker

            llm = LLMRanker(fallback=formula)
            return llm if name == "llm" else HybridRanker(formula, llm, n=10)
        raise ValueError(f"неизвестный RANKER={name}")
    except Exception as e:  # нет модели / ключа / опечатка — работаем на формуле
        log.warning("RANKER=%s недоступен (%s), используется formula", name, e)
        return formula
