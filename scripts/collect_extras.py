"""Additional public book fields and pinned Douban movie metadata. No review or login data."""
import json
import re
import sys
from urllib.robotparser import RobotFileParser

import collect_books as b
from collect_movies import ARCHIVE, key, records

BASE = b.ROOT / "private" / "extras"
WORKS = json.loads((b.ROOT / "private/clean/works.json").read_text("utf8"))


def percentage(v):
    return float(v.strip().rstrip("%"))


def parse_book(s, row):
    info = s.select_one("#info")
    for br in info.select("br"):
        br.replace_with("|||")
    attrs = {}
    for block in b.text(info).split("|||"):
        name, sep, val = block.replace("：", ":", 1).partition(":")
        if sep and name.strip():
            attrs[name.strip()] = val.strip()
    if attrs.get("ISBN") != row["isbn13"]:
        raise ValueError(f"ISBN mismatch {row['id']}")
    img = s.select_one("#mainpic img")
    cat = s.select_one('[id^="dir_"][id$="_full"]')
    author = s.select_one("#author-intro") or s.select_one("#about_author")
    if not author:
        for node in s.select("h2"):
            if "作者简介" in b.text(node):
                author = node.find_next_sibling("div")
                break
    bios = [b.text(node) for node in author.select(".intro")] if author else []
    return dict(id=row["id"], url=row["url"], observed=b.now(), attrs=attrs,
                cover=img.get("src") if img else None,
                pct=[percentage(b.text(n)) for n in s.select(".rating_per")],
                score=b.text(s.select_one("strong.rating_num")),
                votes=b.text(s.select_one('[property="v:votes"]')),
                bio=max(bios, key=len, default=""),
                contents="\n".join(t for t in cat.stripped_strings if "收起" not in t and "· · ·" not in t) if cat else "",
                comment_label=b.text(s.select_one("#comments-section h2")))


def books():
    b.BASE.mkdir(parents=True, exist_ok=True)
    rule = b.request("/robots.txt")
    if rule:
        b.robots = RobotFileParser()
        b.robots.parse(rule.splitlines())
        b.delay = max(6, b.robots.crawl_delay(b.AGENT) or 0)
    for row in WORKS:
        dest = BASE / ("book-" + row["id"] + ".json")
        if row["kind"] != "book" or dest.exists():
            continue
        s = b.request("/subject/" + row["id"] + "/")
        extra = parse_book(s, row)
        print(row["id"], list(extra["attrs"]), bool(extra["cover"]), len(extra["pct"]), flush=True)
        b.save(dest, extra)


def movies():
    wanted = {w["id"]: w for w in WORKS if w["kind"] == "movie"}
    for item in records("movie_item.json"):
        k = key(item)
        if k not in wanted:
            continue
        assert int(item["vote_num"][0]) == wanted[k]["votes"]
        clean = {f: v for f, v in item.items() if f != "intro"}
        b.save(BASE / f"movie-{k}.json", dict(id=k, url=ARCHIVE+"movie_item.json",
                                              observed=b.now(), raw=clean))
        del wanted[k]
    assert not wanted, wanted


if __name__ == "__main__":
    BASE.mkdir(exist_ok=True)
    if "movies" in sys.argv:
        movies()
    if "books" in sys.argv:
        books()
