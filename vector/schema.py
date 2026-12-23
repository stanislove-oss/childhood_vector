"""Модели данных: карточка активности, профиль семьи, результат ранжирования.

Карточка (Card) — единица каталога: домашняя активность, место или кружок.
Профиль (Family) — всё, что сервис знает о семье после онбординга и микро-вопросов.
"""
from __future__ import annotations

from datetime import date
from typing import Annotated, Literal, Optional

from pydantic import BaseModel, Field, model_validator

# Пять качеств из матрицы оценки активности v1 (шкала 0–5).
QUALITIES = ["curiosity", "creativity", "humanity", "courage", "teamwork"]
QUALITY_RU = {
    "curiosity": "любознательность",
    "creativity": "креативность",
    "humanity": "гуманизм",
    "courage": "мужество",
    "teamwork": "командная работа",
    "independence": "самостоятельность",
    "communication": "умение общаться",
    "emotions": "эмоциональный интеллект",
    "confidence": "уверенность в себе",
    "perseverance": "настойчивость",
    "logic": "логическое мышление",
    "adapt": "адаптивность",
    "control": "самоконтроль",
    "empathy": "эмпатия",
    "attention": "внимательность",
    "agility": "координация и ловкость",
    "imagination": "воображение",
}

DAYS_RU = ["пн", "вт", "ср", "чт", "пт", "сб", "вс"]

Kind = Literal["home", "place", "club"]
Coordinates = tuple[Annotated[float, Field(ge=-90, le=90, allow_inf_nan=False)],
                    Annotated[float, Field(ge=-180, le=180, allow_inf_nan=False)]]
Transport = Literal["walk", "transit", "car"]


class Card(BaseModel):
    id: str
    kind: Kind
    title: str
    description: str
    # --- где ---
    district: Optional[str] = None
    address: Optional[str] = None
    arrival: str | None = None
    arrival_url: str | None = None
    lat: Optional[float] = None
    lon: Optional[float] = None
    # --- для кого и сколько стоит ---
    age_min: int = 4
    age_max: int = 6
    price_rub: int = 0
    price_basis: Optional[str] = None
    duration_min: int = 30
    # --- когда (пусто = в любой день / в любое время) ---
    days: list[int] = Field(default_factory=list)  # 0 = пн ... 6 = вс
    time_from: Optional[str] = None  # "HH:MM"
    time_to: Optional[str] = None
    # --- удобства (из интервью 22.10: еда и туалет рядом) ---
    indoor: bool = True
    food_nearby: Optional[bool] = None
    toilet: Optional[bool] = None
    # --- содержание ---
    interests: list[str] = Field(default_factory=list)
    qualities: dict[str, Optional[int]] = Field(default_factory=dict)  # качество -> 0..5 или None
    evidence: dict[str, dict[int, str]] = Field(default_factory=dict)
    safe: bool = False
    can_decline: bool = False
    why: str = ""  # короткое объяснение «что развивает и почему»
    materials: list[str] = Field(default_factory=list)  # для домашних активностей
    play_format: Optional[str] = None
    prep_min: int = 0
    steps: list[str] = Field(default_factory=list)  # как провести (для домашних)
    # --- проверка источника ---
    source_url: Optional[str] = None
    terms_url: Optional[str] = None
    osm_id: Optional[str] = None
    review_status: Literal["pending", "verified", "withdrawn"] = "pending"
    schedule_type: Literal["weekly", "session"] = "weekly"
    event_date: date | None = None
    source_checks: dict[Literal["source_url", "terms_url"], list[str]] = Field(default_factory=dict)
    source_alerts: list[str] = Field(default_factory=list)  # признаки отмены на странице программы
    verified_at: Optional[str] = None
    valid_until: Optional[str] = None
    is_demo: bool = True

    @model_validator(mode="after")
    def _places_need_coordinates(self):
        # Без координат место нельзя отсечь по расстоянию — оно «просочится» к любой семье.
        # Домашним играм координаты не нужны.
        if self.kind in ("place", "club") and (self.lat is None or self.lon is None):
            raise ValueError(f"карточка {self.id}: у места/кружка обязательны lat и lon")
        return self

    def quality(self, q: str) -> int:
        v = self.qualities.get(q)
        return int(v) if v is not None else 0


class Family(BaseModel):
    """Профиль семьи. Обязательны только 3 поля онбординга, остальное — микро-вопросы."""

    child_age: int
    district: str
    goal_quality: str
    # уточняется прогрессивно (микро-вопросы да/нет):
    route_origin: Coordinates | None = None
    transport: Transport = "transit"
    max_travel_min: Optional[int] = None
    budget_rub: Optional[int] = None
    day: Optional[int] = None  # на какой день ищем выход (0..6)
    time: Optional[str] = None
    interests: list[str] = Field(default_factory=list)
    needs_comfort: bool = False  # важно, чтобы рядом была еда/туалет

    def travel_limit(self) -> int:
        if self.max_travel_min is not None:
            return self.max_travel_min
        # дефолты из обсуждения интервью 22.10: пешком 20–25 мин, на машине 25–30 мин
        return {"walk": 25, "transit": 40, "car": 30}[self.transport]


class Scored(BaseModel):
    card: Card
    score: float
    travel_min: Optional[int] = None
    reasons: list[str] = Field(default_factory=list)  # «почему подходит» (trust layer)
