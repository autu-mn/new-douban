"""All writes, including fixture cleanup, target the disposable cluster only."""

from pathlib import Path
import sys

import pytest
import psycopg2
from fastapi.testclient import TestClient

from backend.main import create_app

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "pilot"), str(ROOT / "scripts")]
from verify_pg import sandbox
from import_batch import install
from enrich import read, DEST, migrate_and_load
from import_media import install_media, SOURCES
from prepare import load_batch
from migrate_api import migrate
from setup_api import install_permissions, verify_permissions


def api_connection(db):
    return psycopg2.connect(db.dsn, user="pr2_api", password=db.info.password)


@pytest.fixture(scope="session")
def cluster():
    with sandbox() as db:
        # Prove the actual upgrade path from populated v1 and verify reruns.
        ddl = (ROOT / "schema.sql").read_text(encoding="utf8")
        before, rest = ddl.split("-- BEGIN API V2")
        with db, db.cursor() as c:
            c.execute(before + rest.split("-- END API V2")[1])
            assert install(db, load_batch())["action"] == "insert"
        assert migrate(db)
        assert not migrate(db)
        with db:
            assert install(db, load_batch())["action"] == "verify_only"
        assert install_permissions(db, db.info.password)
        assert not install_permissions(db, db.info.password, allow_existing=True)
        if DEST.exists():
            assert migrate_and_load(db, load_batch(), read(DEST)) == 100
            if SOURCES.exists():
                assert install_media(db)[0] == 1200
        api = api_connection(db)
        try:
            verify_permissions(api)
        finally:
            api.close()
        yield db


@pytest.fixture
def db(cluster):
    with cluster, cluster.cursor() as c:
        c.execute(
            "DELETE FROM review_like; DELETE FROM follow; DELETE FROM collection; DELETE FROM shelf_mark"
        )
        c.execute(
            "DELETE FROM rating; DELETE FROM review WHERE author_id IS NOT NULL; DELETE FROM account"
        )
    return cluster


@pytest.fixture
def runtime_db(db):
    conn = api_connection(db)
    try:
        yield conn
    finally:
        conn.close()


@pytest.fixture
def client(db):
    def connect():
        return api_connection(db)

    with TestClient(create_app(connect), base_url="http://testserver/api/v1/") as client:
        yield client


@pytest.fixture
def user(client):
    def make(name):
        data = {"username": name, "password": "pass-test-123"}
        reg = client.post("auth/register", json={**data, "nickname": "用户" + name})
        assert reg.status_code == 201, reg.text
        login = client.post("auth/login", json=data)
        assert login.status_code == 200, login.text
        return reg.json()["id"], {"Authorization": "Bearer " + login.json()["access_token"]}

    return make
