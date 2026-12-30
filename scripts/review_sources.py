"""Read public display names, times and useful counts for existing samples only."""
from collections import defaultdict
from datetime import datetime, timezone, timedelta
from hashlib import sha256
import json
import re
import sys
from urllib.robotparser import RobotFileParser

import collect_books as b
import collect_movies as m
from prepare import PRIVATE, load_batch, clean, BAD

BASE = PRIVATE/"review_sources"


def checked(c, body, nick, at, useful):
    if clean(body) != c["body"]:
        return None
    nick=clean(nick)
    if BAD.search(nick) or not nick:
        nick=None
    stamp=clean(at)
    if not re.fullmatch(r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d",stamp):
        stamp=None
    count=clean(useful).replace(",","")
    return dict(key=c["key"], body_sha256=sha256(c["body"].encode()).hexdigest(),
                nickname=nick, useful=int(count) if count.isdecimal() else None,
                published=datetime.fromisoformat(stamp).replace(tzinfo=timezone(timedelta(hours=8))).isoformat() if stamp else None)


def save(w, items):
    values=[items[c["key"]] for c in w["comments"] if items.get(c["key"])]
    b.save(BASE/f"{w['kind']}-{w['id']}.json",dict(kind=w["kind"],subject_id=w["id"],
           source=w["comments_source"],observed=b.now(),items=values))
    print(w["kind"],w["id"],len(values),sum(bool(x['nickname']) for x in values),
          sum(x["useful"] is not None for x in values),flush=True)


def books(rows):
    b.BASE.mkdir(parents=True,exist_ok=True)
    rule=b.request("/robots.txt")
    if rule:
        b.robots=RobotFileParser()
        b.robots.parse(rule.splitlines())
        b.delay=max(6,b.robots.crawl_delay(b.AGENT) or 0)
    for w in rows:
        if w["kind"]!="book" or (BASE/f"book-{w['id']}.json").exists():
            continue
        path="/subject/"+w["id"]+"/comments/"
        assert b.HOST+path==w["comments_source"]
        result={}
        target={x["key"]:x for x in w["comments"]}
        s=b.request(path)
        nodes=s.select(".comment-item[data-cid]")
        if not nodes:
            raise ValueError("missing comments")
        for n in nodes:
            k=n["data-cid"]
            if k in target:
                result[k]=checked(target[k],b.text(n.select_one(".short")),
                                  b.text(n.select_one(".comment-info a:not(.comment-time)")),
                                  b.text(n.select_one(".comment-time")),b.text(n.select_one(".vote-count")))
        save(w,result)


def movies(rows):
    shards=defaultdict(dict)
    for w in rows:
        if w["kind"]=="movie" and not (BASE/f"movie-{w['id']}.json").exists():
            shards[w["comments_source"]][w["id"]]=w
    for url,works in shards.items():
        assert url.startswith(m.ARCHIVE)
        targets={(k,c["key"]):c for k,w in works.items() for c in w["comments"]}
        result=defaultdict(dict)
        for r in m.records(url[len(m.ARCHIVE):]):
            key=m.key(r),str(r.get("comment_id"))
            if key not in targets:
                continue
            k,cid=key
            result[k][cid]=checked(targets.pop(key)," ".join(r.get("content") or []),r.get("people"),
                                   (r.get("time") or [None])[0],r.get("useful_num"))
            if not targets:
                break
        for k,w in works.items():
            save(w,result[k])


if __name__=="__main__":
    BASE.mkdir(exist_ok=True)
    for task in sys.argv[1:]:
        {"books":books,"movies":movies}[task](load_batch())
