"""Clean project-mode UI on a disposable PostgreSQL instance, including a two-tab race."""

import socket
import threading
import time

import psycopg2
import uvicorn
from playwright.sync_api import expect, sync_playwright

from instance import (
    ROOT,
    sandbox,
    load_batch,
    install,
    migrate_and_load,
    read,
    DEST,
    install_media,
    install_permissions,
)
from backend.main import create_app
from backend.site import attach_site


def exercise(browser, url):
    errors = []

    def ready(page):
        page.wait_for_function(
            """() => document.body.getAttribute('aria-busy')==='false'
         && document.querySelector('main')?.getAttribute('aria-busy')==='false'"""
        )
        assert "页面暂时无法打开" not in page.locator("main").inner_text()
        assert not errors, errors

    def click(page, sel):
        page.locator(sel).first.click()
        ready(page)

    def open_tab(register):
        p = browser.new_page(viewport={"width": 390, "height": 900})
        p.set_default_timeout(10000)
        p.on("pageerror", lambda err: errors.append(str(err)))
        p.goto(url + "#work/3")
        ready(p)
        assert not p.locator("[data-act=demo]").count()
        if register:
            expect(p.locator(".ours")).to_contain_text("暂无评分")
            expect(p.locator(".tabs [aria-pressed=true]")).to_contain_text("豆瓣短评")
        click(p, "[data-act=login]")
        if register:
            click(p, "[data-act=register]")
            p.fill("[name=username]", "ui_book")
            p.fill("[name=nickname]", "一页")
            p.fill("[name=password]", "12345678test")
            click(p, "#register button.solid")
        p.fill("#login [name=username]", "ui_book")
        p.fill("#login [name=password]", "12345678test")
        click(p, "#login button.solid")
        expect(p.locator("#session")).to_contain_text("一页")
        return p

    a = open_tab(True)
    click(a, '[data-act=rate][data-key="4"]')
    expect(a.locator(".ours")).to_contain_text("4.00")
    click(a, "[data-act=mark][data-key=doing]")
    click(a, 'a[href="#me"]')
    expect(a.locator(".row")).to_contain_text("在看")
    click(a, "[data-act=unmark]")
    click(a, 'a[href*="tab=ratings"]')
    click(a, "[data-act=change]")
    click(a, '[data-act=newVote][data-key="3:2"]')
    expect(a.locator(".row")).to_contain_text("2 星")
    click(a, "[data-act=unrate]")
    click(a, 'nav a[href="#rank"]')
    expect(a.locator(".board")).to_contain_text("没有达到门槛")
    print(
        "PASS project entry, no demo shortcut, first and last vote, profile updates and empty ranking",
        flush=True,
    )

    click(a, 'a[href="#me"]')
    click(a, 'a[href*="tab=lists"]')
    click(a, "[data-act=newList]")
    a.fill("#createList [name=name]", "跨窗口测试")
    click(a, "#createList button")
    expect(a.locator("h1")).to_have_text("跨窗口测试")
    click(a, "[data-act=batch]")
    a.locator(".candidate label").first.click()
    a.locator(".candidate label").nth(1).click()
    a.locator(".candidate input[placeholder]").first.fill("第一项应回滚")
    b = open_tab(False)
    b.goto(a.url)
    expect(b.locator("h1")).to_have_text("跨窗口测试")
    ready(b)
    click(b, "[data-act=batch]")
    b.locator(".candidate label").nth(1).click()
    click(b, "#batch button")
    expect(b.locator(".row")).to_have_count(1)
    click(a, "#batch button")
    expect(a.locator("#problem")).to_contain_text("本批未添加")
    expect(a.locator(".candidate input[placeholder]").first).to_have_value("第一项应回滚")
    expect(a.locator(".candidate :checked")).to_have_count(2)
    a.screenshot(path=str(ROOT / "private/site/批量回滚.png"))
    b.reload()
    ready(b)
    expect(b.locator(".row")).to_have_count(1)
    expect(b.locator(".row")).to_contain_text("肖申克")
    assert not b.locator("[data-act=batch]").count()
    a.locator(".candidate label").nth(1).click()
    click(a, "#batch button")
    expect(a.locator(".row")).to_have_count(2)
    print(
        "PASS two windows, conflict on second item rolls back first, draft preserved and corrected retry",
        flush=True,
    )
    a.close()
    b.close()


if __name__ == "__main__":
    (ROOT / "private/site").mkdir(exist_ok=True)
    with sandbox() as db, socket.socket() as sock, sync_playwright() as pw:
        rows = load_batch()
        with db:
            install(db, rows)
        migrate_and_load(db, rows, read(DEST))
        install_media(db)
        install_permissions(db, db.info.password)

        def connect():
            return psycopg2.connect(db.dsn, user="pr2_api", password=db.info.password)

        sock.bind(("127.0.0.1", 0))
        app = attach_site(create_app(connect))
        server = uvicorn.Server(uvicorn.Config(app, log_level="error", access_log=False))
        th = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        th.start()
        try:
            for _ in range(160):
                if server.started:
                    break
                time.sleep(0.05)
            browser = pw.chromium.launch()
            exercise(browser, f"http://127.0.0.1:{sock.getsockname()[1]}/")
            browser.close()
        finally:
            server.should_exit = True
            th.join(10)
