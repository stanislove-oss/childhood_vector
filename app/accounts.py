"""Кабинет семьи. Сервер определяет владельца плана по сессионной cookie."""
import hashlib
import hmac
import json
import os
import re
import secrets
import time
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from psycopg.errors import UniqueViolation
from pydantic import BaseModel, Field

from . import db

COOKIE = "vector_session"
GUEST = "vector_guest"
TTL = 30 * 86400
MAX_PLAN = 65536
EMAIL = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")


def protect(request: Request, response: Response):
    response.headers["Cache-Control"] = "no-store"
    origin = request.headers.get("origin")
    if request.method != "GET" and origin and urlsplit(origin).netloc != request.headers.get("host"):
        raise HTTPException(403, "Источник запроса не совпадает")


router = APIRouter(prefix="/api/family", dependencies=[Depends(protect)])


class Credentials(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=200)


class Registration(Credentials):
    password: str = Field(min_length=10, max_length=200)
    plan: dict
    import_guest: bool = False


class Update(BaseModel):
    owner: str = Field(max_length=80)
    revision: int = Field(ge=1)
    plan: dict


def encode_plan(plan):
    name = plan.get("name")
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 48:
        raise HTTPException(422, "Введите название семьи")
    encoded = json.dumps(plan, ensure_ascii=False, allow_nan=False)
    if len(encoded.encode()) > MAX_PLAN:
        raise HTTPException(413, "План слишком велик")
    return encoded


def derive(password, salt):
    return hashlib.scrypt(password.encode(), salt=salt, n=2**15, r=8, p=1, maxmem=64*1024**2)


def limit_auth(request, scope="auth", limit=40):
    window = int(time.time() // 600)
    source = request.client.host if request.client else "local"
    source = f"{scope}:{source}"
    with db.conn() as c:
        c.execute('DELETE FROM family_auth_windows WHERE "window"<%s', (window,))
        attempts = c.execute("""
            INSERT INTO family_auth_windows(source,"window",attempts) VALUES (%s,%s,1)
            ON CONFLICT(source) DO UPDATE SET attempts=family_auth_windows.attempts+1
            RETURNING attempts""", (source, window)).fetchone()["attempts"]
    if attempts > limit:
        raise HTTPException(429, "Слишком много попыток. Попробуйте через 10 минут.")


def guest_owner(token):
    return "guest-" + hashlib.sha256(token.encode()).hexdigest()


def session_digest(request):
    return hashlib.sha256(request.cookies.get(COOKIE, "").encode()).hexdigest()


def current(c, request, *, lock=False):
    return c.execute("""SELECT a.* FROM family_accounts a JOIN family_sessions s ON a.id=s.owner
                        WHERE s.digest=%s AND s.expires>%s""" + (" FOR UPDATE OF a" if lock else ""), (session_digest(request), time.time())).fetchone()


def guard_beta(request: Request):
    uid = request.path_params.get("uid")
    if not uid:
        return
    with db.conn() as c:
        locked = c.execute("SELECT id FROM family_accounts WHERE guide_uid=%s", (uid,)).fetchone()
        if locked:
            viewer = current(c, request)
            if not viewer or viewer["id"] != locked["id"]:
                raise HTTPException(403, "Войдите в аккаунт этой семьи")


def describe(row):
    return {"provider": "password", "owner": row["id"] if row else None,
            "beta_uid": row["guide_uid"] if row else None,
            "plan": json.loads(row["plan"]) if row else None, "revision": row["revision"] if row else 0}


def start_session(c, request, response, row):
    token = secrets.token_urlsafe(32)
    c.execute("DELETE FROM family_sessions WHERE digest=%s OR expires<=%s", (session_digest(request), time.time()))
    c.execute("INSERT INTO family_sessions(digest,owner,expires) VALUES (%s,%s,%s)",
              (hashlib.sha256(token.encode()).hexdigest(), row["id"], time.time()+TTL))
    local = request.url.hostname in {"localhost", "127.0.0.1", "::1", "testserver"}
    response.set_cookie(COOKIE, token, max_age=TTL, httponly=True, samesite="lax",
                        secure=request.url.scheme == "https" or not local, path="/")
    return describe(row)


@router.get("/session")
def session(request: Request):
    with db.conn() as c:
        return describe(current(c, request))


@router.post("/register", status_code=201)
def register(data: Registration, request: Request, response: Response):
    limit_auth(request)
    email = data.email.strip().lower()
    if not EMAIL.fullmatch(email):
        raise HTTPException(422, "Проверьте адрес почты")
    plan = encode_plan(data.plan)
    uid, salt = secrets.token_hex(16), os.urandom(16)
    verifier = derive(data.password, salt)
    with db.conn() as c:
        try:
            c.execute("INSERT INTO family_accounts(id,email,salt,verifier,plan) VALUES (%s,%s,%s,%s,%s)",
                      (uid, email, salt, verifier, plan))
        except UniqueViolation:
            raise HTTPException(409, "Не удалось зарегистрировать этот адрес. Попробуйте войти.")
        if data.import_guest and request.cookies.get(GUEST):
            old = guest_owner(request.cookies[GUEST])
            c.execute("UPDATE dashboards SET owner=%s WHERE owner=%s", (uid, old))
            c.execute("UPDATE events SET user_id=%s WHERE user_id=%s", (uid, old))
            response.delete_cookie(GUEST)
        row = c.execute("SELECT * FROM family_accounts WHERE id=%s", (uid,)).fetchone()
        return start_session(c, request, response, row)


@router.post("/login")
def login(data: Credentials, request: Request, response: Response):
    limit_auth(request)
    with db.conn() as c:
        row = c.execute("SELECT * FROM family_accounts WHERE email=%s", (data.email.strip().lower(),)).fetchone()
        digest = derive(data.password, row["salt"] if row else bytes(16))
        if not row or not hmac.compare_digest(row["verifier"], digest):
            raise HTTPException(401, "Проверьте почту и пароль")
        return start_session(c, request, response, row)


@router.post("/logout")
def logout(request: Request, response: Response):
    with db.conn() as c:
        c.execute("DELETE FROM family_sessions WHERE digest=%s", (session_digest(request),))
    response.delete_cookie(COOKIE, path="/")
    return {"ok": True}


@router.put("/plan")
def update_plan(data: Update, request: Request):
    with db.conn() as c:
        row = current(c, request)
        if not row or row["id"] != data.owner:
            raise HTTPException(401, "Войдите в аккаунт заново")
        updated = c.execute("UPDATE family_accounts SET plan=%s,revision=revision+1 WHERE id=%s AND revision=%s",
                            (encode_plan(data.plan), row["id"], data.revision))
        if not updated.rowcount:
            raise HTTPException(409, "План уже изменён на другом устройстве")
        return {"revision": data.revision+1}
