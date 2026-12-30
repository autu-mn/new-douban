import hashlib
import json
import os
from contextlib import closing
from pathlib import Path as FSPath
from typing import Annotated, Literal

import psycopg2
from psycopg2.extras import RealDictCursor
from fastapi import Depends, HTTPException, Path, Query, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, StringConstraints, field_validator


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")

    @field_validator("*", mode="before")
    @classmethod
    def normalize_strings(cls, value, info):
        if isinstance(value, str) and "\x00" in value:
            raise ValueError("NUL is not supported")
        if isinstance(value, str) and info.field_name != "password":
            return value.strip()
        return value


Id = Annotated[int, Path(gt=0, le=2**63 - 1)]
Kind = Literal["movie", "book"]
Text = Annotated[str, StringConstraints(min_length=1, max_length=500)]
Keyword = Annotated[str, Query(min_length=1, max_length=120)]


def local_connection():
    if dsn := os.getenv("PR2_DSN"):
        return psycopg2.connect(dsn, connect_timeout=4)
    path = FSPath(__file__).resolve().parents[1] / "private/postgres/api.json"
    if not path.exists():
        raise HTTPException(503, "请运行 scripts/setup_api.py 配置项目 API 账号")
    cfg = json.loads(path.read_text(encoding="ascii"))
    if (cfg["host"], cfg["dbname"], cfg["user"]) != ("127.0.0.1", "pr2_douban", "pr2_api"):
        raise HTTPException(503, "项目数据库配置不符")
    return psycopg2.connect(
        **{k: cfg[k] for k in ("host", "port", "dbname", "user", "password")},
        application_name="pr2_api",
        connect_timeout=4,
    )


def transaction(request: Request):
    if any("\x00" in v for _, v in request.query_params.multi_items()):
        raise HTTPException(422, "查询条件不能包含空字符")
    with closing(request.app.state.connect()) as conn, conn:
        with conn.cursor(cursor_factory=RealDictCursor) as c:
            if request.method == "GET":
                # A detail header and its item page must see the same committed snapshot.
                c.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            c.execute("SET LOCAL search_path TO public")
            c.execute("SET LOCAL statement_timeout='8s'")
            yield c


DB = Annotated[RealDictCursor, Depends(transaction, scope="function")]


def one(c, sql, args=()):
    c.execute(sql, args)
    row = c.fetchone()
    if row is None:
        raise HTTPException(404, "记录不存在")
    return row


def pattern(q):
    return "%" + q.strip().replace("!", "!!").replace("%", "!%").replace("_", "!_") + "%"


class Page:
    def __init__(
        self, limit: int = Query(20, ge=1, le=100), offset: int = Query(0, ge=0, le=10**7)
    ):
        self.limit, self.offset = limit, offset

    def fetch(self, c, sql, order, args=()):
        # sql/order are application constants only. Totals and rows share a single snapshot.
        stmt = f"""WITH matches AS ({sql})
             SELECT (SELECT count(*) FROM matches) AS total,
                    ARRAY(SELECT row_to_json(m) FROM matches m ORDER BY {order} LIMIT %s OFFSET %s) AS items"""
        return dict(
            one(c, stmt, (*args, self.limit, self.offset)), limit=self.limit, offset=self.offset
        )


Paging = Annotated[Page, Depends()]
bearer = HTTPBearer(auto_error=False)


def digest(token):
    return hashlib.sha256(token.encode()).digest()


def session(c: DB, auth: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]):
    if auth and len(auth.credentials) <= 128:
        key = digest(auth.credentials)
        c.execute(
            "SELECT user_id FROM auth_session WHERE token_digest=%s AND expires_at>now()", (key,)
        )
        row = c.fetchone()
        if row:
            # The database policy consumes this only within this request's transaction.
            c.execute("SELECT set_config('pr2.actor_id',%s,true)", (str(row["user_id"]),))
            return row["user_id"], key
    raise HTTPException(401, "请登录或重新登录", headers={"WWW-Authenticate": "Bearer"})


Session = Annotated[tuple[int, bytes], Depends(session, scope="function")]


def actor(s: Session):
    return s[0]


User = Annotated[int, Depends(actor, scope="function")]


def viewer(c: DB, request: Request, auth: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]):
    if "authorization" not in request.headers:
        return None
    return session(c, auth)[0]


Viewer = Annotated[int | None, Depends(viewer, scope="function")]


def ensure_owner(c, table, pk, uid):
    sql = {
        # Review authors are immutable. The write rechecks author_id and takes the lock.
        "review": "SELECT author_id AS owner FROM review WHERE id=%s",
        "collection": "SELECT owner_id AS owner FROM collection WHERE id=%s FOR UPDATE",
    }[table]
    if one(c, sql, (pk,))["owner"] != uid:
        raise HTTPException(403, "只能修改自己的记录")
