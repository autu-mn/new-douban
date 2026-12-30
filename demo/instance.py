"""Only a new disposable local cluster. No project database configuration or DSN."""

from contextlib import closing, contextmanager
from pathlib import Path
import secrets
from random import Random
import sys

import psycopg2
from psycopg2.extras import execute_values

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts"), str(ROOT / "pilot")]
from verify_pg import sandbox
from prepare import load_batch
from import_batch import install, require
from enrich import migrate_and_load, read, DEST
from import_media import install_media
from setup_api import install_permissions, verify_permissions
from backend.accounts import hasher
from backend.main import create_app

NAMES = ["林溪", "陆遥", "孟夏", "阿照", "静禾", "江砚", "白露", "许帆"]
# Public classroom credential for demo0 only, never used by the project database.
DEMO_PASSWORD = "Linxi2026!"
# Indices are positions in the cast, not database identifiers.
NOTES = {
    "1292052": [
        (
            1,
            "第一次看只等着他越狱。重看时，最想多停一会儿的地方是那座慢慢有了书的图书馆。",
        ),
        (2, "屋顶喝啤酒那场戏里，安迪自己没喝。他在一旁笑的那几秒，我记了很多年。"),
        (3, "最喜欢瑞德的旁白。结尾那段海边的光，也像是从他的声音里慢慢亮起来的。"),
        (4, "老布在杂货店收银的那几分钟，比高墙和铁门更让我难过。"),
    ],
    "4913064": [
        (2, "开头有一片树荫，结尾还在那片树荫下。合上书时，我好像也陪福贵坐了一下午。"),
        (1, "重读时才留意到讲故事的人。那些插进来的问话，给读者也留了一点喘气的时间。"),
        (5, "读完小说再看电影，才发现两种结尾让我记住了不同的东西。"),
    ],
    "1292365": [
        (3, "皮影在几场戏里反复出现，每一次点亮幕布，家里的日子都已经变了。"),
        (6, "看完想把书再读一次，尤其想知道小说里那群孩子的后来。"),
    ],
    "1291841": [(5, "婚礼上的阳光越亮，书房里的谈话就越显得低沉。")],
    "2567698": [(7, "把一场危机写成一个需要不断重来的游戏，这个入口很妙。")],
    "1007305": [
        (4, "第二遍开始画人物关系，才发现很多看似闲笔的对话在很早以前就埋下了线索。")
    ],
}
FIXED = {
    "1292052": [5, 5, 4, 4, 4],
    "1292365": [5, 5, 5, 4, 4, 4, 4],
    "4913064": [5, 5, 5, 4, 4],
    "1291841": [5, 4, 4, 4, 4],
    "1307914": [4, 5, 4, 4, 4],
}


def seed_demo(db, password):
    with db, db.cursor() as c:
        c.execute(
            "SELECT current_database(),current_user,(SELECT count(*) FROM account)"
        )
        require(
            c.fetchone() == ("pr2_defense", "pr2_pilot", 0),
            "requires a fresh defense database",
        )
        c.execute("SELECT id,subject_id FROM work ORDER BY id")
        works = {s: i for i, s in c.fetchall()}
        require(
            len(works) == 100 and set(NOTES) <= works.keys(), "unexpected work sample"
        )
        people = []
        for n, name in enumerate(NAMES):
            c.execute(
                """INSERT INTO account(username,nickname,password_hash,created_at)
                         VALUES(%s,%s,%s,now()-interval '60 days') RETURNING id""",
                (f"demo{n}", name, hasher.hash(password if n == 0 else secrets.token_urlsafe(24))),
            )
            people.append(c.fetchone()[0])
        ratings = []
        # Vary the background vote counts while keeping the four-step rehearsal deterministic.
        sizes = iter([3, 6, 5, 7, 4] * 19)
        for s, w in works.items():
            if s in FIXED:
                values = FIXED[s]
            else:
                rng = Random("pr2-defense-" + s)
                size = next(sizes)
                values = rng.choices([1, 2, 3, 4, 5], weights=[1, 2, 5, 7, 4], k=size)
                while sum(values) * 5 > 19 * size:
                    values[values.index(max(values))] -= 1
            for i, stars in enumerate(values, 1):
                who = i if s in FIXED else 1 + (i + w) % 7
                ratings.append((people[who], w, stars, 1200 + w * 8 + i))
        execute_values(
            c,
            """INSERT INTO rating(user_id,work_id,stars,created_at,updated_at)
            SELECT uid,wid,stars,now()-age*interval '1 minute',now()-age*interval '1 minute'
            FROM (VALUES %s) t(uid,wid,stars,age)""",
            ratings,
        )
        marks = [
            (people[i], works[s], state)
            for i, s, state in [
                (0, "1292365", "done"),
                (0, "2567698", "wish"),
                (0, "1007305", "doing"),
                (1, "1292052", "done"),
                (2, "4913064", "done"),
                (3, "1307914", "wish"),
            ]
        ]
        execute_values(
            c, "INSERT INTO shelf_mark(user_id,work_id,state) VALUES %s", marks
        )
        for s, entries in NOTES.items():
            for n, (actor, body) in enumerate(entries):
                age = 10 + 23 * n + list(NOTES).index(s) * 90
                c.execute(
                    """INSERT INTO review(work_id,author_id,body,created_at,updated_at)
                          VALUES(%s,%s,%s,now()-%s*interval '1 minute',now()-%s*interval '1 minute')
                          RETURNING id""",
                    (works[s], people[actor], body, age, age),
                )
                rid = c.fetchone()[0]
                for i in range(1, 5 - n):
                    c.execute(
                        "INSERT INTO review_like VALUES (%s,%s)",
                        (rid, people[1 + (actor - 1 + i) % 7]),
                    )
        for a, b in [
            (0, 2),
            (2, 0),
            (1, 0),
            (3, 1),
            (4, 1),
            (1, 5),
            (5, 6),
            (6, 7),
            (7, 2),
        ]:
            c.execute(
                "INSERT INTO follow(follower_id,followed_id) VALUES (%s,%s)",
                (people[a], people[b]),
            )
        for kind, title, items in [
            (
                "movie",
                "银幕上的人生",
                [
                    ("1292365", "皮影与一家人的半生"),
                    ("1292052", "在高墙里找回时间"),
                    ("1291841", "一个家族的选择"),
                ],
            ),
            (
                "book",
                "从小说读起",
                [
                    ("4913064", "听福贵讲故事"),
                    ("1007305", "读大观园中人"),
                    ("2567698", "从一款游戏进入宇宙"),
                ],
            ),
        ]:
            c.execute(
                "INSERT INTO collection(owner_id,kind,name) VALUES (%s,%s,%s) RETURNING id",
                (people[0], kind, title),
            )
            lid = c.fetchone()[0]
            execute_values(
                c,
                "INSERT INTO collection_item(collection_id,work_id,note) VALUES %s",
                [(lid, works[s], note) for s, note in items],
            )
        c.execute(
            """SELECT (SELECT count(*) FROM account),(SELECT count(*) FROM rating),
           (SELECT count(*) FROM review WHERE author_id IS NOT NULL),(SELECT count(*) FROM review_like),
           (SELECT count(*) FROM follow),(SELECT count(*) FROM collection),(SELECT count(*) FROM collection_item),
           (SELECT count(*) FROM shelf_mark),(SELECT count(*) FROM review_source_detail)"""
        )
        counts = c.fetchone()
        print(
            "users ratings reviews likes follows lists entries marks source",
            counts,
            flush=True,
        )
        require(counts == (8, 502, 12, 38, 9, 2, 6, 6, 1200), "incorrect seed totals")


@contextmanager
def instance():
    rows = load_batch()
    with sandbox() as root:
        root.rollback()  # end the sandbox's read-only directory probe
        root.autocommit = True
        with root.cursor() as c:
            c.execute("CREATE DATABASE pr2_defense TEMPLATE template0 ENCODING 'UTF8'")
        root.autocommit = False
        settings = dict(
            host="127.0.0.1",
            port=root.info.port,
            dbname="pr2_defense",
            connect_timeout=5,
        )
        key = secrets.token_urlsafe(32)
        with closing(
            psycopg2.connect(**settings, user="pr2_pilot", password=root.info.password)
        ) as db:
            with db:
                install(db, rows)
            migrate_and_load(db, rows, read(DEST))
            require(install_media(db) == (1200, 100), "incomplete input")
            install_permissions(db, key)
            password = DEMO_PASSWORD
            seed_demo(db, password)

        def connect():
            return psycopg2.connect(**settings, user="pr2_api", password=key)

        with closing(connect()) as app_db:
            verify_permissions(app_db)
            with app_db, app_db.cursor() as c:
                c.execute("SET TRANSACTION READ ONLY")
                c.execute((ROOT / "demo/verify_rankings.sql").read_text("utf8"))
                metrics = c.fetchone()
                require(
                    metrics == (100, 100, 502, 2, 3, 7),
                    "aggregate check failed: " + str(metrics),
                )
                print(
                    "titles consistent votes rank min_voters max_voters",
                    metrics,
                    flush=True,
                )
        print(
            "Verified pr2_defense on a disposable local cluster, role pr2_api",
            flush=True,
        )
        yield create_app(connect), password
