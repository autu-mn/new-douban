"""Exercise real UI, API and SQL on a fresh, disposable v5 database only."""

from contextlib import closing
import socket
import threading
import time
from urllib.parse import urlsplit

import uvicorn
from playwright.sync_api import expect, sync_playwright

from instance import DEMO_PASSWORD, ROOT, instance
from backend.site import attach_site

OUT = ROOT / "private" / "site"
OUT.mkdir(exist_ok=True)


def exercise(browser, url, app):
    p = browser.new_page(viewport={"width": 1360, "height": 1000})
    p.set_default_timeout(20000)
    expect.set_options(timeout=15000)
    errors, seen = [], set()
    p.on("pageerror", lambda err: errors.append(str(err)))

    def record(response):
        path = urlsplit(response.url).path
        if path.startswith("/api/") and 200 <= response.status < 300:
            seen.add((response.request.method.lower(), path))
        if response.status >= 400 and response.status != 409:
            errors.append((response.status, path))

    p.on("response", record)
    loc = p.locator

    def ready():
        p.wait_for_function(
            """() => document.body.getAttribute('aria-busy')==='false'
          && document.querySelector('main')?.getAttribute('aria-busy')==='false'"""
        )
        assert "页面暂时无法打开" not in loc("main").inner_text(), loc("main").inner_text()
        assert not errors, errors

    def click(selector):
        ready()
        loc(selector).first.click()
        ready()

    def act(a, k=None):
        click('[data-act="' + a + '"]' + ("" if k is None else '[data-key="' + str(k) + '"]'))

    def route(hash_, selector):
        p.goto(url + "#" + hash_)
        loc(selector).first.wait_for()
        ready()

    def shot(name):
        p.wait_for_function("() => [...document.images].every(x=>x.complete)")
        assert p.evaluate("Array.from(document.images).every(x=>x.naturalWidth>0)")
        p.screenshot(path=str(OUT / (name + ".png")))

    def width_check():
        for w in (1440, 1024, 768, 390, 320):
            p.set_viewport_size({"width": w, "height": 980})
            assert p.evaluate("document.documentElement.scrollWidth<=innerWidth"), (p.url, w)
        p.set_viewport_size({"width": 1360, "height": 1000})

    def sql(query):
        with closing(app.state.connect()) as db:
            db.set_session(readonly=True)
            with db, db.cursor() as c:
                c.execute(query)
                return c.fetchall()

    def ranks(position, score, votes):
        expect(loc(".ours .rank")).to_contain_text(f"第 {position} 名")
        expect(loc(".ours .number b")).to_have_text(score)
        expect(loc(".ref .number b")).to_have_text("9.7")
        assert (
            sql(
                """SELECT place,round(mean_stars,2)::text,voters FROM (
             SELECT work_id,mean_stars,voters,
              dense_rank() OVER(ORDER BY mean_stars DESC,voters DESC) AS place
             FROM rating_stats JOIN work ON id=work_id WHERE kind='movie' AND voters>0
           ) board WHERE work_id=3"""
            )
            == [(position, score, votes)]
        )
        print("rank / mean / votes", position, score, votes, flush=True)

    route("home", ".story")
    width_check()
    shot("首页")
    p.set_viewport_size({"width": 390, "height": 900})
    shot("手机首页")
    act("feature", 1)
    expect(loc("h1")).to_have_text("破译未知")
    act("feature", 0)
    act("mini", "book")
    act("shelf", "movie:1")
    p.set_viewport_size({"width": 1360, "height": 1000})
    loc("#quick input").fill("活着")
    click("#quick button")
    expect(loc(".tile")).to_have_count(2)
    width_check()
    shot("同名检索")
    click('a.tile[href="#work/2"]')
    expect(loc(".headline")).to_contain_text("191 页")
    width_check()
    shot("图书详情")
    act("info")
    expect(loc("#panel")).to_contain_text("9787506365437")
    act("close")
    loc("#quick input").fill("9787506365437")
    click("#quick button")
    expect(loc(".tile")).to_have_count(1)
    click('nav a[href*="movie"]')
    expect(loc(".tile")).to_have_count(18)
    click(".pages a:has-text('下一页')")
    expect(loc(".pages [aria-current]")).to_have_text("2")
    loc("[name=credit]").fill("弗兰克")
    loc("[name=year]").fill("1994")
    click("#filter button")
    expect(loc(".tile")).to_have_count(1)
    for tag in ("剧情", "犯罪"):
        click(".filterTags a:has-text('" + tag + "')")
        expect(loc(".filterTags [aria-current]")).to_have_count(1 if tag == "剧情" else 2)
    expect(loc(".tile")).to_have_count(1)
    click(".tile")
    ranks(2, "4.40", 5)
    width_check()
    shot("电影详情")
    act("proof")
    expect(loc("#panel")).to_contain_text("22 ÷ 5")
    expect(loc(".evidence")).to_contain_text("分档复算与本站统计一致")
    click("#panel summary")
    shot("评分依据")
    act("close")
    act("rate", 5)
    expect(loc("#login")).to_be_visible()
    p.keyboard.press("Escape")
    def sign_in(page):
        assert DEMO_PASSWORD not in page.content()
        assert not page.locator('[data-act="demo"]').count()
        page.click('#session [data-act="login"]')
        expect(page.locator("#login [name=username]")).to_have_value("")
        expect(page.locator("#login [name=password]")).to_have_value("")
        page.fill("#login [name=username]", "demo0")
        page.fill("#login [name=password]", DEMO_PASSWORD)
        page.click("#login button.solid")
        expect(page.locator("#session .identity")).to_have_text("林溪")
        expect(page.locator("body")).to_have_attribute("aria-busy", "false")

    sign_in(p)
    print("PASS standard demo login via empty form, no shortcut or password in HTML", flush=True)
    print("PASS discovery, author, year, tag AND, page, ISBN, detail and guest", flush=True)

    act("rate", 5)
    ranks(1, "4.50", 6)
    act("board")
    expect(loc(".rankRow h3").first).to_contain_text("肖申克")
    width_check()
    shot("高分榜")
    loc("[name=min_votes]").fill("9")
    click("#threshold button")
    expect(loc(".board")).to_contain_text("没有达到门槛")
    route("work/3", ".ours")
    act("rate", 1)
    ranks(3, "3.83", 6)
    act("unrate")
    ranks(2, "4.40", 5)
    for status in ["wish", "done", "done"]:
        act("mark", status)
    expect(loc(".marks [aria-pressed=true]")).to_have_count(0)
    for origin in ["local", "source"]:
        act("tab", origin)
        expect(loc(".tabs [aria-pressed=true]")).to_contain_text(
            "豆瓣" if origin == "source" else "站内"
        )
        first = loc("article").first
        rid = first.get_attribute("id")
        selector = f"#{rid} [data-act=like]"
        prior = loc(selector).get_attribute("aria-pressed")
        before = first.locator("small").all_text_contents()
        click(selector)
        expect(loc(selector)).not_to_have_attribute("aria-pressed", prior)
        if origin == "source":
            assert before == loc("#" + rid + " small").all_text_contents()
        click(selector)
        expect(loc(selector)).to_have_attribute("aria-pressed", prior)
    click(".reviews .pages a:has-text('下一页')")
    expect(loc("article")).to_have_count(4)
    loc("#sort").select_option("recent")
    expect(loc("article")).to_have_count(8)
    act("logout")
    expect(loc("#session")).to_contain_text("登录")
    print(
        "PASS ratings SQL, threshold, marks, both like origins, review order and paging", flush=True
    )

    act("login")
    act("register")
    loc("[name=username]").fill("ui_reader")
    loc("[name=nickname]").fill("测试读者")
    loc("[name=password]").fill("Test browser 2026")
    click("#register button.solid")
    expect(loc("#login")).to_be_visible()
    loc("[name=password]").fill("Test browser 2026")
    click("#login button.solid")
    expect(loc("#session")).to_contain_text("测试读者")
    act("write")
    loc("#review textarea").fill("书架上的 <b>纸片</b> & 电影")
    click("#review button")
    expect(loc("article p").first).to_contain_text("<b>纸片</b>")
    assert not loc("article p b").count()
    assert not loc("article").first.locator("[data-act=like]").count()
    own = loc("article").first
    expect(own.locator(".reviewStars")).to_have_count(0)
    expect(own.locator(".receivedLikes")).to_have_text("本站有用 0")
    expect(own.locator(".receivedLikes svg")).to_be_visible()
    act("rate", 5)
    expect(own.locator(".reviewStars")).to_have_attribute("aria-label", "作者当前评分 5 星")
    visitor = browser.new_page()
    visitor.goto(p.url)
    expect(visitor.locator("main")).to_have_attribute("aria-busy", "false")
    other = visitor.locator("article").first
    expect(other.locator(".reviewStars")).to_have_text("★★★★★")
    sign_in(visitor)
    other.locator('[data-act="like"]').click()
    expect(other.locator('[data-act="like"]')).to_have_text("已赞 1")
    visitor.close()
    act("rate", 2)
    expect(own.locator(".reviewStars")).to_have_text("★★☆☆☆")
    expect(own.locator(".receivedLikes")).to_have_text("本站有用 1")
    width_check()
    loc(".reviews").screenshot(path=str(OUT / "短评评分.png"))
    p.set_viewport_size({"width": 320, "height": 900})
    own.screenshot(path=str(OUT / "本人短评手机.png"))
    p.set_viewport_size({"width": 1360, "height": 1000})
    act("unrate")
    expect(own.locator(".reviewStars")).to_have_count(0)
    expect(own.locator(".receivedLikes")).to_have_text("本站有用 1")
    print("PASS current author vote absent -> 5 -> 2 -> absent; peer like 0 -> 1, no self-like")
    act("edit")
    loc("#review textarea").fill("重读之后")
    click("#review button")
    expect(loc("article p").first).to_have_text("重读之后")
    act("follow")
    expect(loc("article [data-act=follow]").first).to_have_text("已关注")
    route("people?tab=feed", ".subnav")
    expect(loc(".row").first).to_be_visible()
    shot("动态")
    width_check()
    click('a[href*="tab=following"]')
    expect(loc(".row")).to_have_count(1)
    act("follow")
    expect(loc(".row")).to_have_count(0)
    click('a[href*="tab=followers"]')
    expect(loc(".summary")).to_contain_text("0 人")
    click('a[href*="tab=users"]')
    loc("#users input").fill("林溪")
    click("#users button")
    expect(loc(".row")).to_have_count(1)
    click(".row b a")
    expect(loc(".narrow .row")).to_have_count(2)
    click(".narrow .row")
    expect(loc(".narrow")).to_contain_text("林溪")
    assert not loc("[data-act=batch]").count()
    print("PASS registration, public lists, owner controls, text escaping, follow/feed", flush=True)

    route("me?tab=reviews", ".subnav")
    expect(loc(".row")).to_contain_text("重读之后")
    act("deleteReview")
    act("confirm")
    expect(loc(".row")).to_have_count(0)
    click('a[href*="tab=lists"]')
    act("newList")
    loc("#createList [name=name]").fill("周六放映")
    click("#createList button")
    expect(loc("h1")).to_have_text("周六放映")
    act("batch")
    loc(".candidate label").first.click()
    loc(".candidate label").nth(1).click()
    loc(".candidate input[placeholder]").first.fill("周末再看")
    click("#batch button")
    expect(loc(".row")).to_have_count(2)
    expect(loc("main")).to_contain_text("周末再看")
    width_check()
    shot("清单")
    click(".row a")
    expect(loc(".ours")).to_be_visible()
    act("saveTo")
    loc("#saveTo textarea").fill("重复提交")
    click("#saveTo button")
    expect(loc("#problem")).to_contain_text("本批未添加")
    expect(loc("#saveTo textarea")).to_have_value("重复提交")
    act("close")
    route("me?tab=lists", ".subnav")
    click(".row")
    expect(loc(".row")).to_have_count(2)
    act("removeItem")
    act("confirm")
    expect(loc(".row")).to_have_count(1)
    act("deleteList")
    act("confirm")
    expect(loc(".subnav")).to_be_visible()
    expect(loc(".row")).to_have_count(0)
    route("work/2", ".ours")
    act("saveTo")
    loc("#newName input").fill("书架")
    click("#saveTo button")
    expect(loc(".narrow")).to_contain_text("书单")
    expect(loc(".row")).to_have_count(1)
    act("logout")
    assert not loc("[data-act=batch]").count()
    print(
        "PASS create, two-item batch, duplicate rejected with note retained, remove, delete, quick book list",
        flush=True,
    )
    import re

    expected = {(m, r) for r, ops in app.openapi()["paths"].items() for m in ops}
    missing = [
        (m, r)
        for m, r in expected
        if not any(
            m == method and re.fullmatch(re.sub(r"\{[^}]+\}", r"[0-9]+", r), path)
            for method, path in seen
        )
    ]
    print(
        "API operations",
        len(expected) - len(missing),
        "/",
        len(expected),
        "missing",
        missing,
        flush=True,
    )
    assert len(expected) == 38 and not missing and not errors, (missing, errors)
    print("PASS widths 1440, 1024, 768, 390, 320 on selected pages; no page errors", flush=True)
    p.close()


if __name__ == "__main__":
    with instance() as (app, _), socket.socket() as sock, sync_playwright() as pw:
        sock.bind(("127.0.0.1", 0))
        server = uvicorn.Server(
            uvicorn.Config(
                attach_site(app, demo_mode=True), log_level="error", access_log=False
            )
        )
        th = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        th.start()
        try:
            for _ in range(160):
                if server.started:
                    break
                time.sleep(0.05)
            browser = pw.chromium.launch()
            exercise(browser, f"http://127.0.0.1:{sock.getsockname()[1]}/", app)
            browser.close()
        finally:
            server.should_exit = True
            th.join(10)
