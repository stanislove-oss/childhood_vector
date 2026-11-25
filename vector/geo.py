"""Оценка времени в пути без внешних API.

Начало пути — выбранная точка или приблизительный центр района.
Время в пути считаем по прямому расстоянию с поправкой на извилистость дорог.
Для расчёта по уличной сети используется отдельный режим в vector.routing.
"""
from __future__ import annotations

import math

# Центры районов пилота (приблизительно).
DISTRICTS = {
    "Отрадное": (55.8636, 37.6040),
    "Зюзино": (55.6560, 37.5920),
    "Павшинская Пойма": (55.8170, 37.3380),
}

# Параметры модели: (фиксированные минуты, коэффициент извилистости, скорость км/ч)
_MODES = {
    "walk": (0, 1.3, 4.5),
    "transit": (10, 1.4, 18.0),  # 10 мин — дойти до остановки и подождать
    "car": (5, 1.3, 25.0),  # средняя скорость по Москве с пробками
}


def haversine_km(a: tuple[float, float], b: tuple[float, float]) -> float:
    lat1, lon1 = map(math.radians, a)
    lat2, lon2 = map(math.radians, b)
    d = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 2 * 6371 * math.asin(math.sqrt(d))


def travel_minutes(district: str, lat: float, lon: float, transport: str,
                   origin: tuple[float, float] | None = None) -> int:
    home = origin or DISTRICTS[district]
    km = haversine_km(home, (lat, lon))
    fixed, detour, speed = _MODES[transport]
    if transport == "walk" and km > 5:
        return 999  # пешком так далеко не идут
    return int(round(fixed + km * detour / speed * 60))
