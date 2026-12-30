"""Parse approved public movie HTML offline, and check it in an isolated DB.

The default report excludes prose, author handles, comment keys and tracking data.
No page resources or scripts are loaded. Do not submit the private input files.
"""
import argparse
from datetime import datetime
from decimal import Decimal
import json
from pathlib import Path
import re
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup

from check import require, partial_date, ROOT


def page_url(key):
    require(re.fullmatch(r"[1-9][0-9]*", key), "expected a numeric subject ID")
    return f"https://movie.douban.com/subject/{key}/"


def clean(s):
    return " ".join(s.split())


def stars(classes):
    m = re.search(r"\ballstar([1-5])0\b", classes)
    return int(m[1]) if m else None


def validate(record):
    page_url(record["id"])
    year, month = partial_date(record["date"])
    require(year and month is None, "use the movie's displayed year")
    for field in ("title", "synopsis"):
        require(clean(record[field]), "missing " + field)
    for field in ("creators", "genres"):
        require(record[field] and all(clean(x) for x in record[field]), "missing " + field)
    require(re.fullmatch(r"(?:[0-9]|10)(?:\.[0-9])?", record["score10"]) and
            Decimal(record["score10"]) <= 10, "invalid score")
    require(re.fullmatch(r"[1-9][0-9]*", record["votes"]), "invalid votes")
    seen = set()
    for key, rating, body in record["comments"]:
        require(re.fullmatch(r"[1-9][0-9]*", key) and key not in seen, "invalid/duplicate comment ID")
        require(rating is None or (type(rating) is int and 1 <= rating <= 5), "bad star")
        require(clean(body), "empty comment")
        seen.add(key)
    require(seen, "no review text with a stable ID")
    return record


def identified_page(raw, url):
    soup = BeautifulSoup(raw, "html.parser", from_encoding="utf-8")
    identities = soup.select('link[rel~="canonical"][href],meta[property="og:url"][content]')
    require(identities, "missing movie canonical URL")
    for node in identities:
        target = urlsplit(node.get("href") or node.get("content"))
        require(target.hostname == "movie.douban.com" and target.scheme in ("http","https")
                and target.path.rstrip("/") == urlsplit(url).path.rstrip("/"), "different subject")
    require(not soup.select_one('form[action*="captcha"],#captcha_image'), "verification page")
    return soup


def parse_html(raw, key, *, comments_page=None):
    url = page_url(key)
    soup = identified_page(raw, url)

    def one(css):
        node = soup.select_one(css)
        require(node is not None, "missing " + css)
        return clean(node.get_text(" ", strip=True))

    def many(css):
        return [clean(n.get_text(" ", strip=True)) for n in soup.select(css)]

    if comments_page is None:
        nodes = soup.select("#hot-comments .comment-item")[:5]
    else:
        page = identified_page(comments_page, url+"comments/")
        nodes = page.select("#comments .comment-item")[:20]
    comments = []
    for n in nodes:
        link = n.select_one("a.comment-time[href]")
        cid = n.get("data-cid", "")
        if link:
            target = urlsplit(urljoin(url, link["href"]))
            match = re.fullmatch(r"/comment/([1-9][0-9]*)/?", target.path)
            require(target.hostname == "movie.douban.com" and match, "invalid comment URL")
            require(not cid or match[1] == cid, "comment IDs disagree")
            cid = match[1]
        body = n.select_one(".short")
        rating = n.select_one(".rating")
        if cid and body:
            comments.append((cid, stars(" ".join(rating.get("class", []))) if rating else None,
                             clean(body.get_text(" ", strip=True))))
    return validate(dict(id=key, title=one('h1 [property="v:itemreviewed"]'),
                         date=one("h1 .year").strip("()"),
                         creators=many('#info [rel="v:directedBy"]'),
                         genres=list(dict.fromkeys(many('#info [property="v:genre"]'))),
                         score10=one('[property="v:average"]'),
                         votes=one('[property="v:votes"]').replace(",", ""),
                         synopsis=one('[property="v:summary"]'), comments=comments))


def metadata(r):
    result = {k: r[k] for k in ("id", "title", "date", "creators", "genres", "score10", "votes")}
    comments = r["comments"]
    return dict(result, kind="movie", url=page_url(r["id"]), summary_present=True,
                shorts=dict(inspected=len(comments), with_key=len(comments),
                            unique_keys=len({c[0] for c in comments}),
                            with_stars=sum(c[1] is not None for c in comments),
                            nonempty=sum(bool(c[2]) for c in comments)))


def verify_movies(records):
    """Only two identical test imports in a fresh disposable database."""
    from verify_pg import sandbox
    require(len({r["id"] for r in records}) == len(records) > 0, "missing or duplicate movies")
    stamp = datetime.now().astimezone()
    with sandbox() as db, db.cursor() as c:
        c.execute((ROOT.parent / "schema.sql").read_text(encoding="utf8"))
        ids = []
        for turn in range(2):
            batch = []
            for r in records:
                validate(r)
                c.execute("""INSERT INTO work(kind,subject_id,title,release_year,synopsis,
                        source_score,source_votes,observed_at)
                        VALUES('movie',%s,%s,%s,%s,%s,%s,%s)
                        ON CONFLICT(kind,subject_id) DO NOTHING""",
                          (r["id"], r["title"], int(r["date"]), r["synopsis"], r["score10"], r["votes"], stamp))
                c.execute("SELECT id FROM work WHERE kind='movie' AND subject_id=%s", (r["id"],))
                wid = c.fetchone()[0]
                batch.append(wid)
                for j, name in enumerate(r["creators"], 1):
                    c.execute("INSERT INTO work_credit VALUES(%s,%s,%s) ON CONFLICT DO NOTHING",
                              (wid, j, name))
                for genre in r["genres"]:
                    c.execute("INSERT INTO tag(name) VALUES(%s) ON CONFLICT DO NOTHING", (genre,))
                    c.execute("""INSERT INTO work_tag SELECT %s,id,'genre' FROM tag
                                 WHERE name=%s ON CONFLICT DO NOTHING""", (wid, genre))
                for key, star, body in r["comments"]:
                    c.execute("""INSERT INTO review(work_id,source_key,source_stars,body)
                                 VALUES(%s,%s,%s,%s) ON CONFLICT(work_id,source_key) DO NOTHING""",
                              (wid, key, star, body))
            c.execute("SELECT assert_seed_complete(%s::bigint[])", (batch,))
            if turn:
                require(batch == ids, "ID changed on replay")
            ids = batch
            c.execute("""SELECT (SELECT count(*) FROM work),(SELECT count(*) FROM work_credit),
                  (SELECT count(*) FROM work_tag),(SELECT count(*) FROM review),
                  (SELECT count(*) FROM review WHERE source_stars IS NULL),
                  (SELECT sum(voters) FROM rating_stats)""")
            values = list(map(int, c.fetchone()))
            expected = [len(records), sum(len(r["creators"]) for r in records),
                        sum(len(r["genres"]) for r in records), sum(len(r["comments"]) for r in records),
                        sum(star is None for r in records for _, star, _ in r["comments"]), 0]
            require(values == expected, (values, expected))
    return dict(imports=2, works=values[0], credits=values[1], tags=values[2], reviews=values[3],
                unstarred=values[4], local_votes=values[5], rolled_back=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("html", nargs="+", type=Path, help="UTF-8 local pages named SUBJECT_ID.html")
    parser.add_argument("--verify-db", action="store_true")
    args = parser.parse_args()
    movies = [parse_html(path.read_bytes(), path.stem) for path in args.html]
    output = dict(source="local_html", records=[metadata(r) for r in movies])
    if args.verify_db:
        output["database"] = verify_movies(movies)
    print(json.dumps(output, ensure_ascii=False, indent=2))
