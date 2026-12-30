"""Small, sequential, restartable public book sampler. Never logs in or follows redirects."""
import json
import re
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import quote
from urllib.robotparser import RobotFileParser

import requests
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "private" / "source" / "books"
HOST = "https://book.douban.com"
AGENT = "PR2-CourseProbe/0.1"
TOPICS = ["中国文学","古典文学","外国文学","科幻","推理","历史","心理学","童话","科普","社会学"]
last = 0.0
delay = 6
robots = None


def now():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def log(s):
    line = f"{now()} {s}"
    print(line, flush=True)
    with (BASE / "access.log").open("a", encoding="utf8") as f:
        print(line, file=f)


def save(path, data):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf8")
    tmp.replace(path)


def request(path):
    global last
    url = HOST + path
    if robots and not robots.can_fetch(AGENT, url):
        raise RuntimeError("not allowed by robots.txt")
    time.sleep(max(0, last + delay - time.monotonic()))
    last = time.monotonic()
    r = requests.get(url, headers={"User-Agent":AGENT}, timeout=(10,25), allow_redirects=False)
    log(f"HTTP {r.status_code} {path}")
    if path == "/robots.txt" and r.status_code in (404,410):
        return None
    if r.status_code != 200:
        raise RuntimeError("stop on non-200 response")
    if path == "/robots.txt":
        return r.text
    soup = BeautifulSoup(r.content, "html.parser", from_encoding="utf8")
    if not soup.title or re.search("验证|访问受限|异常访问|登录豆瓣|禁止访问", soup.title.get_text()):
        raise RuntimeError("stop on unexpected response")
    return soup


def text(node):
    return " ".join(node.get_text(" ",strip=True).split()) if node else ""


def read_meta(k):
    path = "/subject/" + k + "/"
    s = request(path)
    info = s.select_one("#info")
    if not info or not s.select_one("h1 span"):
        raise RuntimeError("unexpected detail layout")
    for br in info.select("br"):
        br.replace_with("|||")
    attrs = {}
    for block in text(info).split("|||"):
        label, _, v = block.replace("：",":").partition(":")
        attrs[label.strip()] = v.strip()
    directors = [a.strip() for a in re.split(r"\s*/\s*", attrs.get("作者","")) if a.strip()]
    intros = [text(node) for node in s.select("#link-report .intro")]
    return dict(id=k, kind="book", title=text(s.select_one("h1 span")), url=HOST+path,
                date=attrs.get("出版时间") or attrs.get("出版年"), creators=directors,
                isbn=attrs.get("ISBN"), publisher=attrs.get("出版社"),
                synopsis=max(intros,key=len,default=""), score10=text(s.select_one("strong.rating_num")),
                votes=text(s.select_one('[property="v:votes"]')),observed_at=now())


def read_shorts(k):
    path = "/subject/" + k + "/comments/"
    s = request(path)
    nodes = s.select(".comment-item[data-cid]")
    if not nodes:
        raise RuntimeError("unexpected short comment layout")
    result = []
    for node in nodes[:20]:
        cid = node.get("data-cid")
        star = node.select_one(".rating")
        match = re.search(r"allstar([1-5])0\b"," ".join(star.get("class",[]))) if star else None
        result.append(dict(key=cid,stars=int(match[1]) if match else None,body=text(node.select_one(".short"))))
    return result


def gather():
    global robots,delay
    BASE.mkdir(parents=True,exist_ok=True)
    policy = request("/robots.txt")
    if policy is not None:
        robots = RobotFileParser()
        robots.parse(policy.splitlines())
        delay = max(delay,robots.crawl_delay(AGENT) or delay)
    topics = {}
    for topic in TOPICS:
        cache = BASE / ("index_"+topic+".json")
        if not cache.exists():
            s = request("/tag/"+quote(topic))
            links = []
            for a in s.select('a[href*="/subject/"]'):
                match = re.fullmatch(r"(?:https://book\.douban\.com)?/subject/([1-9]\d*)/?",a["href"].split("?")[0])
                if match and match[1] not in links:
                    links.append(match[1])
            if len(links)<5:
                raise RuntimeError("too few book links")
            save(cache,{"topic":topic,"at":now(),"ids":links})
        topics[topic] = json.loads(cache.read_text(encoding="utf8"))["ids"]
    tags = {}
    for tag,keys in topics.items():
        for k in keys:
            tags.setdefault(k,[]).append(tag)
    # Include the work shared with the movie sample. Tag evidence was
    # recorded in pilot/observations.json before this sampling round.
    pair = "4913064"
    observed = json.loads((ROOT/"pilot"/"observations.json").read_text(encoding="utf8"))
    tags[pair] = [x["from"].split("/")[-1] for x in observed["book_tags"]["edges"]
                  if x["to"]==HOST+"/subject/"+pair+"/"]
    topics = {"pair":[pair],**topics}
    seen = set()
    titles = set()
    count = 0
    for i in range(max(map(len,topics.values()))):
        for keys in topics.values():
            if i>=len(keys) or keys[i] in seen:
                continue
            k = keys[i]
            seen.add(k)
            file = BASE / (k+".json")
            if not file.exists():
                data = read_meta(k)
                data["tags"] = tags[k]
                save(file,data)
            data = json.loads(file.read_text(encoding="utf8"))
            if not all(data.get(x) for x in ("title","date","creators","synopsis","score10","votes")):
                log(f"skip incomplete detail {k}")
                continue
            if data["title"] in titles:
                continue
            if "comments" not in data:
                data["comments"] = read_shorts(k)
                data["comments_at"] = now()
                save(file,data)
            from prepare import normalize
            try:
                row = normalize(data)
            except ValueError as error:
                log(f"skip {k} {error}")
                continue
            titles.add(row["title"])
            count += 1
            log(f"usable {count}/50 {k} {row['title']}")
            if count >= 50:
                return
    raise RuntimeError("not enough books")


if __name__ == "__main__":
    gather()
