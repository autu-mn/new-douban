import pytest
from enrich import DEST

pytestmark = pytest.mark.skipif(not DEST.exists(),reason="no local supplemental metadata")


def test_details(client):
    r = client.get("works",params={"q":"肖申克"}).json()["items"][0]
    assert r["cover_url"].endswith("/p2936346968.webp")
    d = client.get(f"works/{r['work_id']}").json()
    ref = d["reference"]
    assert ref["score"] == r["reference_score"] == 9.7 and d["mean_stars"] is None
    assert ref["film"]["runtime_minutes"] == 142 and ref["book"] is None
    assert [x["name"] for x in ref["people"] if x["role"]=="actor"][:2] == ["蒂姆·罗宾斯","摩根·弗里曼"]
    assert len(ref["pct"])==5 and d["voters"]==0 and d["total_reviews"]==12
    assert ref["film"]["releases"][0]=={"date":"2026-08-28","market":"中国大陆"}
    b = client.get("works/2").json()["reference"]
    assert b["film"] is None and b["book"]["pages"]==191 and b["book"]["binding"]=="平装"
    assert b["book"]["price_cny"]==28 and "中文版自序" in b["book"]["contents"]


def test_credit_filter_and_review_counts(client):
    for name, title in [("摩根·弗里曼","肖申克"),("弗兰克·德拉邦特","肖申克"),("文燚","小狗钱钱")]:
        hits = client.get("works",params={"q":title,"credit":name}).json()
        assert hits["total"]==1
        assert hits["items"][0]["total_reviews"]==12
    a=client.get("works/24").json()["reference"]["film"]
    assert any(x["market"]=="英国" for x in a["releases"])
    assert client.get("works/4").json()["reference"]["film"]["versions"]==["103分钟"]
