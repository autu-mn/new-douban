"""Retrieve movie metadata and a limited selection of matching reviews at one pinned revision."""
import json
import re
import time
import requests
from prepare import PRIVATE, normalize, clean
from collect_books import now, save, AGENT

BASE = PRIVATE / "source" / "movies"
ARCHIVE = ("https://raw.githubusercontent.com/iphysresearch/TOP250movie_douban/"
           "0c6734620ce3d06cddd46de5d48ffb7f79fb62ae/case_data/")


def records(filename):
    with requests.get(ARCHIVE+filename,headers={"User-Agent":AGENT,"Accept-Encoding":"identity"},
                      stream=True,allow_redirects=False,timeout=(12,40)) as r:
        print(filename,r.status_code,flush=True)
        if r.status_code!=200:
            raise RuntimeError("archive not available")
        for line in r.iter_lines(chunk_size=65536):
            if line.strip():
                yield json.loads(line)


def key(row):
    m = re.fullmatch(r"(?:电影|cbtn)-([1-9]\d*)",(row.get("movie_id") or [""])[0])
    return m[1] if m else None


def gather():
    BASE.mkdir(parents=True,exist_ok=True)
    accepted = {p.stem for p in BASE.glob("[0-9]*.json")}
    if len(accepted)>=50 and "1292365" in accepted:
        return
    pool = {}
    for m in records("movie_item.json"):
        k = key(m)
        if not k or not all(m.get(f) for f in ("movie_title","release_date","directedBy","genre","intro","rating_num","vote_num")):
            continue
        pool[k] = dict(id=k,kind="movie",title=m["movie_title"][0],date=m["release_date"][0].strip("()"),
                       creators=m["directedBy"],tags=m["genre"],synopsis=clean(" ".join(m["intro"])).removesuffix("©豆瓣").strip(),
                       score10=m["rating_num"][0],votes=m["vote_num"][0],comments=[],
                       url=f"https://movie.douban.com/subject/{k}/",observed_at=now(),
                       mode="archive",details_source=ARCHIVE+"movie_item.json")
    print("metadata",len(pool),flush=True)
    # Reserve a same-title movie and book for cross-category search tests.
    for shard in (250,20,40,60,80,100,120,140,160,180,200,225):
        if shard==250 and "1292365" in accepted:
            continue
        time.sleep(2)
        name = f"movie_comment{shard}.json"
        for c in records(name):
            k = key(c)
            if k not in pool or k in accepted or (shard==250 and k!="1292365"):
                continue
            row = pool[k]
            if row.get("comments_source",ARCHIVE+name)!=ARCHIVE+name or len(row["comments"])>=24:
                continue
            row["comments_source"] = ARCHIVE+name
            row["comments_at"] = now()
            rating = re.search(r"allstar([1-5])0\b",str(c.get("star") or ""))
            row["comments"].append(dict(key=str(c.get("comment_id") or ""),
                                        stars=int(rating[1]) if rating else None,body=" ".join(c.get("content") or [])))
            if len(row["comments"])==24:
                try:
                    normalize(row)
                except ValueError as err:
                    print(k,err,flush=True)
                    continue
                save(BASE/(k+".json"),row)
                accepted.add(k)
                print(len(accepted),k,row["title"],flush=True)
                if len(accepted)>=50:
                    return
                if shard==250:
                    break
    raise RuntimeError("insufficient matching movie records")


if __name__ == "__main__":
    gather()
