"""Cross-check the submitted public-page batch without contacting Douban."""
from collections import Counter
from hashlib import sha256
from io import BytesIO
import json

from PIL import Image
from prepare import load_batch, OUT


def test_public_provenance(db):
    rows = load_batch()
    assert not any(w["synopsis"].endswith("...") for w in rows)
    details = json.loads((OUT / "details.json").read_text("utf8"))
    refs = {(d["kind"], d["subject_id"]): d["reference"] for d in details}
    assert len(refs) == len(details) == len(rows) == 100
    with db, db.cursor() as c:
        c.execute("""SELECT kind, subject_id, source_mode, source_url, source_score,
                     source_votes, synopsis, archive_metadata_url, archive_comments_url
                     FROM work""")
        actual = {(k, sid): rest for k, sid, *rest in c.fetchall()}
        assert set(actual) == set(refs)
        c.execute("SELECT count(*) FROM seed_gaps")
        assert c.fetchone() == (0,)
        c.execute("""SELECT count(*) FROM review_source_detail sd JOIN work w
                     ON w.id=sd.work_id WHERE sd.source_url=w.source_url||'comments/'""")
        assert c.fetchone() == (1200,)
    for w in rows:
        key = w["kind"], w["id"]
        url = f"https://{key[0]}.douban.com/subject/{key[1]}/"
        ref = refs[key]
        assert w["url"] == w["details_source"] == ref["data_url"] == url
        assert w["comments_source"] == url + "comments/"
        mode, link, score, votes, body, a, b = actual[key]
        assert mode == w["mode"] == "public_page" and link == url
        assert a is b is None
        assert (float(score), votes, body) == (w["score10"], w["votes"], w["synopsis"])
        if key[0] == "movie":
            assert (ref["score"], ref["votes"]) == (w["score10"], w["votes"])
            assert set(ref["film"]["genres"]) == set(w["tags"])
            assert any(r["date"].startswith(str(w["year"])) for r in ref["film"]["releases"])
            assert [p["name"] for p in ref["people"] if p["role"] == "director"] == w["creators"]


def test_all_public_endpoints(client):
    cards = client.get("works?limit=100").raise_for_status().json()["items"]
    assert len(cards) == 100
    source = {(w["kind"], w["id"]): w for w in load_batch()}
    assert {(c["kind"], c["subject_id"]) for c in cards} == set(source)
    for card in cards:
        key = card["kind"], card["subject_id"]
        w = source[key]
        path = f"works/{card['work_id']}"
        d = client.get(path).raise_for_status().json()
        assert d["source_mode"] == "public_page" and d["voters"] == 0
        assert d["mean_stars"] is None and d["total_reviews"] == 12
        assert d["title"] == w["title"] and set(d["tags"]) == set(w["tags"])
        assert len(d["reference"]["pct"]) == 5
        comments = client.get(path + "/reviews?origin=source").raise_for_status().json()
        assert comments["total"] == len(comments["items"]) == 12
        assert Counter((r["body"], r["source_stars"]) for r in comments["items"]) == Counter(
            (c["body"], c["stars"]) for c in w["comments"])
        assert all(r["nickname"] and r["source_published_at"] and r["source_useful"] >= 0
                   and r["author_id"] is None and r["likes"] == 0 for r in comments["items"])
        if key == ("movie", "1292365"):
            assert (d["reference"]["score"], d["reference"]["votes"]) == (9.3, 993556)


def test_all_cover_bytes(client, db):
    with db, db.cursor() as c:
        c.execute("SELECT work_id,content_sha256,width_px,height_px FROM cover_asset")
        images = c.fetchall()
    assert len({i[1] for i in images}) == len(images) == 100
    for wid, digest, width, height in images:
        r = client.get(f"works/{wid}/cover").raise_for_status()
        assert sha256(r.content).hexdigest() == digest
        with Image.open(BytesIO(r.content)) as img:
            img.load()
            assert img.size == (width, height)
            assert r.headers["content-type"] == Image.MIME[img.format]


def test_rank_before_rounding(client, db):
    # 82/18 and 73/16 both display 4.56. The smaller ID has the lower mean.
    with db, db.cursor() as c:
        c.execute("""INSERT INTO account(username,nickname,password_hash)
                     SELECT 'precision'||i,'校验'||i,'fixture' FROM generate_series(1,25) i
                     RETURNING id""")
        users = [x[0] for x in c.fetchall()]
        c.executemany("INSERT INTO rating(user_id,work_id,stars) VALUES(%s,%s,%s)",
                      [(u, 1, 5 if i < 10 else 4) for i, u in enumerate(users[:18])] +
                      [(u, 3, 5 if i < 9 else 4) for i, u in enumerate(users[:16])])
    page = client.get("rankings?kind=movie").json()["items"]
    assert [round(float(r["mean_stars"]), 2) for r in page] == [4.56, 4.56]
    assert [(r["work_id"], r["rank"]) for r in page] == [(3, 1), (1, 2)]

