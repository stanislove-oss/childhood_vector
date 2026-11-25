"""Время в пути для одного подбора. Матрица запрашивается после проверки условий карточек."""
from __future__ import annotations

import math
import os

import httpx

from .geo import DISTRICTS, travel_minutes
from .schema import Card, Family

MATRIX_URL = "https://api.routing.yandex.net/v2/distancematrix"
MODES = {"walk": "walking", "transit": "transit", "car": "driving"}
UNKNOWN_ROUTE = "маршрут не подтверждён"


def routing_provider() -> str:
    name = os.getenv("ROUTING_PROVIDER", "estimate")
    if name not in ("estimate", "yandex"):
        raise ValueError("Неизвестный ROUTING_PROVIDER")
    return name


class RouteTimes:
    def __init__(self, family: Family, provider: str):
        self.family = family
        self.provider = provider
        self.origin = family.route_origin or DISTRICTS[family.district]
        self.minutes = {}

    def for_cards(self, cards: list[Card]) -> dict[str, int | None]:
        points = {c.id: (c.lat, c.lon) for c in cards if c.kind != "home"}
        missing = list(dict.fromkeys(p for p in points.values() if p not in self.minutes))
        if self.provider == "yandex":
            for start in range(0, len(missing), 100):
                batch = missing[start:start + 100]
                self.minutes.update(zip(batch, self._matrix(batch), strict=True))
        else:
            for lat, lon in missing:
                self.minutes[lat, lon] = travel_minutes(self.family.district, lat, lon, self.family.transport,
                                                        origin=self.origin)
        return {cid: self.minutes[point] for cid, point in points.items()}

    def _matrix(self, points: list[tuple[float, float]]) -> list[int | None]:
        unknown = [None] * len(points)
        key = os.getenv("YANDEX_MATRIX_API_KEY")
        if not key:
            return unknown
        params = {"apikey": key, "origins": f"{self.origin[0]},{self.origin[1]}",
                  "destinations": "|".join(f"{lat},{lon}" for lat, lon in points),
                  "mode": MODES[self.family.transport]}
        try:
            response = httpx.get(MATRIX_URL, params=params, timeout=4)
            response.raise_for_status()
            rows = response.json()["rows"]
            if not isinstance(rows, list) or len(rows) != 1:
                return unknown
            cells = rows[0]["elements"]
            if not isinstance(cells, list) or len(cells) != len(points):
                return unknown
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            return unknown
        minutes = []
        for cell in cells:
            duration = cell.get("duration") if isinstance(cell, dict) and cell.get("status") == "OK" else None
            seconds = duration.get("value") if isinstance(duration, dict) else None
            if type(seconds) in (int, float) and seconds >= 0 and math.isfinite(seconds):
                minutes.append(math.ceil(seconds / 60))
            else:
                minutes.append(None)
        return minutes
