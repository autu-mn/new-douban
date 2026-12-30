"""Build a provenance-aware detail batch, then add or verify it in a single transaction."""
from contextlib import closing, nullcontext
from datetime import date
from decimal import Decimal
import json
import re
import sys

from psycopg2.extras import execute_values
from import_batch import require, verify
from local_pg import connect
from prepare import ROOT, load_batch
from collect_books import save

CACHE = ROOT / "private/extras"
DEST = ROOT / "private/clean/details.json"
# Matched by edition ISBN. Only use if the corresponding value was absent on Douban.
PRICES = {
    "9787101170702": ("92.00", "https://m.dushu.com/book/14196695/"),
    "9787513952613": ("52.00", "https://ilixiangguo.cn/book/book/view/id/2097"),
}
PAGES = {
    "9787572632303": (260, "https://item.kongfz.com/item/book/20936070"),
    "9787580812315": (220, "https://www.books.com.tw/products/CN18146855?loc=P_0003_015"),
}


def parts(s):
    return [x.strip() for x in s.split("/") if x.strip()]


def person(role, name, pos, key=None):
    return dict(role=role, name=name.strip(), position=pos, person_key=key or None)


def film_profile(w, cache):
    public = CACHE / f"movie-{w['id']}.json"
    if public.exists():
        row = read(public)
        require(row["id"]==w["id"] and row["url"]==w["url"], "film identity")
        film = row["film"]
        return dict(cover_url=row["cover_url"], data_url=row["url"], retrieved_at=row["observed"],
                    score=float(row["score"]), votes=int(row["votes"]), pct=row["pct"],
                    source_comments=row.get("source_comments"), people=row["people"],
                    film=film, book=None)
    m = cache["rows"][w["id"]]
    require(m["movie_url"] == w["url"] and w["title"].startswith(m["movie_name"]), "film identity")
    people = []
    for role, prefix in (("director","director"), ("writer","scriptwriter"), ("actor","actor")):
        if not m[prefix+"_names"]:
            continue
        names = m[prefix+"_names"].split("/")
        ids = m[prefix+"_id"].split("/")
        require(len(names)==len(ids), "ambiguous people")
        people.extend(person(role,n,i,p) for i,(n,p) in enumerate(zip(names,ids),1))
    releases = []
    # Slashes within a market, e.g. 爱尔兰/英国, are part of the label.
    for entry in re.split(r"/(?=\d{4}-)",m["上映日期"]):
        match = re.fullmatch(r"(\d{4}-\d\d-\d\d)(?:\((.+)\))?", entry)
        require(match is not None, entry)
        releases.append(dict(date=date.fromisoformat(match[1]).isoformat(),market=match[2]))
    film = dict(imdb=m["IMDb"], runtime_minutes=int(re.match(r"\d+",m["片长"])[0]),
                versions=parts(m["片长"]),regions=parts(m["制片国家/地区"]),languages=parts(m["语言"]),
                genres=parts(m["类型"]),aliases=parts(m["又名"]),releases=releases)
    # The old archive's comment total cannot be paired with this later rating snapshot.
    return dict(cover_url=m["img_url"], data_url=cache["source"],retrieved_at=cache["observed"],
                score=float(m["score"]),votes=int(Decimal(m["score_amt"])),
                pct=[float(x.rstrip("%")) for x in parts(m["rate"])], source_comments=None,
                people=people,film=film,book=None)


def book_profile(w, cache):
    a = cache["attrs"]
    isbn = w["isbn13"]
    require(cache["id"]==w["id"] and a["ISBN"]==isbn and cache["url"]==w["url"],"book identity")
    people = []
    for label,role in (("作者","author"),("译者","translator"),("绘者","illustrator"),
                       ("校注","annotator"),("编者","editor")):
        names = parts(a.get(label,""))
        if isbn=="9787101170702" and label=="作者":
            names = ["(明) 吴承恩"]  # another author field contains the separate annotator
        if w["id"]=="26426745" and label=="校注" and names==["穆 公","穆公"]:
            names=["穆公"]
        people.extend(person(role,name,i) for i,name in enumerate(names,1))
    pages, pages_source = (int(a["页数"]), None) if a.get("页数") else PAGES[isbn]
    price, price_source = (a["定价"],None) if a.get("定价") else PRICES[isbn]
    require(re.fullmatch(r"\d+(?:[.,]\d{1,2})?元?",price),price)
    price = Decimal(price.rstrip("元").replace(",","."))
    contents = cache["contents"].removesuffix("\n)").strip() or None
    book = dict(pages=pages, binding=a["装帧"],price_cny=float(price),price_raw=a.get("定价"),
                original_title=a.get("原作名"),imprint=a.get("出品方"),series=a.get("丛书"),
                biography=cache["bio"] or None,contents=contents,
                pages_source=pages_source,price_source=price_source)
    count = re.search(r"全部\s*(\d+)\s*条",cache["comment_label"])
    return dict(cover_url=cache["cover"],data_url=w["url"],retrieved_at=cache["observed"],
                score=float(cache["score"]),votes=int(cache["votes"]),pct=cache["pct"],
                source_comments=int(count[1]) if count else None,people=people,book=book,film=None)


def read(p):
    return json.loads(p.read_text(encoding="utf8"))


def build(rows):
    cache = read(CACHE/"film_profiles.json")
    batch = []
    for w in rows:
        ref = (film_profile(w,cache) if w["kind"]=="movie" else
               book_profile(w, read(CACHE/f"book-{w['id']}.json")))
        require(re.fullmatch(r"https://img\d+\.doubanio\.com/view/(?:photo/s_ratio_poster|subject/s)/public/[ps]\d+\.(jpg|webp)",ref["cover_url"]),w["id"])
        require(len(ref["pct"])==5 and abs(sum(ref["pct"])-100)<=0.3,w["id"])
        batch.append(dict(kind=w["kind"],subject_id=w["id"],reference=ref))
    return batch


def migrate_and_load(conn,rows,batch,*,outer_transaction=False):
    ddl = (ROOT/"schema.sql").read_text("utf8").split("-- BEGIN DETAIL V3\n")[1].split("-- END DETAIL V3")[0]
    by_key = {(w["kind"],w["subject_id"]): w["reference"] for w in batch}
    require(len(batch)==len(by_key)==100 and set(by_key)=={(w["kind"],w["id"]) for w in rows}, "key mismatch")
    with (nullcontext() if outer_transaction else conn), conn.cursor() as c:
        c.execute("SET LOCAL search_path TO public")
        c.execute("SET LOCAL lock_timeout='5s'")
        c.execute("SELECT pg_advisory_xact_lock(72422026)")
        verify(conn,rows)
        c.execute("SELECT to_regclass('public.work_reference')")
        if c.fetchone()[0] is None:
            c.execute(ddl)
        c.execute("SELECT 1 FROM pg_roles WHERE rolname='pr2_api'")
        if c.fetchone():
            c.execute("GRANT SELECT ON reference_detail,work_reference,detail_credit TO pr2_api")
        c.execute("SELECT id,kind,subject_id FROM work")
        ids = {(k,s):i for i,k,s in c.fetchall()}
        c.execute("SELECT work_id FROM work_reference")
        existing = {x[0] for x in c.fetchall()}
        refs, books, movies, releases, credits = [], [], [], [], []
        for key,ref in by_key.items():
            i = ids[key]
            if i in existing:
                continue
            refs.append((i,key[0],ref["cover_url"],ref["data_url"],ref["retrieved_at"],ref["score"],
                         ref["votes"],ref["pct"],ref["source_comments"]))
            credits.extend((i,key[0],x["role"],x["position"],x["name"],x["person_key"]) for x in ref["people"])
            if f:=ref["film"]:
                movies.append((i,f["imdb"],f["runtime_minutes"],f["versions"],f["regions"],f["languages"],f["genres"],f["aliases"]))
                releases.extend((i,j,x["date"],x["market"]) for j,x in enumerate(f["releases"],1))
            else:
                b = ref["book"]
                books.append((i,b["pages"],b["binding"],b["price_cny"],b["price_raw"],b["original_title"],
                              b["imprint"],b["series"],b["biography"],b["contents"],b["pages_source"],b["price_source"]))
        if refs:
            execute_values(c,"INSERT INTO work_reference VALUES %s",refs)
            execute_values(c,"INSERT INTO film_fact(work_id,imdb,runtime_minutes,versions,regions,languages,genres,aliases) VALUES %s",movies)
            execute_values(c,"INSERT INTO film_release VALUES %s",releases)
            execute_values(c,"INSERT INTO book_fact(work_id,pages,binding,price_cny,price_raw,original_title,imprint,series,biography,contents,pages_source,price_source) VALUES %s",books)
            execute_values(c,"INSERT INTO detail_credit VALUES %s",credits)
        c.execute("SET LOCAL TIME ZONE 'Asia/Shanghai'")
        c.execute("SELECT work_id,to_jsonb(r)-'work_id' FROM reference_detail r")
        actual = dict(c.fetchall())
        for key,ref in by_key.items():
            expected = dict(ref,people=sorted(ref["people"],key=lambda x:(x["role"],x["position"])))
            got = actual[ids[key]]
            got["people"].sort(key=lambda x:(x["role"],x["position"]))
            require(got==expected, f"reference differs {key} {[k for k in expected if expected[k]!=got.get(k)]}")
        return len(refs)


if __name__=="__main__":
    rows = load_batch()
    if "--prepare" in sys.argv:
        batch = build(rows)
        save(DEST,batch)
        print("Prepared",len(batch))
    elif "--apply" in sys.argv:
        with closing(connect(admin=True)),closing(connect()) as conn:
            print("New references",migrate_and_load(conn,rows,read(DEST)), "verified 100")
    else:
        print("Use --prepare for offline cleaning or --apply for the verified project DB.")
