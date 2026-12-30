"""Exercise the draft in a disposable, loopback-only cluster. No external DB inputs."""
from contextlib import contextmanager
from pathlib import Path
import secrets
import shutil
import socket
import subprocess
import tempfile

import psycopg2

from check import ROOT, read, require


@contextmanager
def sandbox(with_peer=False):
    binaries = Path(shutil.which("pg_ctl") or "").resolve()
    if not binaries.is_file():
        raise RuntimeError("pg_ctl must be on PATH")
    initdb = binaries.with_name("initdb" + binaries.suffix)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    with tempfile.TemporaryDirectory(prefix="pr2_pilot_") as temp:
        base = Path(temp)
        data, pw = base / "data", base / "initpw"
        password = secrets.token_urlsafe(32)
        pw.write_text(password + "\n", encoding="ascii")

        def run(*args):
            # The Windows server can inherit a PIPE write handle from pg_ctl.
            # Use separate log files so start can finish before the server exits.
            run_log = base / (args[-1] + ".log" if args[0] == binaries else "init.log")
            with run_log.open("wb") as output:
                cp = subprocess.run(args, cwd=base, stdin=subprocess.DEVNULL,
                                    stdout=output, stderr=subprocess.STDOUT,
                                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            if cp.returncode:
                print(run_log.read_text(errors="replace")[-1500:])
                if (base / "instance.log").exists():
                    print((base / "instance.log").read_text(errors="replace")[-1200:])
                cp.check_returncode()
        run(initdb, "-D", data, "-U", "pr2_pilot", "--locale=C", "-E", "UTF8",
            "--auth=scram-sha-256", "--pwfile", pw)
        pw.unlink()
        run(binaries, "-D", data, "-l", base / "instance.log", "-o", f"-h 127.0.0.1 -p {port}",
            "-w", "start")
        try:
            db = psycopg2.connect(host="127.0.0.1", port=port, dbname="postgres",
                                  user="pr2_pilot", password=password, connect_timeout=5)
            try:
                with db.cursor() as probe:
                    probe.execute("SHOW data_directory")
                    require(Path(probe.fetchone()[0]).resolve() == data.resolve(), "wrong cluster")
                if with_peer:
                    peer = psycopg2.connect(db.dsn, password=password, connect_timeout=5)
                    try:
                        yield db, peer
                    finally:
                        peer.close()
                else:
                    yield db
            finally:
                db.rollback()
                db.close()
        finally:
            if (data / "postmaster.pid").exists():
                run(binaries, "-D", data, "-m", "fast", "-w", "stop")


def run_checks(cur):
    def query(sql, args=()):
        cur.execute(sql, args)
        return cur.fetchone() if cur.description else None

    def expect(label, sql, wanted, args=()):
        actual = query(sql, args)
        require(actual == wanted, (label, actual, wanted))
        print("PASS", label, actual)

    def reject(label, sql, code, args=()):
        cur.execute("SAVEPOINT negative_test")
        try:
            cur.execute(sql, args)
        except psycopg2.Error as err:
            require(err.pgcode == code, (label, err.pgcode, code))
            print("PASS", label, code)
        else:
            raise AssertionError("invalid statement succeeded: " + label)
        finally:
            cur.execute("ROLLBACK TO SAVEPOINT negative_test")
            cur.execute("RELEASE SAVEPOINT negative_test")

    print("PostgreSQL", query("SHOW server_version")[0])
    cur.execute((ROOT.parent / "schema.sql").read_text(encoding="utf-8"))
    sample = read()
    ids = {}
    for (kind, key), row in sample.items():
        # Sentinel marks a structure test. It must never be exported as source text.
        work = query("""INSERT INTO work(kind,subject_id,title,release_year,release_month,
            isbn13,synopsis,source_score,source_votes,observed_at)
            VALUES (%s,%s,%s,%s,%s,%s,'[TEST ONLY]',%s,%s,now()) RETURNING id""",
            (kind, key, row["title"], *row["ym"], row.get("isbn"), row["score10"],
             row["votes"]))[0]
        ids[kind, key] = work
        for i, name in enumerate(row["creators"], 1):
            query("INSERT INTO work_credit VALUES (%s,%s,%s)", (work, i, name))
        for name in sorted(row["tags"]):
            tag = query("""INSERT INTO tag(name) VALUES (%s) ON CONFLICT(name)
                         DO UPDATE SET name=EXCLUDED.name RETURNING id""", (name,))[0]
            query("INSERT INTO work_tag VALUES (%s,%s,%s)",
                  (work, tag, "genre" if kind == "movie" else "tag_page"))
    expect("works-credits-edges", """SELECT (SELECT count(*) FROM work),
        (SELECT count(*) FROM work_credit),(SELECT count(*) FROM work_tag)""", (6, 8, 11))
    expect("same-title", "SELECT count(distinct kind) FROM work WHERE title='活着'", (2,))
    expect("tag-search", """SELECT count(*) FROM work JOIN work_tag ON work.id=work_id
        JOIN tag ON tag.id=tag_id WHERE tag.name='剧情' AND kind='movie'""", (3,))
    reject("duplicate-source", """INSERT INTO work(kind,subject_id,title,release_year,synopsis,
           source_score,observed_at) SELECT kind,subject_id,title,release_year,synopsis,
           source_score,observed_at FROM work LIMIT 1""", "23505")
    reject("invalid-month", "UPDATE work SET release_month=13", "23514")
    reject("movie-isbn", "UPDATE work SET isbn13='9787506365437' WHERE kind='movie'", "23514")
    m, b = ids["movie", "1307914"], ids["book", "4913064"]
    query("INSERT INTO account(username,password_hash,nickname) VALUES ('a','test','A'),('b','test','B')")
    reject("duplicate-user", "UPDATE account SET username='a' WHERE id=2", "23505")
    query("INSERT INTO shelf_mark(user_id,work_id,state) VALUES (1,%s,'done')", (m,))
    query("""INSERT INTO review(work_id,source_key,body) VALUES (%s,'sample:1','demo')""", (m,))
    reject("duplicate-sample", """INSERT INTO review(work_id,source_key,body)
           VALUES (%s,'sample:1','demo')""", "23505", (m,))
    reject("no-author-or-key", "INSERT INTO review(work_id,body) VALUES (%s,'demo')", "23514", (m,))
    query("INSERT INTO follow(follower_id,followed_id) VALUES(2,1)")
    reject("duplicate-follow", "INSERT INTO follow(follower_id,followed_id) VALUES(2,1)", "23505")
    reject("self-follow", "INSERT INTO follow(follower_id,followed_id) VALUES(1,1)", "23514")
    stats = "SELECT voters,mean_stars,star1,star2,star3,star4,star5 FROM rating_stats WHERE work_id=%s"
    empty = (0, None, 0, 0, 0, 0, 0)
    expect("source-not-vote", stats, empty, (m,))
    post = "INSERT INTO rating(user_id,work_id,stars) VALUES(%s,%s,%s)"
    for val, code in [(0, "23514"), (6, "23514"), (None, "23502")]:
        reject(f"stars-{val}", post, code, (1, m, val))
    query(post, (1, m, 5))
    reject("duplicate-vote", post, "23505", (1, m, 4))
    expect("one", stats, (1, 5, 0, 0, 0, 0, 1), (m,))
    query(post, (2, m, 3))
    rid = query("""INSERT INTO review(work_id,author_id,body)
                    VALUES (%s,1,'local') RETURNING id""", (m,))[0]
    expect("two-after-tags-and-reviews", stats, (2, 4, 0, 0, 1, 0, 1), (m,))
    feed = "SELECT count(*) FROM followed_activity WHERE viewer_id=2"
    expect("feed", feed, (2,))
    query("UPDATE rating SET stars=1 WHERE user_id=1")
    expect("change", stats, (2, 2, 1, 0, 1, 0, 0), (m,))
    query("DELETE FROM rating WHERE user_id=2")
    expect("remove-one", stats, (1, 1, 1, 0, 0, 0, 0), (m,))
    query("DELETE FROM rating WHERE user_id=1")
    expect("remove-last", stats, empty, (m,))
    query(post, (1, b, 4))
    expect("book-same-title-separate", stats, empty, (ids["movie", "1292365"],))
    expect("book-ranked", """SELECT work_id FROM rating_stats WHERE voters>0
           ORDER BY mean_stars DESC, voters DESC, work_id LIMIT 1""", (b,))
    expect("mark-and-reviews-remain", """SELECT (SELECT count(*) FROM shelf_mark),
           (SELECT count(*) FROM review)""", (1, 2))
    query("DELETE FROM follow")
    expect("unfollow", feed, (0,))
    like = "INSERT INTO review_like VALUES (%s,2)"
    query(like, (rid,))
    reject("duplicate-like", like, "23505", (rid,))
    expect("likes", "SELECT likes FROM review_stats WHERE review_id=%s", (1,), (rid,))
    query("DELETE FROM review WHERE id=%s", (rid,))
    expect("cascade-likes", "SELECT count(*) FROM review_like", (0,))
    query("INSERT INTO collection(owner_id,kind,name) VALUES(1,'book','list')")
    item = "INSERT INTO collection_item(collection_id,work_id) VALUES (1,%s)"
    query(item, (b,))
    reject("wrong-work-kind", item, "23514", (m,))
    reject("wrong-list-kind", "UPDATE collection SET kind='movie' WHERE id=1", "23514")
    reject("duplicate-item", item, "23505", (b,))
    query("DELETE FROM collection WHERE id=1")
    expect("cascade-items-only", """SELECT (SELECT count(*) FROM collection_item),
           (SELECT count(*) FROM work)""", (0, 6))


if __name__ == "__main__":
    with sandbox() as conn, conn.cursor() as cursor:
        run_checks(cursor)
    print("ROLLBACK; temporary cluster stopped and removed.")
