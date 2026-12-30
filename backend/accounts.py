import secrets

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import APIRouter, HTTPException, Response
from pydantic import Field, SecretStr

from . import output as out
from .core import DB, Input, Keyword, Paging, Session, User, digest, one, pattern

router = APIRouter(tags=["账号"])
hasher = PasswordHasher(time_cost=2, memory_cost=19456, parallelism=1)
dummy = hasher.hash(secrets.token_urlsafe(32))


class Login(Input):
    username: str = Field(min_length=1, max_length=40)
    password: SecretStr = Field(min_length=8, max_length=128)


class Registration(Login):
    nickname: str = Field(min_length=1, max_length=60)


@router.post("/auth/register", status_code=201)
def register(data: Registration, c: DB) -> out.Registered:
    return one(
        c,
        """INSERT INTO account(username,password_hash,nickname) VALUES (%s,%s,%s)
                     RETURNING id,username,nickname,created_at""",
        (data.username, hasher.hash(data.password.get_secret_value()), data.nickname),
    )


@router.post("/auth/login")
def login(data: Login, c: DB, response: Response) -> out.Token:
    c.execute("SELECT id,password_hash FROM account WHERE username=%s", (data.username,))
    row = c.fetchone()
    try:
        hasher.verify(row["password_hash"] if row else dummy, data.password.get_secret_value())
    except (VerificationError, InvalidHashError):
        raise HTTPException(401, "用户名或密码错误") from None
    if not row:
        raise HTTPException(401, "用户名或密码错误")
    c.execute("DELETE FROM auth_session WHERE expires_at<=now()")
    token = secrets.token_urlsafe(32)
    result = one(
        c,
        """INSERT INTO auth_session(token_digest,user_id,expires_at)
                       VALUES(%s,%s,now()+interval '24 hours') RETURNING user_id,expires_at""",
        (digest(token), row["id"]),
    )
    response.headers["Cache-Control"] = "no-store"
    return dict(result, access_token=token, token_type="bearer")


@router.post("/auth/logout", status_code=204)
def logout(c: DB, s: Session):
    c.execute("DELETE FROM auth_session WHERE token_digest=%s", (s[1],))


@router.get("/me")
def me(c: DB, uid: User) -> out.Profile:
    return one(
        c,
        """SELECT id,username,nickname,created_at,
                     (SELECT count(*) FROM shelf_mark WHERE user_id=a.id) marks,
                     (SELECT count(*) FROM rating WHERE user_id=a.id) ratings,
                     (SELECT count(*) FROM review WHERE author_id=a.id) reviews,
                     (SELECT count(*) FROM collection WHERE owner_id=a.id) lists
                     FROM account a WHERE id=%s""",
        (uid,),
    )


@router.get("/users")
def users(c: DB, page: Paging, q: Keyword = None) -> out.Page[out.Public]:
    like = pattern(q or "")
    return page.fetch(
        c,
        """SELECT id,username,nickname FROM account
                      WHERE username ILIKE %s ESCAPE '!' OR nickname ILIKE %s ESCAPE '!'""",
        "id",
        (like, like),
    )
