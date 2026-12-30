"""Install a dedicated API role on the verified PR2 instance, without changing existing logins."""

import json
import secrets
from contextlib import closing

import psycopg2
from psycopg2 import sql
from psycopg2.extensions import encrypt_password

from local_pg import BASE, DB, HOST, config, connect
from prepare import ROOT

API = BASE / "api.json"
ROLE = "pr2_api"


def install_permissions(conn, password, allow_existing=False):
    with conn, conn.cursor() as c:
        c.execute("SET LOCAL search_path TO public")
        c.execute("SET LOCAL lock_timeout='5s'")
        c.execute("SELECT pg_advisory_xact_lock(72422026)")
        c.execute("SELECT user_id FROM auth_session LIMIT 0")
        c.execute("SELECT 1 FROM pg_roles WHERE rolname=%s", (ROLE,))
        if c.fetchone():
            if not allow_existing:
                raise RuntimeError("Refusing to reuse an unknown login")
            return False
        c.execute("REVOKE CREATE ON SCHEMA public FROM PUBLIC")
        c.execute(
            "CREATE ROLE pr2_api LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS PASSWORD %s",
            (encrypt_password(password, ROLE, conn, algorithm="scram-sha-256"),),
        )
        c.execute(
            sql.SQL("GRANT CONNECT ON DATABASE {} TO pr2_api").format(
                sql.Identifier(conn.info.dbname)
            )
        )
        c.execute((ROOT / "design/api_permissions.sql").read_text(encoding="utf8"))
    return True


def verify_permissions(conn):
    with conn, conn.cursor() as c:
        c.execute(
            """SELECT current_user, row_security_active('public.review'),
                     has_schema_privilege('public','CREATE'),
                     has_any_column_privilege('work','UPDATE'),
                     has_table_privilege('review','TRUNCATE'),
                     has_column_privilege('review','body','UPDATE'),
                     has_table_privilege('sample_overview','SELECT')"""
        )
        if c.fetchone() != (ROLE, True, False, False, False, True, True):
            raise RuntimeError("Unexpected API privileges")


def main():
    cfg = config()
    known = API.exists()
    info = dict(host=HOST, port=cfg["port"], user=ROLE, dbname=DB)
    if known:
        saved = json.loads(API.read_text(encoding="utf8"))
        if any(saved[k] != v for k, v in info.items()):
            raise RuntimeError("Unexpected local API configuration")
        info["password"] = saved["password"]
    else:
        info["password"] = secrets.token_urlsafe(32)
    with closing(connect(admin=True)), closing(
        psycopg2.connect(
            host=HOST,
            port=cfg["port"],
            dbname=DB,
            user="pr2_admin",
            password=cfg["admin_password"],
            connect_timeout=5,
        )
    ) as admin:
        created = install_permissions(admin, info["password"], known)
    if not known:
        with API.open("x", encoding="ascii") as f:
            json.dump(info, f, indent=2)
        API.chmod(0o600)
    with closing(psycopg2.connect(**info, connect_timeout=5)) as app:
        verify_permissions(app)
    print("API role created and verified" if created else "Existing API role verified")


if __name__ == "__main__":
    main()
