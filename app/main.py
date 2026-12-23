"""Веб-приложение «Вектор детства» на FastAPI.

  /            — главная страница и список ожидания
  /app         — семейный профиль, игры и места
  /api/...     — JSON API
  /docs        — Swagger UI
"""
from __future__ import annotations

import csv
import hmac
import io
import json
import os
import re
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, EmailStr, Field, StrictBool

from vector import chains
from vector.catalog import DATA, reviewed_revision, reviewed_venue_mode
from vector.catalog import load_app_cards as load_cards
from vector.geo import DISTRICTS
from vector.rankers.factory import get_ranker
from vector.schema import QUALITIES, Family

from . import accounts, dashboard, db, games, mail
from .outing import OutingPreferences, outing_details, update_preferences

ROOT = Path(__file__).resolve().parent
YM_ID = os.getenv("YM_COUNTER_ID", "") if os.getenv("YM_COUNTER_ID", "").isdigit() else ""  # номер счётчика Яндекс.Метрики
ADMIN_TOKEN = os.getenv("ADMIN_TOKEN", "")  # для выгрузки заявок

@asynccontextmanager
async def lifespan(_app):
    mail.validate()
    db.init()
    try:
        yield
    finally:
        db.close()


app = FastAPI(title="Вектор детства API", version="0.1.0", lifespan=lifespan, dependencies=[Depends(accounts.guard_beta)])
app.include_router(accounts.router)
app.include_router(dashboard.router)


@app.get("/plan", include_in_schema=False)
@app.get("/plan/", include_in_schema=False)
@app.get("/prototype", include_in_schema=False)
@app.get("/prototype/", include_in_schema=False)
@app.get("/prototype/index.html", include_in_schema=False)
@app.get("/static/prototype/index.html", include_in_schema=False)
def legacy_entry():
    return RedirectResponse("/app", status_code=308)


app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")
templates = Jinja2Templates(directory=ROOT / "templates")
QUESTIONS = json.loads((DATA / "questions.json").read_text(encoding="utf-8"))


# ---------------------------------------------------------------- лендинг
def landing_content() -> dict:
    return json.loads((ROOT / "content" / "landing.json").read_text(encoding="utf-8"))


@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    return FileResponse(ROOT / "static" / "icon.svg", media_type="image/svg+xml")


@app.get("/", response_class=HTMLResponse)
def landing(request: Request):
    return templates.TemplateResponse(request, "landing.html", {"c": landing_content(), "ym_id": YM_ID})


EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class WaitlistIn(BaseModel):
    email: EmailStr = Field(max_length=254)
    child_age: str | None = Field(None, max_length=15)
    district: str | None = Field(None, max_length=80)
    pain: str | None = Field(None, max_length=160)
    consent: StrictBool = False
    source: str | None = Field(None, max_length=250)  # откуда пришёл (utm_source или вручную)
    utm: dict[str, str] = Field(default_factory=dict, max_length=5)


@app.post("/api/waitlist")
def waitlist(data: WaitlistIn, request: Request):
    accounts.limit_auth(request, "waitlist", 20)
    email = data.email.strip().lower()
    if not EMAIL_RE.fullmatch(email) or len(json.dumps(data.utm, ensure_ascii=False)) > 1500:
        raise HTTPException(422, "Некорректный email")
    if not data.consent:
        raise HTTPException(422, "Нужно согласие на обработку email")
    with db.conn() as c:
        cur = c.execute(
            "INSERT INTO waitlist(email,child_age,district,pain,source,utm,created_at,consent_at) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT(email) DO NOTHING",
            (email, data.child_age, data.district, data.pain, data.source, json.dumps(data.utm, ensure_ascii=False), time.time(), time.time()),
        )
        new = cur.rowcount == 1
    return {"ok": True, "new": new}


def check_admin(request, token):
    auth = request.headers.get("authorization", "")
    supplied = auth[7:] if auth.startswith("Bearer ") else token
    if not ADMIN_TOKEN or not hmac.compare_digest(supplied.encode(), ADMIN_TOKEN.encode()):
        raise HTTPException(403, "forbidden")


def csv_field(value):
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


@app.get("/api/admin/waitlist.csv", response_class=PlainTextResponse)
def waitlist_csv(request: Request, token: str = ""):
    check_admin(request, token)
    with db.conn() as c:
        rows = c.execute("SELECT * FROM waitlist ORDER BY id").fetchall()
    buf = io.StringIO()
    w = csv.writer(buf)
    fields = ["id", "email", "child_age", "district", "pain", "source", "utm"]
    w.writerow(fields + ["created_at", "consent_at"])
    for r in rows:
        times = [time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(r[k])) if r[k] else ""
                 for k in ("created_at", "consent_at")]
        w.writerow([csv_field(r[key]) for key in fields] + times)
    return PlainTextResponse(buf.getvalue(), media_type="text/csv", headers={"Cache-Control": "no-store"})


@app.get("/api/admin/stats")
def stats(request: Request, token: str = ""):
    """Сводка для команды: заявки, пользователи беты, воронка core-flow."""
    check_admin(request, token)
    with db.conn() as c:
        def one(q):
            return c.execute(q).fetchone()["count"]

        ev = {r["type"]: r["n"] for r in c.execute("SELECT type, COUNT(DISTINCT user_id) n FROM events GROUP BY type")}
        return {
            "waitlist": one("SELECT COUNT(*) FROM waitlist"),
            "beta_users": one("SELECT COUNT(*) FROM users"),
            "returning_users": one("SELECT COUNT(*) FROM users WHERE visits > 1"),
            "funnel_users": ev,
        }


# ---------------------------------------------------------------- beta
@app.get("/app", response_class=HTMLResponse)
def family_app(request: Request):
    return templates.TemplateResponse(request, "family.html", {})


@app.get("/manifest.webmanifest")
def manifest():
    return json.loads((ROOT / "static" / "manifest.webmanifest").read_text(encoding="utf-8"))


@app.get("/sw.js", response_class=PlainTextResponse)
def sw():
    return PlainTextResponse((ROOT / "static" / "sw.js").read_text(encoding="utf-8"), media_type="application/javascript")


@app.get("/api/onboarding")
def onboarding():
    return QUESTIONS["onboarding"]


class OnboardingIn(BaseModel):
    child_age: int = Field(ge=4, le=6)
    district: str
    goal_quality: str


def _get_user(uid: str):
    with db.conn() as c:
        return _read_user(c, uid)


def _read_user(c, uid: str, *, lock=False):
    row = c.execute("SELECT * FROM users WHERE id=%s" + (" FOR UPDATE" if lock else ""), (uid,)).fetchone()
    if not row:
        raise HTTPException(404, "user not found")
    return row


def _family(row) -> Family:
    return Family(**json.loads(row["profile"]))


@app.post("/api/users")
def create_user(data: OnboardingIn, request: Request):
    if data.goal_quality not in QUALITIES:
        raise HTTPException(422, "unknown quality")
    if data.district not in DISTRICTS:
        raise HTTPException(422, "unknown district")
    fam = Family(**data.model_dump())
    uid = uuid.uuid4().hex
    now = time.time()
    with db.conn() as c:
        account = accounts.current(c, request, lock=True)
        if account and account["guide_uid"]:
            return {"user_id": account["guide_uid"]}
        if account:
            c.execute("UPDATE family_accounts SET guide_uid=%s WHERE id=%s", (uid, account["id"]))
        c.execute("INSERT INTO users(id,profile,created_at,last_seen) VALUES (%s,%s,%s,%s)",
                  (uid, fam.model_dump_json(), now, now))
    db.log(uid, "onboarding_done", data.model_dump())
    return {"user_id": uid}


@app.post("/api/users/{uid}/visit")
def visit(uid: str):
    """Вызывается при каждом открытии приложения. Возвращает микро-вопрос, если он положен."""
    with db.conn() as c:
        row = _read_user(c, uid, lock=True)
        c.execute("UPDATE users SET visits=visits+1, last_seen=%s WHERE id=%s", (time.time(), uid))
    answered = set(json.loads(row["answered"]))
    manual = set(json.loads(row["profile"]).get("outing_manual", []))
    q = next((m for m in QUESTIONS["micro"] if m["id"] not in answered
              and not manual.intersection(m["yes"].keys() | m["no"].keys())), None)
    db.log(uid, "visit", {"visits": row["visits"] + 1})
    return {"visits": row["visits"] + 1, "chain_id": row["chain_id"],
            "micro_question": {"id": q["id"], "text": q["text"]} if q else None}


class AnswerIn(BaseModel):
    question_id: str
    yes: bool


def apply_micro(profile: dict, q: dict, yes: bool) -> dict:
    for k, v in q["yes" if yes else "no"].items():
        if k.endswith("+"):
            key = k[:-1]
            profile[key] = sorted(set(profile.get(key, [])) | set(v))
        else:
            profile[k] = v
    return profile


def _change_profile(uid: str, edit, event: str, payload: dict) -> dict:
    # Сначала строим результат, затем публикуем профиль, план и событие вместе.
    while True:
        with db.conn() as c:
            c.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
            row = _read_user(c, uid)
            done = _done_steps(uid, c)
        profile = json.loads(row["profile"])
        answered = set(json.loads(row["answered"]))
        edit(profile, answered)
        encoded = json.dumps(profile, ensure_ascii=False)
        saved = row["plan"]
        if saved and _family(row) != Family.model_validate(profile):
            chosen = {k: v["card_id"] for k, v in done.items()}
            refreshed = chains.refresh_plan(json.loads(saved), Family.model_validate(profile), list(load_cards()), chosen)
            saved = json.dumps(refreshed, ensure_ascii=False)
        with db.conn() as c:
            _read_user(c, uid, lock=True)
            if row["plan"] and _done_steps(uid, c) != done:
                continue
            updated = c.execute("""UPDATE users SET profile=%s, answered=%s, plan=%s WHERE id=%s
                                   AND profile=%s AND answered=%s AND plan IS NOT DISTINCT FROM %s""",
                                (encoded, json.dumps(sorted(answered)), saved, uid,
                                 row["profile"], row["answered"], row["plan"]))
            if updated.rowcount:
                db.insert_event(c, uid, event, payload)
                return profile


@app.post("/api/users/{uid}/answer")
def answer(uid: str, data: AnswerIn):
    q = next((m for m in QUESTIONS["micro"] if m["id"] == data.question_id), None)
    if not q:
        raise HTTPException(404, "question not found")

    def edit(profile, answered):
        # Вопрос мог остаться открытым в другой вкладке до ручной правки.
        if not set(profile.get("outing_manual", [])).intersection(q["yes"].keys() | q["no"].keys()):
            apply_micro(profile, q, data.yes)
        answered.add(q["id"])

    profile = _change_profile(uid, edit, "micro_answer", data.model_dump())
    return {"profile": profile}


@app.patch("/api/users/{uid}/outing")
def edit_outing(uid: str, data: OutingPreferences):
    event = data.model_dump(exclude_unset=True)
    if "route_origin" in event:
        event["route_origin"] = "set" if data.route_origin else "cleared"
    _change_profile(uid, lambda profile, _: update_preferences(profile, data), "outing_updated", event)
    return {"ok": True}


@app.get("/api/users/{uid}/chains")
def offer_chains(uid: str):
    fam = _family(_get_user(uid))
    return chains.offer(fam, list(load_cards()))


class ChainIn(BaseModel):
    chain_id: str


def _refresh_saved_plan(uid: str):
    # Ранжирование может ждать внешнего API. При параллельном отзыве пересчитываем
    # на свежем плане, чтобы не затереть перестановку домашних игр.
    while True:
        with db.conn() as c:
            c.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
            row = _read_user(c, uid)
            if not row["plan"]:
                return
            done = {k: v["card_id"] for k, v in _done_steps(uid, c).items()}
        p = chains.refresh_plan(json.loads(row["plan"]), _family(row), list(load_cards()), done)
        with db.conn() as c:
            changed = c.execute("UPDATE users SET plan=%s WHERE id=%s AND plan=%s AND profile=%s",
                                (json.dumps(p, ensure_ascii=False), uid, row["plan"], row["profile"]))
            if changed.rowcount:
                return


@app.post("/api/users/{uid}/chain")
def choose_chain(uid: str, data: ChainIn):
    chains.template(data.chain_id)
    while True:
        row = _get_user(uid)
        p = chains.build_plan(_family(row), list(load_cards()), data.chain_id)
        with db.conn() as c:
            changed = c.execute("UPDATE users SET chain_id=%s, plan=%s WHERE id=%s AND profile=%s",
                                (data.chain_id, json.dumps(p, ensure_ascii=False), uid, row["profile"]))
            if changed.rowcount:
                db.insert_event(c, uid, "chain_selected", data.model_dump())
                return {"ok": True}


def _done_steps(uid: str, c) -> dict[str, dict]:
    rows = c.execute("""SELECT payload FROM events WHERE user_id=%s AND type='step_done'
                        AND id > (SELECT COALESCE(MAX(id), 0) FROM events WHERE user_id=%s AND type='chain_selected')
                        ORDER BY id""", (uid, uid)).fetchall()
    out = {}
    for r in rows:
        p = json.loads(r["payload"])
        out[p["step_id"]] = p
    return out


@app.get("/api/users/{uid}/plan")
def plan(uid: str):
    with db.conn() as c:
        c.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        row = _read_user(c, uid)
        done = _done_steps(uid, c)
    if not row["chain_id"]:
        raise HTTPException(409, "цепочка ещё не выбрана")
    cards = list(load_cards())
    if row["plan"]:
        p = json.loads(row["plan"])
        if chains.routes_need_refresh(p, done) or p.get("reviewed_revision") != reviewed_revision(cards):
            _refresh_saved_plan(uid)
            return plan(uid)
    else:  # пользователь из старой версии без сохранённого плана
        p = chains.build_plan(_family(row), cards, row["chain_id"])
        with db.conn() as c:
            saved = c.execute("UPDATE users SET plan=%s WHERE id=%s AND plan IS NOT DISTINCT FROM %s AND chain_id=%s AND profile=%s",
                              (json.dumps(p, ensure_ascii=False), uid, row["plan"], row["chain_id"], row["profile"]))
        if not saved.rowcount:
            return plan(uid)
    chains.check_saved_options(p, _family(row), cards, done, reviewed_venue_mode())
    for wk in p["weeks"]:
        for s in wk["steps"]:
            s["done"] = s["id"] in done
            event = done.get(s["id"], {})
            s["chosen_card_id"] = event.get("card_id")
            if "chosen_option" in event:
                s["options"] = [event["chosen_option"]]
    steps = [s for wk in p["weeks"] for s in wk["steps"] if s["kind"] == "home" or s["options"] or s["done"]]
    p["counts"] = {kind: sum(s["kind"] == kind for s in steps) for kind in ("home", "place", "club")}
    p["outing"] = outing_details(json.loads(row["profile"]), json.loads(row["answered"]))
    p["progress"] = {"done": sum(s["done"] for s in steps), "total": len(steps)}
    return p


def _selectable_step(uid: str, step_id: str, card_id: str, review_version: str | None = None) -> dict:
    p = plan(uid)
    for wk in p["weeks"]:
        for step in wk["steps"]:
            if step["id"] != step_id:
                continue
            if step["done"]:
                if card_id == step["chosen_card_id"]:
                    return step
            elif step["kind"] == "home":
                if card_id == step["card_id"]:
                    return step
            else:
                for option in step["options"]:
                    if option["card_id"] == card_id:
                        if review_version is not None and review_version != option.get("review_version"):
                            raise HTTPException(409, "Условия посещения изменились. Откройте обновлённый план.")
                        return step
    raise HTTPException(409, "Вариант больше недоступен. Откройте обновлённый план.")


class StepDoneIn(BaseModel):
    step_id: str
    card_id: str
    liked: bool | None = None
    review_version: str | None = None


def _complete_home(uid: str, data: StepDoneIn) -> dict:
    with db.conn() as c:
        row = _read_user(c, uid, lock=True)
        saved = json.loads(row["plan"])
        step = next((s for w in saved["weeks"] for s in w["steps"] if s["id"] == data.step_id), None)
        if not step or step["kind"] != "home" or step["card_id"] != data.card_id:
            raise HTTPException(409, "Игра в плане изменилась. Откройте обновлённый план.")
        done = _done_steps(uid, c)
        if data.step_id in done:
            return {"ok": True}
        payload = data.model_dump(exclude={"review_version"})
        if data.liked is False:
            change = chains.adapt_next_home(saved, _family(row), list(load_cards()), data.step_id, done)
            if change:
                payload["adaptation"] = change
                c.execute("UPDATE users SET plan=%s WHERE id=%s", (json.dumps(saved, ensure_ascii=False), uid))
        db.insert_event(c, uid, "step_done", payload)
    return {"ok": True}


@app.post("/api/users/{uid}/steps/done")
def step_done(uid: str, data: StepDoneIn):
    step = _selectable_step(uid, data.step_id, data.card_id, data.review_version)
    if step["done"]:
        return {"ok": True}
    if step["kind"] == "home":
        return _complete_home(uid, data)
    payload = data.model_dump(exclude={"review_version"})
    chosen = next(o for o in step["options"] if o["card_id"] == data.card_id)
    if not chosen["is_demo"]:
        payload["chosen_option"] = chosen
    db.log(uid, "step_done", payload)
    _refresh_saved_plan(uid)  # выбран выход/кружок — исключаем его из следующих недель
    return {"ok": True}


class FeedbackIn(BaseModel):
    step_id: str | None = None
    review_version: str | None = None
    ratings: dict[str, int] = Field(default_factory=dict)  # card_id -> 1..5 (насколько подходит)
    chosen: str | None = None  # card_id или "none"
    skills_useful: int | None = Field(default=None, ge=1, le=5)
    comment: str | None = None


@app.post("/api/users/{uid}/feedback")
def feedback(uid: str, data: FeedbackIn):
    _get_user(uid)
    if data.step_id and data.chosen and data.chosen != "none":
        _selectable_step(uid, data.step_id, data.chosen, data.review_version)
    db.log(uid, "feedback", data.model_dump(exclude={"review_version"}))
    return {"ok": True}


@app.get("/health")
def health():
    with db.conn() as c:
        c.execute("SELECT 1")
    return {"ok": True, "database": "postgresql", "geocoder": "dadata" if os.getenv("DADATA_TOKEN") else "local",
            "cards": len(load_cards()), "games": len(games.CARDS), "mail_mode": mail.mode(),
            "ranker_requested": os.getenv("RANKER", "formula").lower(), "ranker_loaded": get_ranker().name}
