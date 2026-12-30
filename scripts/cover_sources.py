"""Fetch course inspection images from public independent catalogs. No Douban image requests."""
import io
import json
import re
import sys
import time
from hashlib import sha256
from pathlib import Path
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

import requests
from bs4 import BeautifulSoup
from PIL import Image
from collect_books import save,now
from prepare import PRIVATE

BASE=PRIVATE/"artwork"
WORKS=json.loads((PRIVATE/"clean/checked.json").read_text("utf8")) if (PRIVATE/"clean/checked.json").exists() else [
    dict(w,subject_id=w["id"],source_url=w["url"])
    for w in json.loads((PRIVATE/"clean/works.json").read_text("utf8"))
]
AGENT="PR2-CourseProbe/0.1"
rules={}
visits={}


def fetch(url):
    origin=urlsplit(url)
    host=origin.hostname
    if origin.scheme!="https" or host not in {"image.tmdb.org","www.sanmin.com.tw","cdnec.sanmin.com.tw",
            "neodb.social","www.chinawriter.com.cn","platform-permanent.ddimg.cn"}:
        raise ValueError(url)
    if host not in rules:
        r=requests.get("https://"+host+"/robots.txt",headers={"User-Agent":AGENT},timeout=15,allow_redirects=False)
        if r.status_code not in [200,404,410]:
            raise RuntimeError((host,r.status_code))
        p=RobotFileParser()
        p.parse(r.text.splitlines() if r.status_code==200 else [])
        rules[host]=p
    policy=rules[host]
    if not policy.can_fetch(AGENT,url):
        raise ValueError("access rules "+url)
    time.sleep(max(0,visits.get(host,0)+max(policy.crawl_delay(AGENT) or 0,2.2)-time.monotonic()))
    visits[host]=time.monotonic()
    r=requests.get(url,headers={"User-Agent":AGENT},timeout=(8,20),allow_redirects=False)
    if r.status_code in (401,403,418,429):
        raise RuntimeError((host,r.status_code))
    if r.status_code!=200:
        raise ValueError(str(r.status_code))
    return r.content


def store(w, url, page, name, evidence, label, raw=None, expected=None):
    if raw is None:
        raw=fetch(url)
    digest=sha256(raw).hexdigest()
    if expected is not None and digest!=expected:
        raise ValueError("image changed since visual verification")
    with Image.open(io.BytesIO(raw)) as im:
        width,height=im.size
        if im.format not in ["JPEG","PNG","WEBP"] or width<90 or height<130 or not 0.37<=width/height<=1.06 or getattr(im,"n_frames",1)!=1:
            raise ValueError((im.format, im.size))
        ext={"JPEG":"jpg","PNG":"png","WEBP":"webp"}[im.format]
        im.load()
    stem=f"{w['kind']}-{w['subject_id']}"
    file=stem+"."+ext
    (BASE/file).write_bytes(raw)
    save(BASE/(stem+".json"),dict(kind=w["kind"],subject_id=w["subject_id"],file=file,
         sha256=digest,width=width,height=height,provider=name,source=url,
         page=page,matched_by=evidence,label=label,observed=now()))
    print(w["subject_id"],name,width,height,flush=True)


def movie(w):
    k=w["reference"]["film"]["imdb"]
    items=json.loads((PRIVATE/"current12.json").read_text("utf8"))
    if k not in items:
        return
    d=items[k]
    assert d["imdb_id"]==k and re.fullmatch(r"/[a-zA-Z0-9]+\.jpg",d["poster_path"])
    store(w,"https://image.tmdb.org/t/p/w342"+d["poster_path"],
          "https://www.themoviedb.org/movie/"+d["id"],"TMDB",k,d['title'])


def book(w):
    isbn=w["isbn13"]
    page="https://www.sanmin.com.tw/search?ct=K&qu="+isbn
    s=BeautifulSoup(fetch(page),"html.parser",from_encoding="utf8")
    options=[i for i in s.select("img[data-src]") if "/product_images/" in i["data-src"]]
    for i in options:
        if "/"+isbn[3:-1]+"." in i["data-src"]:
            store(w,i["data-src"],page,"三民書局",isbn,i.get("alt",""))
            return
    print(w["subject_id"],"no exact image",[x["data-src"][-28:] for x in options[:2]],flush=True)


def catalog_book(w):
    isbn=w["isbn13"]
    results=json.loads(fetch("https://neodb.social/api/catalog/search?query="+isbn))["data"]
    for result in results:
        if result.get("isbn")!=isbn or result.get("category")!="book":
            continue
        title=result["display_title"]
        if not any(x["url"].rstrip("/")==w["source_url"].rstrip("/") for x in result["external_resources"]):
            if title!=w["title"]:
                continue
        url=result.get("cover_image_url")
        if url and url.startswith("https://neodb.social/m/"):
            store(w,url,result["id"],"NeoDB",isbn,title)
            return
    print(w["subject_id"],"no catalog match",flush=True)


def replay(w):
    catalog=json.loads((PRIVATE.parent/"design/cover_sources.json").read_text("utf8"))
    stem=w["kind"]+"-"+w["subject_id"]
    x=catalog[stem]
    if not re.fullmatch(re.escape(stem)+r"\.(jpg|png|webp)",x["file"]):
        raise ValueError("invalid catalog filename")
    info=BASE/(stem+".json")
    if info.exists() and json.loads(info.read_text("utf8"))!=x:
        raise ValueError("local metadata conflicts with catalog")
    file=BASE/x["file"]
    if file.exists() and sha256(file.read_bytes()).hexdigest()==x["sha256"]:
        if not info.exists():
            save(info,x)
        return
    data=fetch(x["source"])
    if sha256(data).hexdigest()!=x["sha256"]:
        raise ValueError("image changed since visual verification")
    file.write_bytes(data)
    if not info.exists():
        save(info,x)


def run(kind,handler):
    BASE.mkdir(exist_ok=True)
    for w in WORKS:
        if w["kind"]!=kind or (handler is not replay and (BASE/f"{kind}-{w['subject_id']}.json").exists()):
            continue
        try:
            handler(w)
        except (ValueError,requests.RequestException,OSError) as err:
            print(w["subject_id"],str(err)[:155],flush=True)


if __name__=="__main__":
    for k in sys.argv[1:]:
        if k=="replay":
            for kind in ["book","movie"]:
                run(kind,replay)
            continue
        run("book" if k=="catalog" else k,{"book":book,"movie":movie,"catalog":catalog_book}[k])
