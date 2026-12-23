"""Поиск дома и получение координат выбранной подсказки DaData."""

import os
import re

import httpx
from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, ValidationError

ENDPOINT = "https://suggestions.dadata.ru/suggestions/api/4_1/rs/suggest/address"
REGIONS = ("0c5b2444-70a0-4932-980c-b4dc0d3f02b5", "29251dcf-00a1-4e34-98d4-5c47484a36d4")


class Origin(BaseModel):
    model_config = ConfigDict(extra="forbid")
    label: str = Field(min_length=3, max_length=250)
    lat: float = Field(ge=54, le=57)
    lon: float = Field(ge=35, le=41)


class AddressSelection(BaseModel):
    unrestricted_value: str = Field(min_length=3, max_length=300)


class Suggestion(AddressSelection):
    label: str = Field(min_length=3, max_length=250)


def _houses(token: str, query: str, count: int) -> list[dict]:
    try:
        response = httpx.post(
            ENDPOINT,
            headers={"Authorization": f"Token {token}"},
            json={
                "query": query,
                "count": count,
                "to_bound": {"value": "house"},
                "locations": [{"region_fias_id": region} for region in REGIONS],
            },
            timeout=4,
        )
        response.raise_for_status()
        items = response.json()["suggestions"]
        if not isinstance(items, list):
            raise TypeError
    except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
        raise HTTPException(503, "Поиск адреса временно недоступен. Можно выбрать район.") from None

    houses = []
    for item in items[:count]:
        data = item.get("data") if isinstance(item, dict) else None
        if not isinstance(data, dict) or not data.get("house") or data.get("flat"):
            continue
        if data.get("region_fias_id") and data["region_fias_id"] not in REGIONS:
            continue
        houses.append(item)
    return houses


def _origin(item: dict) -> Origin | None:
    data = item["data"]
    if str(data.get("qc_geo")) not in ("0", "1"):
        return None
    try:
        return Origin(label=item.get("value"), lat=data.get("geo_lat"), lon=data.get("geo_lon"))
    except ValidationError:
        return None


def search(query, directory) -> list[Origin | Suggestion]:
    token = os.getenv("DADATA_TOKEN")
    if not token:
        tokens = set(re.findall(r"\w+", query.lower())) - {"г", "ул", "д", "улица", "дом"}
        results = {}
        for place in directory:
            if tokens and tokens <= set(re.findall(r"\w+", place["address"].lower())):
                results[place["address"]] = Origin(label=place["address"], lat=place["lat"], lon=place["lon"])
        return list(results.values())[:5]

    matches = []
    for item in _houses(token, query, count=5):
        if point := _origin(item):
            matches.append(point)
            continue
        # Координаты могут появиться только после выбора конкретной подсказки.
        try:
            matches.append(
                Suggestion(label=item.get("value"), unrestricted_value=item.get("unrestricted_value"))
            )
        except ValidationError:
            continue
    return matches


def resolve(selection: AddressSelection) -> Origin:
    token = os.getenv("DADATA_TOKEN")
    if not token:
        raise HTTPException(409, "Поиск по DaData отключён. Повторите поиск или выберите район.")
    query = selection.unrestricted_value
    for item in _houses(token, query, count=1):
        # Не подменяем выбранный дом другим результатом повторного поиска.
        if (item.get("unrestricted_value") or item.get("value")) == query:
            point = _origin(item)
            if point:
                return point
    raise HTTPException(422, "Не удалось уточнить координаты дома. Выберите другой адрес или район.")
