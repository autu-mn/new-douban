"""Check only temporary clusters. First capture the legacy behavior, then retest the final schema."""
from pathlib import Path
from contextlib import closing
import sys
import psycopg2
from verify_pg import sandbox

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/"scripts")]
from import_batch import install,require,verify
from prepare import load_batch
from hashlib import sha256
from enrich import read,DEST,migrate_and_load
from import_media import install_media
from setup_api import install_permissions,verify_permissions

CASES=[
 ("score 10.04","UPDATE work_reference SET score=10.04 WHERE work_id=1 RETURNING score","23514"),
 ("percent rounded","UPDATE work_reference SET pct=ARRAY[50.01,30,10,5,5] WHERE work_id=1 RETURNING pct[1]","23514"),
 ("price NaN","UPDATE book_fact SET price_cny='NaN' WHERE work_id=2 RETURNING price_cny","23514"),
 ("fractional cent","UPDATE book_fact SET price_cny=28.004 WHERE work_id=2 RETURNING price_cny","23514"),
 ("blank binding","UPDATE book_fact SET binding='　' WHERE work_id=2 RETURNING 1","23514"),
 ("NULL in genres","UPDATE film_fact SET genres=ARRAY[NULL]::text[] WHERE work_id=1 RETURNING 1","23514"),
 ("nested regions","UPDATE film_fact SET regions=ARRAY[['a','b']] WHERE work_id=1 RETURNING 1","23514"),
 ("empty alias","UPDATE film_fact SET aliases=ARRAY[' '] WHERE work_id=1 RETURNING 1","23514"),
 ("blank cover evidence","UPDATE cover_asset SET matched_by=' ' WHERE work_id=1 RETURNING 1","23514"),
 ("NULL nickname","UPDATE review_source_detail SET public_name=NULL WHERE work_id=1 RETURNING 1","23502"),
 ("NULL useful","UPDATE review_source_detail SET useful_count=NULL WHERE work_id=1 RETURNING 1","23502"),
 ("NULL publication","UPDATE review_source_detail SET source_time=NULL WHERE work_id=1 RETURNING 1","23502"),
 ("time reversed","UPDATE review_source_detail SET source_time=observed_at+interval '1 day' WHERE work_id=1 RETURNING 1","23514"),
]


def cases(c,strict):
    for name,stmt,code in CASES:
        c.execute("SAVEPOINT attempt")
        try:
            c.execute(stmt)
            value=c.fetchone()
            require(value is not None,name)
            print(name,"accepted",value[0])
            require(not strict,"accepted invalid value: "+name)
        except psycopg2.Error as ex:
            print(name,"rejected",ex.pgcode)
            require(ex.pgcode==code and strict,name+": "+str(ex))
        finally:
            c.execute("ROLLBACK TO attempt")
            c.execute("RELEASE attempt")


def previous_schema():
    """Reconstruct only the original PR2 v4 DDL, checking the saved pre-review digest."""
    old=(ROOT/"schema.sql").read_text("utf8").split("-- BEGIN INTEGRITY V5")[0].rstrip()+"\n"
    old=old.replace("v5，","v4，").replace("score numeric NOT NULL CHECK(score",
         "score numeric(3,1) NOT NULL CHECK(score").replace("pct numeric[]","pct numeric(4,1)[]")
    old=old.replace("price_cny numeric NOT","price_cny numeric(9,2) NOT")
    require(sha256(old.encode()).hexdigest()=="f8c9bdcf992d5cb9c8d8a50e8acea5e80a81b1980c02d594abe577a99ebe0804",
            "v4 fixture no longer matches the baseline")
    return old


def run():
    rows=load_batch()
    before="--before" in sys.argv
    with sandbox() as db:
        with db,db.cursor() as c:
            if before or "--upgrade" in sys.argv:
                c.execute(previous_schema())
            install(db,rows)
        migrate_and_load(db,rows,read(DEST))
        install_media(db)
        install_permissions(db,db.info.password)
        print("PG",db.server_version,"legacy" if before else "final",flush=True)
        if "--upgrade" in sys.argv:
            from migrate_v5 import migrate
            with db,db.cursor() as c:
                c.execute("UPDATE book_fact SET price_cny='NaN' WHERE work_id=2 RETURNING work_id")
                require(c.fetchone()==(2,),"fixture not found")
            try:
                migrate(db)
                raise AssertionError("invalid legacy row silently accepted")
            except psycopg2.errors.CheckViolation:
                with db,db.cursor() as c:
                    c.execute("""SELECT count(*) FROM reference_detail WHERE
                      to_regprocedure('assert_final_batch(bigint[])') IS NULL AND
                      (SELECT atttypmod FROM pg_attribute WHERE attrelid='book_fact'::regclass AND attname='price_cny')>=0""")
                    require(c.fetchone()==(100,),"old view or decimal type not restored")
                    original=next(x["reference"]["book"]["price_cny"] for x in read(DEST)
                                  if x["kind"]=="book" and x["subject_id"]=="4913064")
                    c.execute("UPDATE book_fact SET price_cny=%s WHERE work_id=2",(original,))
                    print("PASS failed upgrade rolled back view and types")
            require(migrate(db) and not migrate(db),"upgrade must be idempotent")
            print("PASS migrated twice")
        with closing(psycopg2.connect(db.dsn,user="pr2_api",password=db.info.password)) as api:
            verify_permissions(api)
            with api,api.cursor() as c:
                c.execute("SELECT count(*) FROM reference_detail")
                require(c.fetchone()==(100,),"view visibility")
        with db,db.cursor() as c:
            cases(c,not before)
            if not before:
                from migrate_v5 import verify_final
                verify_final(c,rows)
                for table,condition in [("film_release","work_id=1"),("book_fact","work_id=2"),
                        ("review_source_detail","work_id=2"),("cover_asset","work_id=3"),
                        ("detail_credit","work_id=1 AND role='director'")]:
                    c.execute("SAVEPOINT missing")
                    try:
                        c.execute(f"DELETE FROM {table} WHERE {condition}")
                        verify_final(c,rows)
                        raise AssertionError(table)
                    except psycopg2.errors.CheckViolation:
                        print("PASS incomplete batch blocked",table)
                        c.execute("ROLLBACK TO missing")
                verify_final(c,rows)
                print("PASS final batch, including restored savepoints")
            print(verify(db,rows))
        print("PASS isolation and full comparison")


if __name__=="__main__":
    run()
