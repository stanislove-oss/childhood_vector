"""Условия выхода, которые родитель уточняет после выбора цепочки."""
from pydantic import BaseModel, ConfigDict, Field

from vector.schema import Coordinates, Family, Transport


class OutingPreferences(BaseModel):
    model_config = ConfigDict(extra="forbid")

    budget_rub: int | None = Field(default=None, ge=0, strict=True)
    day: int | None = Field(default=None, ge=0, le=6, strict=True)
    time: str | None = Field(default=None, pattern=r"^(?:[01][0-9]|2[0-3]):[0-5][0-9]$")
    route_origin: Coordinates | None = None
    transport: Transport | None = None
    max_travel_min: int | None = Field(default=None, gt=0, strict=True)


def update_preferences(profile: dict, changes: OutingPreferences):
    manual = set(profile.get("outing_manual", []))
    for key, value in changes.model_dump(exclude_unset=True).items():
        if value is None:
            profile[key] = Family.model_fields[key].default
            manual.discard(key)
        else:
            profile[key] = value
            manual.add(key)
    profile["outing_manual"] = sorted(manual)


def outing_details(profile: dict, answered) -> dict:
    family = Family.model_validate(profile)
    values = family.model_dump(include=set(OutingPreferences.model_fields))
    sources = {}
    question_ids = {"budget_rub": "budget_1000", "day": "weekend", "transport": "has_car",
                    "max_travel_min": "far_ok"}
    for key, value in values.items():
        if value is None:
            sources[key] = "default" if key in ("max_travel_min", "route_origin") else "unknown"
        elif key in profile.get("outing_manual", []):
            sources[key] = "manual"
        elif key == "transport" and value == "transit":
            sources[key] = "default"
        elif key == "budget_rub" and value == 500 and "budget_1000" in answered:
            sources[key] = "legacy_estimate"
        elif question_ids.get(key) in answered:
            sources[key] = "question"
        else:
            sources[key] = "profile"
    return {**values, "district": family.district, "travel_limit": family.travel_limit(), "sources": sources}
