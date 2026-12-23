"""Явный поиск по адресу дома. Подсказки не сохраняем до выбора родителем."""

import os
import re

import httpx
from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, ValidationError

ENDPOINT = "https://suggestions.dadata.ru/suggestions/api/4_1/rs/suggest/address"


class Origin(BaseModel):
    model_config = ConfigDict(extra="forbid")
    label: str = Field(min_length=3, max_length=250)
    lat: float = Field(ge=54, le=57)
    lon: float = Field(ge=35, le=41)


def search(query, directory):
    token = os.getenv("DADATA_TOKEN")
    if not token:
        tokens = set(re.findall(r"\w+", query.lower())) - {"г", "ул", "д", "улица", "дом"}
        results = {}
        for place in directory:
            if tokens and tokens <= set(re.findall(r"\w+", place["address"].lower())):
                results[place["address"]] = Origin(label=place["address"], lat=place["lat"], lon=place["lon"])
        return list(results.values())[:5]
    try:
        response = httpx.post(
            ENDPOINT,
            headers={"Authorization": f"Token {token}"},
            json={
                "query": query,
                "count": 5,
                "to_bound": {"value": "house"},
                "locations": [
                    {"region_fias_id": "0c5b2444-70a0-4932-980c-b4dc0d3f02b5"},
                    {"region_fias_id": "29251dcf-00a1-4e34-98d4-5c47484a36d4"},
                ],
            },
            timeout=4,
        )
        response.raise_for_status()
        matches = []
        for item in response.json()["suggestions"]:
            data = item["data"]
            if not data.get("house") or data.get("flat") or str(data.get("qc_geo")) not in ("0", "1"):
                continue
            try:
                matches.append(Origin(label=item["value"], lat=data.get("geo_lat"), lon=data.get("geo_lon")))
            except ValidationError:
                continue
        return matches
    except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
        raise HTTPException(503, "Поиск адреса временно недоступен. Можно выбрать район.") from None
