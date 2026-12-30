"""Verified v4 overlay. The v2 sample, v3 facts and site accounts never change."""
import json
from pathlib import Path
from contextlib import closing, nullcontext
from datetime import datetime
from hashlib import sha256
import re

from psycopg2.extras import execute_values
from import_batch import verify, require
from prepare import ROOT, PRIVATE, load_batch, validate_attribution
from local_pg import connect
from migrate_v5 import installed, upgrade_ddl, verify_final

ART=PRIVATE/"artwork"
SOURCES=PRIVATE/"clean/attribution"


def read(path):
    return json.loads(path.read_text("utf8"))


def inputs(rows, ids, sources=SOURCES):
    facts, files=[],[]
    for w in rows:
        stem=w["kind"]+"-"+w["id"]
        wid=ids[w["kind"],w["id"]]
        meta=read(sources/(stem+".json"))
        validate_attribution(w,meta)
        for item in meta["items"]:
            facts.append((wid,item["key"],item["nickname"],item["useful"],
                          datetime.fromisoformat(item["published"]),
                          datetime.fromisoformat(meta["observed"]),meta["source"]))
        require((ART/(stem+".json")).is_file(),"missing artwork metadata "+stem)
        x=read(ART/(stem+".json"))
        require(re.fullmatch(stem+r"\.(jpg|png|webp)",x["file"]) and x["kind"]==w["kind"]
                and x["subject_id"]==w["id"],"file identity "+stem)
        require(x["sha256"]==sha256((ART/x["file"]).read_bytes()).hexdigest(),"file hash "+stem)
        match=w["isbn13"] or ids["imdb",wid]
        if stem=="book-38479655" and x["provider"]=="中国作家网":
            require(w["title"]=="智慧动物" and w["publisher"]=="译林出版社","edition mismatch")
            match="智慧动物 · 汉娜·阿伦特 · 译林出版社"
        require(x["matched_by"]==match,"edition mismatch "+stem)
        files.append((wid,x["file"],x["sha256"],x["width"],x["height"],x["provider"],
                      x["source"],x["page"],x["matched_by"],datetime.fromisoformat(x["observed"])))
    require(len(set(r[2] for r in files))==len(files),"duplicate image")
    return facts,files


def install_media(db,*,batch=None,sources=SOURCES):
    rows=load_batch() if batch is None else batch
    ddl=(ROOT/"schema.sql").read_text("utf8").split("-- BEGIN MEDIA V4\n")[1].split("-- END MEDIA V4")[0]
    with (db if batch is None else nullcontext()),db.cursor() as c:
        c.execute("SET LOCAL search_path TO public")
        c.execute("SET LOCAL lock_timeout='5s'")
        c.execute("SELECT pg_advisory_xact_lock(72422026)")
        verify(db,rows)
        c.execute("SELECT to_regclass('public.review_source_detail')")
        if c.fetchone()[0] is None:
            c.execute(ddl)
            upgrade_ddl(c)
        c.execute("SELECT kind,subject_id,id FROM work")
        ids={(a,b):wid for a,b,wid in c.fetchall()}
        c.execute("SELECT work_id,imdb FROM film_fact")
        ids.update({("imdb",wid):imdb for wid,imdb in c.fetchall()})
        facts,files=inputs(rows,ids,sources)
        for table,values in [("review_source_detail",facts),("cover_asset",files)]:
            if values:
                execute_values(c,f"INSERT INTO {table} VALUES %s ON CONFLICT DO NOTHING",values)
            c.execute(f"SELECT * FROM {table} WHERE work_id=ANY(%s)",([r[0] for r in values],))
            require(set(c.fetchall())==set(values),"conflicting overlay "+table)
        if installed(c):
            verify_final(c,rows)
        c.execute("SELECT 1 FROM pg_roles WHERE rolname='pr2_api'")
        if c.fetchone():
            c.execute("GRANT SELECT ON review_source_detail,cover_asset TO pr2_api")
    return len(facts),len(files)


if __name__=="__main__":
    with closing(connect(admin=True)),closing(connect()) as db:
        print("Verified review rows, cover files",install_media(db))
