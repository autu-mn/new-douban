"""Extended SQL tests. Never accepts an external database or credentials."""
from concurrent.futures import ThreadPoolExecutor
from time import monotonic, sleep

import psycopg2

from check import require
from verify_pg import run_checks, sandbox


def scalar(cur, sql, params=None):
    cur.execute(sql, params)
    return cur.fetchone()[0]


def passed(label, detail):
    print("PASS", label, detail)


def check(cur, label, sql, expected, params=None):
    value = scalar(cur, sql, params)
    require(value == expected, (label, expected, value))
    passed(label, value)


def reject(cur, label, sql, state="23514"):
    cur.execute("SAVEPOINT bad")
    try:
        cur.execute(sql)
    except psycopg2.Error as ex:
        require(ex.pgcode == state, (label, ex.pgcode, state, ex.diag.message_primary))
        passed(label, ex.pgcode)
    else:
        raise AssertionError("expected rejection: " + label)
    finally:
        cur.execute("ROLLBACK TO bad; RELEASE bad")


def integrity(c):
    # Isolated, deterministic test identities, following the basic regression.
    c.execute("DELETE FROM rating; DELETE FROM review; DELETE FROM follow")
    c.execute("INSERT INTO account(username,password_hash,nickname) VALUES('third','test','C')")
    c.execute("""INSERT INTO review(author_id,work_id,body) VALUES(1,1,'A'),(2,1,'B');
                 INSERT INTO review_like SELECT id,2 FROM review WHERE author_id=1;
                 INSERT INTO rating(user_id,work_id,stars) VALUES(1,1,5);
                 INSERT INTO collection(owner_id,kind,name) VALUES(1,'book','B');
                 INSERT INTO collection_item(collection_id,work_id) SELECT id,1 FROM collection""")
    cases = [
        ("fractional-insert", "INSERT INTO rating(user_id,work_id,stars) VALUES(2,1,3.5)"),
        ("fractional-update", "UPDATE rating SET stars=5.01"),
        ("nan", "UPDATE rating SET stars='NaN'"),
        ("source-overflow", "UPDATE work SET source_score=10.04"),
        ("source-precision", "UPDATE work SET source_score=9.44"),
        ("mixed-blank", "UPDATE review SET body=E'\\t\\n　'"),
        ("blank-login", "UPDATE account SET username=E'\\t' WHERE id=1"),
        ("padded-tag", "UPDATE tag SET name='　剧情' WHERE name='剧情'"),
        ("isbn-check-digit", "UPDATE work SET isbn13='9787506365435' WHERE kind='book'"),
        ("isbn-letters", "UPDATE work SET isbn13='abc' WHERE kind='book'"),
        ("self-like-insert", "INSERT INTO review_like SELECT id,1 FROM review WHERE author_id=1"),
        ("self-like-update", "UPDATE review_like SET user_id=1"),
        ("reassign-author", "UPDATE review SET author_id=2 WHERE author_id=1"),
        ("move-review", "UPDATE review SET work_id=2"),
        ("fake-source", "INSERT INTO review(work_id,author_id,source_key,body) VALUES(1,1,'f','x')"),
        ("fractional-source-star", "INSERT INTO review(work_id,source_key,body,source_stars) VALUES(1,'x','y',2.4)"),
        ("shift-vote", "UPDATE rating SET user_id=2"),
        ("retype-work", "UPDATE work SET kind='book' WHERE kind='movie'"),
        ("swap-item", "UPDATE collection_item SET work_id=(SELECT min(id) FROM work WHERE kind='movie')"),
        ("wrong-parent", "UPDATE collection SET kind='movie'"),
        ("invalid-mark", "UPDATE shelf_mark SET state='maybe'"),
        ("missing-work", "INSERT INTO collection_item SELECT id,-1,'',now() FROM collection", "23503"),
        ("orphan-like", "INSERT INTO review_like VALUES(-1,1)", "23503"),
        ("manual-url", "UPDATE work SET source_url='x'", "428C9"),
        ("empty-batch", "SELECT assert_seed_complete('{}')"),
        ("invalid-subject", """INSERT INTO work(kind,subject_id,title,release_year,synopsis,
          source_score,observed_at) VALUES('movie','0','T',2000,'x',8,now())"""),
        ("unknown-seed-id", "SELECT assert_seed_complete(ARRAY[-1])"),
        ("local-review-not-seed", "SELECT assert_seed_complete(ARRAY[1])"),
    ]
    for case in cases:
        reject(c, *case)
    check(c, "url", "SELECT source_url FROM work WHERE id=1", "https://book.douban.com/subject/4913064/")
    check(c, "same-key-different-kind", """INSERT INTO work(kind,subject_id,title,release_year,
        synopsis,source_score,observed_at) VALUES('movie','4913064','TEST ONLY',2001,'x',9,now())
        RETURNING kind""", "movie")
    c.execute("DELETE FROM work WHERE kind='movie' AND subject_id='4913064'")
    c.execute("CREATE TEMP TABLE original_time AS SELECT created_at, updated_at FROM rating")
    c.execute("""UPDATE rating SET stars=4,created_at='1990-01-01',updated_at='1990-01-01';
                 UPDATE review SET body='edit';
                 UPDATE shelf_mark SET state='wish'""")
    check(c, "preserve-publish-time", """SELECT r.created_at=o.created_at AND r.updated_at>o.updated_at
          FROM rating r,original_time o""", True)
    check(c, "mark-changed", "SELECT state FROM shelf_mark", "wish")
    check(c, "multiple-local-reviews", """INSERT INTO review(work_id,author_id,body)
          VALUES(1,1,'second') RETURNING author_id""", 1)
    c.execute("SAVEPOINT batch")
    c.execute("DELETE FROM work_credit WHERE work_id=2; DELETE FROM work_tag WHERE work_id=2")
    check(c, "three-missing-fields", "SELECT count(*) FROM seed_gaps WHERE work_id=2", 3)
    c.execute("ROLLBACK TO batch")
    # Repeat a seed upsert without attempting to update a local review.
    stmt = """INSERT INTO review(work_id,source_key,body) SELECT id,'probe','seed' FROM work
              ON CONFLICT(work_id,source_key) DO UPDATE SET body=excluded.body
              WHERE review.body IS DISTINCT FROM excluded.body"""
    c.execute(stmt)
    require(c.rowcount == 6, c.rowcount)
    c.execute(stmt)
    require(c.rowcount == 0, c.rowcount)
    c.execute("SELECT assert_seed_complete(ARRAY(SELECT id FROM work))")
    reject(c, "duplicate-batch-id", "SELECT assert_seed_complete(ARRAY[1,1])")
    reject(c, "null-batch-id", "SELECT assert_seed_complete(ARRAY[1,NULL])")
    check(c, "repeat-seed-preserves-local", "SELECT count(*) FROM review", 9)
    check(c, "no-gaps", "SELECT count(*) FROM seed_gaps", 0)
    # Two users can rate a title even if it has several tags and local reviews.
    c.execute("""INSERT INTO review(work_id,author_id,body) VALUES(5,1,'local');
                 INSERT INTO rating(user_id,work_id,stars) VALUES(1,5,3),(2,5,5)""")
    check(c, "fanout-counterexample", """SELECT count(*) FROM rating r
           JOIN work_tag USING(work_id) JOIN review USING(work_id) WHERE work_id=5""", 12)
    check(c, "fanout-correct-voters", "SELECT voters FROM rating_stats WHERE work_id=5", 2)
    c.execute("DELETE FROM review WHERE work_id=5 AND author_id=1")
    c.execute("SAVEPOINT failed_import")
    try:
        c.execute("""UPDATE work SET title='TEMP' WHERE id=1;
                     DELETE FROM work_credit WHERE work_id=1;
                     SELECT assert_seed_complete(ARRAY[1])""")
    except psycopg2.Error as exc:
        require(exc.pgcode == '23514', str(exc))
        c.execute("ROLLBACK TO failed_import")
    else:
        raise AssertionError("incomplete batch went through")
    check(c, "rollback-batch", "SELECT title FROM work WHERE id=1", "活着")
    c.execute("""DELETE FROM rating;
        INSERT INTO rating(user_id,work_id,stars) VALUES(1,1,4),(1,2,5),(2,2,3),(1,3,4);
        INSERT INTO follow(follower_id,followed_id) VALUES(2,1),(1,2)""")
    check(c, "ranking-ties", """SELECT array_agg(work_id ORDER BY mean_stars DESC,voters DESC,work_id)
          FROM rating_stats WHERE voters>0""", [2, 1, 3])
    check(c, "distribution", """SELECT bool_and(star1+star2+star3+star4+star5=voters
          AND (voters=0 OR (star1+2*star2+3*star3+4*star4+5*star5)::numeric/voters=mean_stars))
          FROM rating_stats""", True)
    check(c, "feed-no-external", "SELECT count(*) FROM followed_activity WHERE viewer_id=2", 5)
    check(c, "no-third-party-feed", """SELECT count(*) FROM followed_activity WHERE viewer_id=
          (SELECT id FROM account WHERE username='third')""", 0)
    check(c, "reciprocal-follow", "SELECT count(*) FROM follow", 2)
    c.execute("DELETE FROM review_like; DELETE FROM rating; DELETE FROM follow")


def overlapping_writes(db, peer):
    """Observe the wait in pg_blocking_pids before resolving the first transaction."""
    def submit(stmt):
        try:
            with peer.cursor() as other:
                other.execute("SET LOCAL statement_timeout = '8s'")
                other.execute(stmt)
            peer.commit()
            return "committed"
        except psycopg2.Error as ex:
            peer.rollback()
            return ex.pgcode

    with db.cursor() as c, ThreadPoolExecutor(max_workers=1) as pool:
        rid = scalar(c, "SELECT min(id) FROM review WHERE author_id=1")
        cases = [
            ("rating", "INSERT INTO rating(user_id,work_id,stars) VALUES(1,1,5)", True),
            ("like", f"INSERT INTO review_like VALUES({rid},2)", True),
            ("follow", "INSERT INTO follow(follower_id,followed_id) VALUES(1,2)", True),
            ("rollback", "INSERT INTO rating(user_id,work_id,stars) VALUES(2,2,3)", False),
        ]
        for label, sql, commit in cases:
            c.execute(sql)
            future = pool.submit(submit, sql)
            end = monotonic() + 5
            try:
                while not scalar(c, "SELECT pg_backend_pid()=ANY(pg_blocking_pids(%s))",
                                 (peer.get_backend_pid(),)):
                    require(monotonic() < end and not future.done(), label + ": no observed wait")
                    sleep(0.02)
            except BaseException:
                db.rollback()
                raise
            db.commit() if commit else db.rollback()
            actual = future.result(timeout=10)
            require(actual == ("23505" if commit else "committed"), actual)
            passed("concurrent-" + label, "wait observed, peer=" + actual)
        check(c, "race-counts", """SELECT ARRAY[(SELECT count(*) FROM rating),
               (SELECT count(*) FROM review_like),(SELECT count(*) FROM follow)]""", [2, 1, 1])


def plans(c):
    c.execute("""INSERT INTO work(kind,subject_id,title,release_year,synopsis,source_score,observed_at)
                 SELECT 'movie', (70000000+i)::text,
                 CASE WHEN i=518 THEN 'test-needle' ELSE 'test-'||i END, 2000,'test',8,now()
                 FROM generate_series(1,10000) i;
                 ANALYZE work""")
    def sample(label, condition):
        plan = scalar(c, "EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) SELECT id FROM work WHERE " +
                      condition)[0]["Plan"]
        require(plan["Actual Rows"] == 1, label)
        print("PLAN", label, plan["Node Type"], plan.get("Index Name", ""),
              "rows", plan["Actual Rows"], "filtered", plan.get("Rows Removed by Filter", 0),
              "shared_blocks", plan["Shared Hit Blocks"] + plan["Shared Read Blocks"])
    sample("title-equals", "title='test-needle'")
    sample("contains", "title ILIKE '%needle%'")
    if scalar(c, "SELECT EXISTS (SELECT FROM pg_available_extensions WHERE name='pg_trgm')"):
        c.execute("""CREATE EXTENSION pg_trgm;
                     CREATE INDEX probe_only_trgm ON work USING gin(title gin_trgm_ops);
                     ANALYZE work""")
        sample("optional-trgm", "title ILIKE '%needle%'")


if __name__ == "__main__":
    with sandbox(with_peer=True) as (db, peer):
        with db.cursor() as c:
            run_checks(c)
            integrity(c)
        db.commit()  # visible to the second connection, only in this disposable instance
        overlapping_writes(db, peer)
        with db.cursor() as c:
            plans(c)
    print("Disposable instance stopped and removed.")
