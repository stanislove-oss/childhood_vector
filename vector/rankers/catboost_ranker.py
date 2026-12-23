"""CatBoost в режиме learning-to-rank (функция потерь YetiRank).

Обучается на размеченных группах: группа = профиль семьи,
объекты группы = прошедшие фильтры карточки, метка = релевантность (3/2/1 для top-3, 0 иначе).
"""
from __future__ import annotations

import numpy as np

from .. import features
from ..schema import Card, Family
from .base import Ranker, RankResult


class CatBoostRanker(Ranker):
    name = "catboost"

    def __init__(self, iterations: int = 300, depth: int = 4, seed: int = 42):
        from catboost import CatBoostRanker as _CB

        self.model = _CB(
            loss_function="YetiRank",
            iterations=iterations,
            depth=depth,
            learning_rate=0.1,
            random_seed=seed,
            verbose=False,
            allow_writing_files=False,
        )
        self.fitted = False

    def fit(self, groups: list[tuple[Family, list[Card], dict[str, int | None], dict[str, float]]]):
        """groups: [(семья, кандидаты, время в пути, {card_id: метка})]"""
        X, y, gid = [], [], []
        for g, (fam, cands, travel, labels) in enumerate(groups):
            for c in cands:
                X.append(features.build(c, fam, travel.get(c.id)))
                y.append(labels.get(c.id, 0.0))
                gid.append(g)
        self.model.fit(np.array(X), np.array(y), group_id=np.array(gid))
        self.fitted = True
        return self

    def rank(self, fam: Family, cands: list[Card], travel: dict[str, int | None]) -> RankResult:
        if not self.fitted:
            raise RuntimeError("CatBoostRanker не обучен: нужна эталонная разметка (см. bench/README.md)")
        X = np.array([features.build(c, fam, travel.get(c.id)) for c in cands])
        pred = self.model.predict(X)
        scores = {c.id: float(p) for c, p in zip(cands, pred)}
        order = sorted(scores, key=lambda i: (-scores[i], i))
        return RankResult(order=order, scores=scores)

    def save(self, path):
        from pathlib import Path

        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.model.save_model(str(path))

    @classmethod
    def load(cls, path):
        from pathlib import Path

        if not Path(path).exists():
            raise FileNotFoundError(f"нет модели {path}: сначала разметка и python -m bench.run")
        r = cls()
        r.model.load_model(str(path))
        r.fitted = True
        return r

    def feature_importance(self) -> dict[str, float]:
        # Для YetiRank метод по умолчанию (LossFunctionChange) требует исходный Pool.
        # Здесь нужна оценка изменения предсказаний по уже сохранённой модели.
        values = self.model.get_feature_importance(type="PredictionValuesChange")
        return dict(zip(features.FEATURE_NAMES, map(float, values), strict=True))
