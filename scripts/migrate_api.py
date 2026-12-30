"""Apply the additive v2 block from the canonical DDL only to the verified project instance."""

from contextlib import closing
from local_pg import connect
from prepare import ROOT


def migrate(conn):
    sql = (ROOT / "schema.sql").read_text(encoding="utf8")
    block = sql.split("-- BEGIN API V2\n")[1].split("-- END API V2")[0]
    with conn, conn.cursor() as c:
        c.execute("SET LOCAL search_path TO public")
        c.execute("SET LOCAL lock_timeout='5s'")
        c.execute("SELECT pg_advisory_xact_lock(72422026)")
        c.execute("SELECT count(*) FROM sample_overview")
        c.execute("SELECT to_regclass('public.auth_session')")
        fresh = c.fetchone()[0] is None
        if fresh:
            c.execute(block)
        c.execute("SELECT token_digest,user_id,created_at,expires_at FROM auth_session LIMIT 0")
        c.execute(
            "SELECT count(*) FROM pg_indexes WHERE schemaname='public' AND tablename='auth_session' AND indexname IN ('session_user_idx','session_expiry_idx','auth_session_pkey')"
        )
        if c.fetchone()[0] != 3:
            raise RuntimeError("Unexpected session indexes")
    return fresh


if __name__ == "__main__":
    with closing(connect(admin=True)), closing(connect()) as conn:
        print("v2 applied" if migrate(conn) else "v2 already present")
