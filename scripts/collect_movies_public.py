"""Collect the current 50 movie subjects and short comments from public Douban pages.

Uses a visible Chromium window, waits for the public page to finish loading, and
stops if a verification or login page remains. Does not log in or solve checks.
"""
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from pathlib import Path
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser
import json
import os
import re
import sys
import time

from bs4 import BeautifulSoup
from playwright.sync_api import Error, sync_playwright

from collect_books import now, save
from prepare import PRIVATE, ROOT, clean, name_ok

HOST = "https://movie.douban.com"
BASE = PRIVATE / "source" / "movies"
DETAIL = PRIVATE / "extras"
REVIEWS = PRIVATE / "review_sources"
LOG = BASE / "public-access.log"
DELAY = 6
CHROME = Path(os.environ.get("LOCALAPPDATA", "")) / "ms-playwright" / "chromium-1255" / "chrome-win64" / "chrome.exe"
CST = timezone(timedelta(hours=8))


class Stop(Exception):
    pass


def log(line):
    text = f"{now()} {line}"
    print(text, flush=True)
    BASE.mkdir(parents=True, exist_ok=True)
    with LOG.open("a", encoding="utf8") as f:
        print(text, file=f)


def movie_ids():
    rows = json.loads((PRIVATE / "clean" / "works.json").read_text("utf8"))
    ids = [w["id"] for w in rows if w["kind"] == "movie"]
    if len(ids) != 50 or "1292365" not in ids:
        raise RuntimeError("expected the current 50 movie ids")
    return ids


def launch(pw):
    if CHROME.is_file():
        return pw.chromium.launch(executable_path=str(CHROME), headless=False)
    return pw.chromium.launch(channel="msedge", headless=False)


def blocked(page):
    title = page.title()
    url = page.url
    if "sec.douban.com" in url or re.search(r"验证|访问受限|异常访问|登录豆瓣|禁止访问|安全检查", title):
        return True
    return page.locator('form[action*="captcha"], #captcha_image').count() > 0


def visit(page, url):
    chain = []

    def on_response(response):
        if response.request.is_navigation_request() and response.frame == page.main_frame:
            chain.append([response.status, urlsplit(response.url).hostname, response.url.split("?")[0]])

    page.on("response", on_response)
    try:
        page.goto(url, wait_until="domcontentloaded", timeout=30000)
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            if blocked(page) and "sec.douban.com" not in page.url:
                raise Stop("verification or login page remained")
            if page.url.split("?")[0].rstrip("/") == url.rstrip("/") and not blocked(page):
                break
            page.wait_for_timeout(400)
        else:
            raise Stop("public page did not finish loading: " + page.url)
        if blocked(page):
            raise Stop("verification or login page remained")
        if url.rstrip("/").endswith("/comments"):
            page.locator("#comments .comment-item").first.wait_for(state="attached", timeout=10000)
        elif "/subject/" in url:
            page.locator("h1").first.wait_for(state="attached", timeout=10000)
        log(f"OK {url} chain={chain}")
        return BeautifulSoup(page.content(), "html.parser")
    finally:
        page.remove_listener("response", on_response)


def text(node):
    return clean(node.get_text(" ", strip=True)) if node else ""


def info_map(soup):
    info = soup.select_one("#info")
    if not info:
        raise ValueError("missing info")
    rows = {}
    for label_node in info.select("span.pl"):
        label = text(label_node).rstrip(":：")
        chunks = []
        for sibling in label_node.next_siblings:
            if getattr(sibling, "name", None) == "br":
                break
            if getattr(sibling, "name", None) == "span" and "pl" in sibling.get("class", []):
                break
            chunks.append(sibling.get_text(" ", strip=True) if getattr(sibling, "get_text", None) else str(sibling))
        value = clean(" ".join(chunks).lstrip(":： "))
        if label:
            rows[label] = value
    return rows


def people(soup, label, role):
    info = soup.select_one("#info")
    found = []
    for label_node in info.select("span.pl"):
        if text(label_node).rstrip(":：") != label:
            continue
        holder = label_node.parent if label_node.parent and label_node.parent.name == "span" else label_node
        links = holder.select("a[href*='/personage/'], a[href*='/celebrity/']")
        if not links:
            for sibling in label_node.next_siblings:
                if getattr(sibling, "name", None) == "br":
                    break
                if getattr(sibling, "select", None):
                    links.extend(sibling.select("a[href*='/personage/'], a[href*='/celebrity/']"))
        for link in links:
            href = link.get("href") or ""
            key = re.search(r"/(?:personage|celebrity)/([1-9]\d*)/", href)
            name = text(link)
            if name and name != "更多...":
                found.append(dict(role=role, name=name, position=len(found) + 1,
                                  person_key=key[1] if key else None))
        break
    if not found:
        raw = info_map(soup).get(label, "")
        found = [dict(role=role, name=part, position=i, person_key=None)
                 for i, part in enumerate([p.strip() for p in raw.split("/") if p.strip() and p.strip() != "更多..."], 1)]
    return found


def parts(value):
    return [p.strip() for p in re.split(r"\s*/\s*", value or "") if p.strip()]


def parse_detail(soup, sid):
    title_node = soup.select_one('h1 [property="v:itemreviewed"]') or soup.select_one("h1 span")
    year_node = soup.select_one("h1 .year")
    if not title_node or not year_node:
        raise ValueError("missing title")
    info = info_map(soup)
    synopsis_node = (
        soup.select_one("#link-report-intra .all.hidden, #link-report .all.hidden")
        or soup.select_one("#link-report-intra .all, #link-report .all")
        or soup.select_one('#link-report-intra [property="v:summary"], #link-report [property="v:summary"]')
        or soup.select_one('[property="v:summary"]')
    )
    synopsis = text(synopsis_node).removesuffix("©豆瓣").strip()
    if synopsis.endswith("..."):
        raise ValueError("possible folded synopsis " + sid)
    score = text(soup.select_one('[property="v:average"]'))
    votes = text(soup.select_one('[property="v:votes"]')).replace(",", "")
    pct = [float(text(n).rstrip("%")) for n in soup.select(".ratings-on-weight .rating_per")]
    poster = soup.select_one("#mainpic img")
    cover = poster.get("src") or "" if poster else ""
    imdb = re.search(r"tt\d{7,10}", info.get("IMDb", "") + " " + text(soup.select_one("#info")))
    runtime = info.get("片长", "")
    minutes = re.search(r"\d+", runtime)
    releases = []
    for item in parts(info.get("上映日期", "")):
        match = re.fullmatch(r"(\d{4}-\d{2}-\d{2})(?:\((.+)\))?", item)
        if match:
            releases.append(dict(date=match[1], market=match[2]))
        elif re.fullmatch(r"\d{4}", item):
            releases.append(dict(date=item + "-01-01", market=None))
    directors = people(soup, "导演", "director")
    writers = people(soup, "编剧", "writer")
    actors = people(soup, "主演", "actor")
    tags = parts(info.get("类型", "")) or [text(n) for n in soup.select('#info [property="v:genre"]')]
    if not (synopsis and directors and tags and score and votes.isdigit() and pct and len(pct) == 5
            and cover and imdb and minutes and releases and info.get("制片国家/地区") and info.get("语言")):
        raise ValueError("incomplete public detail " + sid)
    year = year_node.get_text(strip=True).strip("()")
    url = f"{HOST}/subject/{sid}/"
    observed = now()
    record = dict(
        id=sid, kind="movie", title=text(title_node), date=year, creators=[p["name"] for p in directors],
        tags=tags, synopsis=synopsis, score10=score, votes=votes, comments=[],
        url=url, observed_at=observed, mode="public_page", details_source=url,
        comments_source=url + "comments/",
    )
    detail = dict(
        id=sid, url=url, observed=observed, cover_url=cover, score=float(score), votes=int(votes),
        pct=pct, source_comments=None,
        people=directors + writers + actors,
        film=dict(
            imdb=imdb[0], runtime_minutes=int(minutes[0]), versions=parts(runtime) or [runtime],
            regions=parts(info.get("制片国家/地区")), languages=parts(info.get("语言")),
            genres=tags, aliases=parts(info.get("又名", "")), releases=releases,
        ),
    )
    return record, detail


def parse_comments(soup, sid):
    nodes = soup.select("#comments .comment-item")[:20]
    comments, evidence = [], []
    observed = datetime.now(CST)
    for node in nodes:
        key = node.get("data-cid") or ""
        body = text(node.select_one(".short"))
        rating = node.select_one(".rating, [class*=allstar]")
        star = re.search(r"allstar([1-5])0\b", " ".join(rating.get("class", []))) if rating else None
        name = text(node.select_one(".comment-info a"))
        stamp = text(node.select_one(".comment-time"))
        useful = text(node.select_one(".vote-count")).replace(",", "")
        comments.append(dict(key=key, stars=int(star[1]) if star else None, body=body))
        published = None
        if re.fullmatch(r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d", stamp):
            published = datetime.fromisoformat(stamp).replace(tzinfo=CST).isoformat()
        if key and body and name_ok(name) and useful.isdigit() and published:
            evidence.append(dict(
                key=key, body_sha256=sha256(clean(body).encode()).hexdigest(),
                nickname=name, useful=int(useful), published=published,
            ))
    if len(comments) < 10:
        raise ValueError(f"only {len(comments)} public comments for {sid}")
    return comments, dict(
        kind="movie", subject_id=sid, source=f"{HOST}/subject/{sid}/comments/",
        observed=observed.isoformat(timespec="seconds"), items=evidence,
    )


def collect_one(page, sid):
    detail_path = BASE / f"{sid}.json"
    extra_path = DETAIL / f"movie-{sid}.json"
    review_path = REVIEWS / f"movie-{sid}.json"
    if detail_path.exists() and extra_path.exists() and review_path.exists():
        row = json.loads(detail_path.read_text("utf8"))
        if row.get("mode") == "public_page" and row.get("comments"):
            log(f"skip {sid}")
            return
    time.sleep(DELAY)
    detail_soup = visit(page, f"{HOST}/subject/{sid}/")
    record, detail = parse_detail(detail_soup, sid)
    time.sleep(DELAY)
    comment_soup = visit(page, f"{HOST}/subject/{sid}/comments/")
    comments, evidence = parse_comments(comment_soup, sid)
    record["comments"] = comments
    record["comments_at"] = now()
    save(detail_path, record)
    save(extra_path, detail)
    save(review_path, evidence)
    log(f"saved {sid} {record['title']} comments={len(comments)} evidence={len(evidence['items'])}")


def main():
    ids = sys.argv[1:] or movie_ids()
    BASE.mkdir(parents=True, exist_ok=True)
    DETAIL.mkdir(parents=True, exist_ok=True)
    REVIEWS.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        browser = launch(pw)
        page = browser.new_page()
        try:
            robots = visit(page, HOST + "/robots.txt")
            rules = RobotFileParser()
            rules.parse(robots.get_text("\n").splitlines())
            for sid in ids:
                for path in (f"/subject/{sid}/", f"/subject/{sid}/comments/"):
                    if not rules.can_fetch("*", HOST + path):
                        raise Stop("robots disallow " + path)
                collect_one(page, sid)
        except (Stop, Error, ValueError) as exc:
            log("STOP " + str(exc))
            raise
        finally:
            browser.close()


if __name__ == "__main__":
    main()
