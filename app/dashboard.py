"""Семейный экран, прогресс, избранное и обратная связь."""

import os
import secrets
from datetime import timedelta
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field, field_validator

from vector.filters import moscow_today
from vector.geo import DISTRICTS
from vector.schema import Transport

from . import accounts, db, games, geocoding, leisure

router = APIRouter(prefix="/api/dashboard", dependencies=[Depends(accounts.protect)])
GAMES = games.SKILLS
GAME_IDS = {g["id"] for skill in GAMES for g in skill["games"]}


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    games: int = Field(3, ge=0, le=14)
    visits_weekly: int | None = Field(None, ge=1, le=14)
    day: int | None = Field(None, ge=0, le=6)
    time: str | None = Field(None, pattern=r"^(?:[01][0-9]|2[0-3]):[0-5][0-9]$")
    confirmed: bool = False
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
        sessions = c.execute(
            """SELECT action,item,day,title,revision,preference FROM activity_sessions
               WHERE owner=%s ORDER BY accepted_at DESC""",
            (uid,),
        ).fetchall()
    return Settings(**row["settings"]) if row else Settings(), sessions + actions


def excluded(actions):
    return {a["item"] for a in actions if a["action"] in {"dismissed", "visited"}}


@router.get("")
def dashboard(uid: Owner):
    settings, actions = read(uid)
    today = moscow_today()
    week = today - timedelta(days=today.weekday())
    period = week - timedelta(days=7 if settings.outings == 2 and not settings.visits_weekly else 0)
    played = [a for a in actions if a["action"] == "played"]
    visits = [a for a in actions if a["action"] == "visited"]
    stars = [a["item"] for a in actions if a["action"] == "starred"]
    resolve_ids = list(dict.fromkeys(stars + [a["item"] for a in visits]))
    last = next((a for a in played if a.get("revision") == games.VERSION), {})
    active = {a["item"] for a in played if a.get("revision", games.VERSION) == games.VERSION}
    return {
        "next": games.next_game(active, last.get("item"), last.get("preference")),
        "history": [
            {
                "title": a.get("title") or games.LEGACY.get(a["item"], {}).get("title", a["item"]),
                "day": a["day"],
                "version": a.get("revision"),
            }
            for a in played[:20]
        ],
        "settings": settings,
        "games": GAMES,
        "skills": {k: v[0] for k, v in leisure.SKILLS.items()},
        "districts": list(DISTRICTS),
        "external": bool(os.getenv("DADATA_TOKEN")),
        "played": sorted(active),
        "today": [a["item"] for a in played if a["day"] == today],
        "visited": [a["item"] for a in visits],
        "starred": stars,
        "dismissed": leisure.resolve(
            [a["item"] for a in actions if a["action"] == "dismissed"], settings
        ),
        "saved": leisure.resolve(resolve_ids, settings) if resolve_ids else [],
        "game_count": sum(a["day"] >= week for a in played),
        "visit_count": sum(a["day"] >= period for a in visits),
        "suggestion": next(
            iter(
                leisure.select(
                    settings, "curiosity", "place", excluded(actions), use_model=False, strict=True
                )
            ),
            None,
        ),
    }


@router.patch("/settings")
def patch_settings(data: Settings, uid: Owner):
    if (
        data.confirmed
        and not {"district", "age", "budget", "transport", "limit", "day", "time"}
        <= data.model_fields_set
    ):
        raise HTTPException(422, "Подтвердите условия подбора")
    # Разные экраны могут одновременно менять ритм и место старта.
    with db.conn() as c:
        c.execute(
            """INSERT INTO dashboards(owner,settings) VALUES (%s,%s)
                     ON CONFLICT(owner) DO UPDATE
                     SET settings=dashboards.settings || EXCLUDED.settings, updated_at=now()""",
            (uid, Jsonb(data.model_dump(exclude_unset=True))),
        )
    return {"ok": True}


@router.get("/games/{key}")
def instructions(key: str):
    if key not in games.CARDS:
        raise HTTPException(404, "Игра не найдена")
    return games.CARDS[key]


class Search(BaseModel):
    query: str = Field(min_length=3, max_length=150)


@router.post("/address")
def address(data: Search, request: Request, uid: Owner) -> list[geocoding.Origin | geocoding.Suggestion]:
    accounts.limit_auth(request, "address", 30)
    return geocoding.search(data.query.strip(), leisure.directory().values())


@router.post("/address/resolve")
def resolve_address(data: geocoding.AddressSelection, request: Request, uid: Owner) -> geocoding.Origin:
    accounts.limit_auth(request, "address", 30)
    return geocoding.resolve(data)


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


@router.post("/selection")
def selection(data: Selection, request: Request, uid: Owner):
    accounts.limit_auth(request, "places", 60)
    settings, actions = read(uid)
    if not settings.confirmed:
        raise HTTPException(409, "Сначала подтвердите возраст, точку старта и условия поездки.")
    items = leisure.select(settings, data.skill, data.kind, excluded(actions), strict=True)
    verified = [i["id"] for i in items if i["verified"]]
    sid = uuid4() if verified else None
    empty_state = reason = None
    if verified:
        with db.conn() as c:
            c.execute(
                """INSERT INTO selections(owner,selection_id,kind,skill,items)
                         VALUES (%s,%s,%s,%s,%s)""",
                (uid, sid, data.kind, data.skill, verified),
            )
    else:
        empty_state, reason = leisure.empty_selection(settings, data.skill, data.kind, excluded(actions))
    return {"places": items, "selection_id": sid, "reason": reason, "empty_state": empty_state}


class Rating(Selection):
    selection_id: UUID | None = None
    items: list[Annotated[str, Field(max_length=150)]] = Field(min_length=1, max_length=5)
    useful: bool


@router.post("/rating")
def rate(data: Rating, uid: Owner):
    if len(set(data.items)) != len(data.items) or len(leisure.resolve(data.items, Settings())) != len(
        data.items
    ):
        raise HTTPException(422, "Проверьте список площадок")
    if data.selection_id:
        with db.conn() as c:
            result = c.execute(
                """UPDATE selections SET useful=%s WHERE owner=%s AND selection_id=%s
                               AND kind=%s AND skill=%s AND items=%s AND useful IS NULL""",
                (data.useful, uid, data.selection_id, data.kind, data.skill, data.items),
            )
            if result.rowcount != 1:
                raise HTTPException(409, "Обновите подборку")
            db.insert_event(c, uid, "verified_selection_rating", data.model_dump(mode="json"))
    else:
        # Обратная совместимость. Старые оценки не участвуют в метрике подтверждённых программ.
        db.log(uid, "selection_rating", data.model_dump(mode="json"))
    return {"ok": True}


class Action(BaseModel):
    session_id: UUID | None = None
    preference: Literal["same", "shorter"] | None = None
    item: str = Field(min_length=1, max_length=150)
    action: Literal["played", "starred", "unstar", "visited", "dismissed", "restore"]
    reasons: list[Literal["far", "expensive", "age", "boring", "time", "other"]] = Field(
        default_factory=list, max_length=6
    )


@router.post("/action")
def record(data: Action, uid: Owner):
    key = data.item
    if data.action == "played":
        if key not in GAME_IDS and key not in games.LEGACY:
            raise HTTPException(422, "Неизвестная игра")
    elif data.action != "unstar" and key not in leisure.directory() and key not in leisure.reviewed():
        raise HTTPException(409, "Площадка больше недоступна. Обновите подборку.")
    with db.conn() as c:
        c.execute("INSERT INTO dashboards(owner) VALUES (%s) ON CONFLICT DO NOTHING", (uid,))
        c.execute("SELECT owner FROM dashboards WHERE owner=%s FOR UPDATE", (uid,))
        if data.session_id:
            if data.action not in ("played", "visited"):
                raise HTTPException(422, "Для этого действия не нужна сессия")
            if data.action == "played":
                if key not in GAME_IDS:
                    raise HTTPException(409, "Обновите каталог игр")
                title, revision = games.CARDS[key]["title"], games.VERSION
            else:
                title, revision = leisure.resolve([key], Settings())[0]["title"], None
            inserted = c.execute(
                """INSERT INTO activity_sessions
                (owner,session_id,action,item,day,title,revision,preference)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING""",
                (
                    uid,
                    data.session_id,
                    data.action,
                    key,
                    moscow_today(),
                    title,
                    revision,
                    data.preference,
                ),
            )
            if inserted.rowcount:
                db.insert_event(c, uid, data.action, data.model_dump(mode="json"))
            elif not c.execute(
                """SELECT 1 FROM activity_sessions WHERE owner=%s AND session_id=%s
                                 AND item=%s AND action=%s AND preference IS NOT DISTINCT FROM %s""",
                (uid, data.session_id, key, data.action, data.preference),
            ).fetchone():
                raise HTTPException(409, "Эта сессия уже завершена")
            return {"ok": True}
        if data.action == "restore":
            c.execute(
                "DELETE FROM activities WHERE owner=%s AND item=%s AND action='dismissed'", (uid, key)
            )
            return {"ok": True}
        if data.action in ("unstar", "dismissed"):
            c.execute(
                "DELETE FROM activities WHERE owner=%s AND item=%s AND action='starred'", (uid, key)
            )
        if data.action == "unstar":
            return {"ok": True}
        # Новое место считаем один раз. Игру можно повторить в другой день.
        if (
            data.action != "played"
            and c.execute(
                "SELECT 1 FROM activities WHERE owner=%s AND item=%s AND action=%s",
                (uid, key, data.action),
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
