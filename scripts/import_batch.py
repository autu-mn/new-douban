"""Install v1 and load the cleaned snapshot atomically, or verify an identical rerun."""
from contextlib import closing
from datetime import datetime
from decimal import Decimal
import json
import sys

from psycopg2.extras import execute_values, RealDictCursor
from local_pg import connect
from prepare import ROOT, OUT, load_batch


def require(ok, message):
    if not ok:
        raise ValueError(message)


def day(row):
    bits = row["raw_date"].split("-")
    return int(bits[2]) if len(bits)==3 else None


def seed(c, rows):
    work_values=[]
    for r in rows:
        is_archive=r["mode"]=="archive"
        work_values.append((r["kind"],r["id"],r["title"],r["year"],r["month"],day(r),r["publisher"],r["isbn13"],
                            r["synopsis"],r["score10"],r["votes"],r["observed_at"],r["mode"],r["comments_at"],
                            r["details_source"] if is_archive else None,r["comments_source"] if is_archive else None))
    pairs=execute_values(c,"""INSERT INTO work(kind,subject_id,title,release_year,release_month,release_day,publisher,
                   isbn13,synopsis,source_score,source_votes,observed_at,source_mode,comments_observed_at,
                   archive_metadata_url,archive_comments_url)
                   VALUES %s RETURNING kind,subject_id,id""",work_values,fetch=True)
    ids={(k,s):pk for k,s,pk in pairs}
    names=sorted({tag for r in rows for tag in r["tags"]})
    execute_values(c,"INSERT INTO tag(name) VALUES %s ON CONFLICT DO NOTHING",[(tag,) for tag in names])
    c.execute("SELECT name,id FROM tag")
    tags=dict(c.fetchall())
    credits,links,reviews=[],[],[]
    for r in rows:
        wid=ids[r["kind"],r["id"]]
        credits.extend((wid,index,name) for index,name in enumerate(r["creators"],1))
        origin="genre" if r["kind"]=="movie" else "tag_page"
        links.extend((wid,tags[name],origin) for name in r["tags"])
        reviews.extend((wid,rv["key"],rv["stars"],rv["body"]) for rv in r["comments"])
    execute_values(c,"INSERT INTO work_credit(work_id,position,display_name) VALUES %s",credits)
    execute_values(c,"INSERT INTO work_tag(work_id,tag_id,origin) VALUES %s",links)
    execute_values(c,"INSERT INTO review(work_id,source_key,source_stars,body) VALUES %s",reviews)


def verify(conn,rows):
    return _verify_records(conn,rows,course_batch=True)


def _verify_records(conn,rows,*,course_batch):
    with conn.cursor(cursor_factory=RealDictCursor) as c:
        c.execute("""SELECT s.*,w.synopsis FROM sample_overview s JOIN work w ON s.work_id=w.id""")
        by_key={(r["kind"],r["subject_id"]):r for r in c.fetchall()}
    wanted={}
    expected_links=set()
    ids=[]
    for r in rows:
        key=r["kind"],r["id"]
        require(key in by_key,f"missing {key}")
        actual=by_key[key]
        expected=dict(title=r["title"],release_year=r["year"],release_month=r["month"],release_day=day(r),
                      publisher=r["publisher"],isbn13=r["isbn13"],source_score=Decimal(str(r["score10"])),
                      source_votes=r["votes"],source_mode=r["mode"],source_url=r["url"],details_source=r["details_source"],
                      comments_source=r["comments_source"],observed_at=datetime.fromisoformat(r["observed_at"]),
                      comments_observed_at=datetime.fromisoformat(r["comments_at"]),credits=r["creators"],
                      synopsis=r["synopsis"],review_count=len(r["comments"]),unrated=sum(x["stars"] is None for x in r["comments"]))
        for field,value in expected.items():
            require(actual[field]==value,f"{key} field mismatch: {field}")
        pk=actual["work_id"]
        ids.append(pk)
        origin="genre" if r["kind"]=="movie" else "tag_page"
        expected_links.update((pk,name,origin) for name in r["tags"])
        for rv in r["comments"]:
            wanted[pk,rv["key"]]=(rv["stars"],rv["body"],None)
    with conn.cursor() as c:
        if course_batch:
            c.execute("SELECT assert_course_batch(%s::bigint[])",(ids,))
        else:
            c.execute("SELECT assert_seed_complete(%s::bigint[])",(ids,))
        c.execute("""SELECT wt.work_id,t.name,wt.origin FROM work_tag wt JOIN tag t ON wt.tag_id=t.id
                     WHERE wt.work_id=ANY(%s)""",(ids,))
        require(set(c.fetchall())==expected_links,"tag mismatch")
        c.execute("""SELECT work_id,source_key,source_stars,body,author_id FROM review
                     WHERE source_key IS NOT NULL AND work_id=ANY(%s)""",(ids,))
        actual={(w,k):(stars,text,author) for w,k,stars,text,author in c.fetchall()}
        require(actual==wanted,"source review mismatch")
        c.execute("""SELECT kind,source_mode,count(*),sum(review_count)::int,min(review_count),max(review_count),
                            sum(unrated)::int,sum(voters)::int
                     FROM sample_overview WHERE work_id=ANY(%s) GROUP BY kind,source_mode ORDER BY kind""",(ids,))
        fields="kind mode works reviews minimum maximum unrated local_votes".split()
        return [dict(zip(fields,row)) for row in c.fetchall()]


def install(conn,rows,check_only=False):
    with conn.cursor() as c:
        c.execute("SET LOCAL search_path TO public")
        c.execute("SET LOCAL lock_timeout='5s'")
        c.execute("SELECT pg_advisory_xact_lock(72422026)")
        c.execute("SELECT to_regclass('public.work')")
        if not c.fetchone()[0]:
            require(not check_only,"no schema")
            c.execute("SELECT count(*) FROM pg_class WHERE relnamespace='public'::regnamespace")
            require(c.fetchone()==(0,),"public schema is not empty")
            c.execute((ROOT/"schema.sql").read_text(encoding="utf8"))
        c.execute("SELECT count(*) FROM work")
        write=not check_only and c.fetchone()[0]==0
        if write:
            seed(c,rows)
            for table in ("work","tag","work_tag","work_credit","review"):
                c.execute("ANALYZE "+table)
    return {"action":"insert" if write else "verify_only","results":verify(conn,rows)}


def main():
    if sys.argv[1:] not in ([],["--check"]):
        raise SystemExit("usage: python scripts/import_batch.py [--check]")
    rows=load_batch()
    with closing(connect(admin=True)),closing(connect()) as conn:
        with conn:
            report=install(conn,rows,len(sys.argv)>1)
    text=json.dumps(report,indent=2)
    print(text)
    (OUT/"db-check.json").write_text(text,encoding="utf8")


if __name__=="__main__":
    main()
