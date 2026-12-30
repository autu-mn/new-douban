"""Offline quality checks on the observed metadata. No site access, no database."""
from pathlib import Path
from datetime import date
from decimal import Decimal
import json
import re
from urllib.parse import urlsplit, unquote

ROOT = Path(__file__).resolve().parent


def require(value, message):
    if not value:
        raise ValueError(message)


def partial_date(raw):
    require(re.fullmatch(r"\d{4}(-\d{1,2})?", raw), raw)
    year, _, month = raw.partition("-")
    date(int(year), int(month or "1"), 1)  # validate only
    return int(year), int(month) if month else None


def check_isbn(raw):
    return bool(re.fullmatch(r"[0-9]{13}", raw)) and sum(
        int(n) * (1 if i % 2 == 0 else 3) for i, n in enumerate(raw)) % 10 == 0


def build(data):
    result = {}
    book_urls = {}
    for group, kind in [("book", "book"), ("movie_archive", "movie")]:
        for r in data[group]["records"]:
            key = kind, r["id"]
            require(key not in result and key[1].isdigit() and kind == r["kind"], key)
            require(r["title"].strip() and r["creators"] and all(s.strip() for s in r["creators"]), key)
            require(re.fullmatch(r"(?:[0-9]|10)(?:\.[0-9])?", r["score10"])
                    and Decimal(0) <= Decimal(r["score10"]) <= Decimal(10) and int(r["votes"]) > 0, key)
            require(r["summary_present"], key)
            if kind == "book":
                require(r["http"] == 200 and check_isbn(r["isbn"]), key)
                require(r["url"] == f"https://book.douban.com/subject/{key[1]}/", key)
                book_urls[r["url"]] = key
            s = r["shorts"]
            if s is not None:
                require(s["inspected"] == s["with_key"] == s["unique_keys"] == s["nonempty"] > 0, key)
                require(0 <= s["with_stars"] <= s["inspected"], key)
            result[key] = dict(r, ym=partial_date(r["date"]), tags=set(r.get("genres", [])))
    for edge in data["book_tags"]["edges"]:
        path = urlsplit(edge["from"])
        require(path.hostname == "book.douban.com" and path.path.startswith("/tag/"), edge)
        result[book_urls[edge["to"]]]["tags"].add(unquote(path.path[5:]).strip())
    require(all(r["tags"] and all(r["tags"]) for r in result.values()), "missing tag")
    return result


def read():
    return build(json.loads((ROOT / "observations.json").read_text(encoding="utf-8")))


def browser_check(rows):
    raw = json.loads((ROOT / "movie-browser-20261229.json").read_text(encoding="utf-8"))
    seen = set()
    for film in raw["records"]:
        key = film["kind"], film["id"]
        old = rows[key]
        require(key[0] == "movie" and key not in seen, key)
        seen.add(key)
        require(film["url"] == f"https://movie.douban.com/subject/{key[1]}/", key)
        require(all(film[k] == old[k] for k in ("title", "date", "creators")), key)
        require(film["genres"] and film["summary_length"] > 0, key)
        require(0 <= Decimal(film["score10"]) <= 10 and int(film["votes"]) > 0, key)
        require(len(film["short_lengths"]) == len(film["short_stars"]) ==
                film["distinct_comment_links"] == 5 and min(film["short_lengths"]) > 0, key)
        require(all(v is None or v in range(1, 6) for v in film["short_stars"]), key)
        print("browser", film["id"], "score", old["score10"], "->", film["score10"],
              "new tags", sorted(set(film["genres"]) - old["tags"]),
              "removed tags", sorted(old["tags"] - set(film["genres"])))
    require(seen == {k for k in rows if k[0] == "movie"}, "missing browser record")


def archive_check(rows):
    archived = json.loads((ROOT / "movie-archive-20261229.json").read_text(encoding="utf-8"))
    require(archived["mode"] == "archive" and len(archived["records"]) == 3, "archive size")
    seen = set()
    for film in archived["records"]:
        key = film["kind"], film["id"]
        require(key not in seen and key[0] == "movie", "duplicate archive entry")
        seen.add(key)
        require(all(film[k] == rows[key][k] for k in
                    ("title", "date", "creators", "genres", "score10", "votes")), key)
        s = film["shorts"]
        require(s["inspected"] == s["nonempty"] == s["with_key"] == s["unique_keys"] == 5,
                "archive key or body missing")
    stats = archived["database"]
    require(stats == dict(imports=2, works=3, credits=4, tags=7, reviews=15,
                          unstarred=1, local_votes=0, rolled_back=True), "unexpected replay")
    require(sum(r["shorts"]["with_stars"] for r in archived["records"]) == 14,
            "archive stars")
    print("2026-12-29 archive summary: 3 movies, 15 reviews, 14 with stars, two imports")


if __name__ == "__main__":
    rows = read()
    browser_check(rows)
    archive_check(rows)
    require(len(rows) == 6 and sum(k[0] == "book" for k in rows) == 3, "sample size")
    require(sum(r["title"] == "活着" for r in rows.values()) == 2, "title collision")
    for kind in ("book", "movie"):
        part = [v for k, v in rows.items() if k[0] == kind]
        require(any(len(r["creators"]) > 1 for r in part), kind)
        inspected = [r["shorts"] for r in part if r["shorts"] is not None]
        print("2026-12-22", kind, "works", len(part), "tag_edges", sum(len(r["tags"]) for r in part),
              "works_with_comment_check", len(inspected), "comments",
              sum(s["inspected"] for s in inspected), "rated", sum(s["with_stars"] for s in inspected))
    print("PASS: saved observations only. This offline command makes no DB or network calls.")
