from hashlib import sha256
import pytest
from import_media import SOURCES, ART
from enrich import DEST

pytestmark=pytest.mark.skipif(not (SOURCES.exists() and DEST.exists()),reason="requires the local course overlay")


def test_source_votes_and_site_likes_are_independent(client,user):
    path="works/3/reviews?origin=source&sort=source_useful"
    anonymous=client.get(path)
    assert anonymous.status_code==200
    rows=anonymous.json()["items"]
    assert len(rows)==12 and all(x["author_id"] is None and x["nickname"] for x in rows)
    assert all(x["source_published_at"] and x["liked_by_me"] is None for x in rows)
    assert [x["source_useful"] for x in rows]==sorted((x["source_useful"] for x in rows),reverse=True)
    first=rows[0]
    like=f"reviews/{first['id']}/like"
    assert client.post(like).status_code==401 and client.delete(like).status_code==401
    _,a=user("user_one")
    _,b=user("user_two")
    assert client.post(like,headers=a).status_code==201
    assert client.post(like,headers=a).status_code==409
    for headers,expected in [(a,True),(b,False),({},None)]:
        entry=client.get(path,headers=headers).json()["items"][0]
        assert entry["likes"]==1 and entry["source_useful"]==first["source_useful"]
        assert entry["liked_by_me"] is expected
    assert client.delete(like,headers=b).status_code==404
    assert client.delete(like,headers=a).status_code==204
    assert client.get(path,headers=a).json()["items"][0]["likes"]==0
    assert client.get("works/3/reviews?sort=source_useful").status_code==422
    assert client.get(path,headers={"Authorization":"Bearer invalid"}).status_code==401


def test_local_names_and_identity(client,user):
    uid,h=user("local1")
    path="works/2/reviews"
    assert client.post(path,headers=h,json={"body":"仅用于临时库"}).status_code==201
    d=client.get(path+"?origin=local",headers=h).json()["items"][0]
    assert d["author_id"]==uid and d["nickname"]=="用户local1"
    assert d["source_useful"] is None and d["source_published_at"] is None
    assert d["published_at"] and d["liked_by_me"] is False
    assert client.post(f"reviews/{d['id']}/like",headers=h).status_code==422
    assert client.get(path+"?origin=source").json()["total"]==12


def test_binary_cover(client,db):
    for key in (2,3):
        url=client.get(f"works/{key}").json()["cover_path"]
        assert url==f"/api/v1/works/{key}/cover"
        image=client.get("http://testserver"+url)
        assert image.status_code==200 and image.headers["content-type"].startswith("image/")
        with db,db.cursor() as c:
            c.execute("SELECT content_sha256 FROM cover_asset WHERE work_id=%s",(key,))
            assert sha256(image.content).hexdigest()==c.fetchone()[0]
    assert client.get("works/99999/cover").status_code==404
