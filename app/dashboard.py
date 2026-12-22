"""Семейный экран, прогресс, избранное и обратная связь."""

import json
import os
import secrets
from datetime import timedelta
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field, field_validator

from vector.filters import moscow_today
from vector.geo import DISTRICTS
from vector.schema import Transport

from . import accounts, db, geocoding, leisure

router = APIRouter(prefix="/api/dashboard", dependencies=[Depends(accounts.protect)])
GAMES = json.loads((Path(__file__).parent / "content/games.json").read_text(encoding="utf-8"))
GAME_IDS = {g["id"] for skill in GAMES for g in skill["games"]}


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    games: Literal[0, 1, 2, 3] = 3
    outings: Literal[0, 1, 2] = 2
    age: Literal[4, 5, 6] = 5
    district: str = "Зюзино"
    origin: geocoding.Origin | None = None
    transport: Transport = "transit"
    limit: int | None = Field(None, ge=1, le=180)
    budget: int | None = Field(None, ge=0, le=1000000)

    @field_validator("district")
    @classmethod
    def district_in_pilot(cls, value):
        if value not in DISTRICTS:
            raise ValueError("Неизвестный район")
        return value


def owner(request: Request, response: Response):
    with db.conn() as c:
        account = accounts.current(c, request)
        if account:
            return account["id"]
    token = request.cookies.get(accounts.GUEST)
    if not token:
        if request.method != "GET":
            raise HTTPException(401, "Обновите страницу и разрешите cookie для сохранения")
        token = secrets.token_urlsafe(32)
        local = request.url.hostname in {"localhost", "127.0.0.1", "::1", "testserver"}
        response.set_cookie(
            accounts.GUEST,
            token,
            max_age=180 * 86400,
            httponly=True,
            samesite="lax",
            secure=request.url.scheme == "https" or not local,
        )
    return accounts.guest_owner(token)


Owner = Annotated[str, Depends(owner)]


def read(uid):
    with db.conn() as c:
        row = c.execute("SELECT settings FROM dashboards WHERE owner=%s", (uid,)).fetchone()
        actions = c.execute(
            """SELECT action,item,day FROM activities WHERE owner=%s
                               ORDER BY day DESC,item""",
            (uid,),
        ).fetchall()
    return Settings(**row["settings"]) if row else Settings(), actions


def excluded(actions):
    return {a["item"] for a in actions if a["action"] in {"dismissed", "visited"}}


@router.get("")
def dashboard(uid: Owner):
    settings, actions = read(uid)
    today = moscow_today()
    week = today - timedelta(days=today.weekday())
    period = week - timedelta(days=7 if settings.outings == 2 else 0)
    played = [a for a in actions if a["action"] == "played"]
    visits = [a for a in actions if a["action"] == "visited"]
    stars = [a["item"] for a in actions if a["action"] == "starred"]
    resolve_ids = list(dict.fromkeys(stars + [a["item"] for a in visits]))
    return {
        "settings": settings,
        "games": GAMES,
        "skills": {k: v[0] for k, v in leisure.SKILLS.items()},
        "districts": list(DISTRICTS),
        "external": bool(os.getenv("DADATA_TOKEN")),
        "played": sorted({a["item"] for a in played}),
        "today": [a["item"] for a in played if a["day"] == today],
        "visited": [a["item"] for a in visits],
        "starred": stars,
        "saved": leisure.resolve(resolve_ids, settings) if resolve_ids else [],
        "game_count": sum(a["day"] >= week for a in played),
        "visit_count": sum(a["day"] >= period for a in visits),
        "suggestion": next(
            iter(leisure.select(settings, "curiosity", "place", excluded(actions), use_model=False)), None
        ),
    }


@router.patch("/settings")
def patch_settings(data: Settings, uid: Owner):
    # Разные экраны могут одновременно менять ритм и место старта.
    with db.conn() as c:
        c.execute(
            """INSERT INTO dashboards(owner,settings) VALUES (%s,%s)
                     ON CONFLICT(owner) DO UPDATE
                     SET settings=dashboards.settings || EXCLUDED.settings, updated_at=now()""",
            (uid, Jsonb(data.model_dump(exclude_unset=True))),
        )
    return {"ok": True}


class Search(BaseModel):
    query: str = Field(min_length=3, max_length=150)


@router.post("/address")
def address(data: Search, request: Request, uid: Owner):
    accounts.limit_auth(request, "address", 30)
    return geocoding.search(data.query.strip(), leisure.directory().values())


class Selection(BaseModel):
    kind: Literal["place", "club"]
    skill: str = Field(max_length=30)

    @field_validator("skill")
    @classmethod
    def known(cls, value):
        if value not in leisure.SKILLS:
            raise ValueError("Неизвестный навык")
        return value


@router.post("/places")
def places(data: Selection, request: Request, uid: Owner):
    accounts.limit_auth(request, "places", 60)
    settings, actions = read(uid)
    return leisure.select(settings, data.skill, data.kind, excluded(actions))


class Rating(Selection):
    items: list[Annotated[str, Field(max_length=150)]] = Field(min_length=1, max_length=5)
    useful: bool


@router.post("/rating")
def rate(data: Rating, uid: Owner):
    if len(set(data.items)) != len(data.items) or len(leisure.resolve(data.items, Settings())) != len(
        data.items
    ):
        raise HTTPException(422, "Проверьте список площадок")
    db.log(uid, "selection_rating", data.model_dump())
    return {"ok": True}


class Action(BaseModel):
    item: str = Field(min_length=1, max_length=150)
    action: Literal["played", "starred", "unstar", "visited", "dismissed"]
    reasons: list[Literal["far", "expensive", "age", "boring", "time", "other"]] = Field(
        default_factory=list, max_length=6
    )


@router.post("/action")
def record(data: Action, uid: Owner):
    key = data.item
    if data.action == "played":
        if key not in GAME_IDS:
            raise HTTPException(422, "Неизвестная игра")
    elif data.action != "unstar" and key not in leisure.directory() and key not in leisure.reviewed():
        raise HTTPException(409, "Площадка больше недоступна. Обновите подборку.")
    with db.conn() as c:
        c.execute("INSERT INTO dashboards(owner) VALUES (%s) ON CONFLICT DO NOTHING", (uid,))
        c.execute("SELECT owner FROM dashboards WHERE owner=%s FOR UPDATE", (uid,))
        if data.action in ("unstar", "dismissed"):
            c.execute("DELETE FROM activities WHERE owner=%s AND item=%s AND action='starred'", (uid, key))
        if data.action == "unstar":
            return {"ok": True}
        # Новое место считаем один раз. Игру можно повторить в другой день.
        if (
            data.action != "played"
            and c.execute(
                "SELECT 1 FROM activities WHERE owner=%s AND item=%s AND action=%s", (uid, key, data.action)
            ).fetchone()
        ):
            return {"ok": True}
        inserted = c.execute(
            """INSERT INTO activities(owner,item,action,day) VALUES (%s,%s,%s,%s)
                                ON CONFLICT DO NOTHING""",
            (uid, key, data.action, moscow_today()),
        )
        if inserted.rowcount:
            db.insert_event(
                c, uid, "place_rejected" if data.action == "dismissed" else data.action, data.model_dump()
            )
    return {"ok": True}
