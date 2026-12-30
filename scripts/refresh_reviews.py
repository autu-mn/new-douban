"""Build a restartable shortlist of verified public reviews without changing the live batch."""
from collections import defaultdict
from urllib.robotparser import RobotFileParser
import json
import sys
import re
import time
from prepare import PRIVATE, load_batch, clean
import collect_books as b
import collect_movies as m
from collect_extras import parse_book
from review_sources import checked
import cover_sources

BASE=PRIVATE/"review_refresh"
NEW="10758290"
OLD="38923787"


def read(p):
    return json.loads(p.read_text("utf8"))


def candidate(kind,sid):
    return read(PRIVATE/"source"/(kind+"s")/(sid+".json"))


def targets(kind):
    for w in load_batch(allow_legacy=True):
        if w["kind"]!=kind or w["id"]==OLD:
            continue
        stem=kind+"-"+w["id"]
        items=read(PRIVATE/"review_sources"/(stem+".json"))["items"]
        if any(c["stars"] is None for c in w["comments"]) or any("注销" in (x["nickname"] or "") for x in items):
            yield w["id"]
    if kind=="book":
        yield NEW


def keep(w,cid,body,stars,name,at,votes):
    c=next((x for x in w["comments"] if x["key"]==cid),None)
    if c is None or stars!=c["stars"]:
        return
    return checked(dict(c,body=clean(c["body"])),body,name,at,votes)


def save(w,items):
    path=BASE/(w["kind"]+"-"+w["id"]+".json")
    b.save(path,dict(kind=w["kind"],subject_id=w["id"],observed=b.now(),
                     source=w.get("comments_source",w["url"]+"comments/"),items=items))
    print(w["id"],len(items),"matched",flush=True)


def books():
    rule=b.request("/robots.txt")
    if rule:
        b.robots=RobotFileParser()
        b.robots.parse(rule.splitlines())
        b.delay=max(6,b.robots.crawl_delay(b.AGENT) or 0)
    extra=PRIVATE/"extras"/("book-"+NEW+".json")
    if not extra.exists():
        w=candidate("book",NEW)
        s=b.request("/subject/"+NEW+"/")
        detail=parse_book(s,dict(w,isbn13=w["isbn"]))
        print(detail["attrs"],detail["pct"],flush=True)
        b.save(extra,detail)
    for sid in sorted(set(targets("book"))):
        if (BASE/("book-"+sid+".json")).exists():
            continue
        w=candidate("book",sid)
        s=b.request("/subject/"+sid+"/comments/")
        hits=[]
        for n in s.select(".comment-item[data-cid]"):
            el=n.select_one(".rating")
            star=re.search(r"allstar([1-5])0\b"," ".join(el.get("class",[]))) if el else None
            item=keep(w,n["data-cid"],b.text(n.select_one(".short")),int(star[1]) if star else None,
                      b.text(n.select_one(".comment-info a:not(.comment-time)")),
                      b.text(n.select_one(".comment-time")),b.text(n.select_one(".vote-count")))
            if item:
                hits.append(item)
        if len(hits)<10:
            raise ValueError((sid,len(hits)))
        save(w,hits)


def movies():
    groups=defaultdict(dict)
    for sid in targets("movie"):
        if (BASE/("movie-"+sid+".json")).exists():
            continue
        w=candidate("movie",sid)
        url=w["comments_source"]
        assert url.startswith(m.ARCHIVE)
        groups[url[len(m.ARCHIVE):]][sid]=w
    for shard,works in groups.items():
        hits=defaultdict(dict)
        for r in m.records(shard):
            sid=m.key(r)
            if sid not in works:
                continue
            w=works[sid]
            star=re.search(r"allstar([1-5])0\b",str(r.get("star") or ""))
            cid=str(r.get("comment_id"))
            item=keep(w,cid," ".join(r.get("content") or []),int(star[1]) if star else None,
                      r.get("people"),(r.get("time") or [None])[0],r.get("useful_num"))
            if item:
                hits[sid][cid]=item
            if len(hits[sid])==len(w["comments"]):
                save(w,list(hits[sid].values()))
                del works[sid]
                if not works:
                    break
        if works:
            raise ValueError(list(works))
        time.sleep(2)


def cover():
    w=candidate("book",NEW)
    item=dict(w,subject_id=NEW,isbn13=w["isbn"],source_url=w["url"])
    info=PRIVATE/"artwork"/("book-"+NEW+".json")
    if not info.exists():
        cover_sources.book(item)
    if not info.exists():
        cover_sources.catalog_book(item)


if __name__=="__main__":
    BASE.mkdir(exist_ok=True)
    for step in sys.argv[1:]:
        {"books":books,"movies":movies,"cover":cover}[step]()
