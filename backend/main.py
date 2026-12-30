from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
import psycopg2

from . import accounts, catalog, records, community
from .core import DB, local_connection, one
from .output import Health, Error

PREFIX = "/api/v1"


def create_app(connect=local_connection):
    app = FastAPI(title="新豆瓣课程后端", version="4.0", docs_url=None, redoc_url=None)
    app.state.connect = connect

    @app.exception_handler(RequestValidationError)
    async def invalid(request: Request, exc):
        return JSONResponse(
            {"detail": "输入格式或取值不合法", "fields": [list(e["loc"]) for e in exc.errors()]},
            422,
        )

    @app.exception_handler(psycopg2.Error)
    async def db_error(request: Request, exc):
        codes = {
            "23505": (409, "记录已存在"),
            "23503": (404, "关联记录不存在"),
            "23514": (422, "操作违反业务约束"),
            "23502": (422, "必填字段缺失"),
            "40001": (409, "并发写入冲突"),
            "40P01": (409, "并发写入冲突"),
        }
        status, msg = codes.get(exc.pgcode, (503, "数据库暂不可用"))
        return JSONResponse({"detail": msg}, status)

    @app.get(PREFIX + "/health", response_model=Health)
    def health(c: DB):
        result = one(
            c,
            """SELECT to_regclass('public.auth_session') IS NOT NULL
                           AND to_regclass('public.sample_overview') IS NOT NULL
                           AND to_regclass('public.reference_detail') IS NOT NULL
                           AND to_regclass('public.review_source_detail') IS NOT NULL
                           AND to_regclass('public.cover_asset') IS NOT NULL AS ready""",
        )
        return JSONResponse(dict(result), 200 if result["ready"] else 503)

    errors = {code: {"model": Error} for code in (401, 403, 404, 409, 422, 503)}
    for module in (accounts, catalog, records, community):
        app.include_router(module.router, prefix=PREFIX, responses=errors)
    return app


app = create_app()
