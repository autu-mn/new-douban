from prepare import name_ok, load_batch
from collections import Counter


def test_sample_boundary():
    for name in ("已注销","[已注销]"," 已 注 销 ","（已註銷）","用户已注销","[deleted]",""):
        assert not name_ok(name)
    assert name_ok("豆友1484677") and name_ok("🍒")
    rows=load_batch()
    assert Counter(w["kind"] for w in rows)=={"book":50,"movie":50}
    for w in rows:
        assert len(w["comments"])==12
        assert all(1<=x["stars"]<=5 for x in w["comments"])


def test_live_ranking(client,user):
    _,a=user("rank_a")
    _,b=user("rank_b")
    path="works/3/rating"
    original=client.get("works/3").json()["reference"]
    def board(expected):
        d=client.get("rankings?kind=movie").json()
        actual=[(x["rank"],x["work_id"],x["mean_stars"],x["voters"]) for x in d["items"]]
        print("rank work_id mean voters",actual)
        assert actual==expected
        assert all(sum(x["star"+str(i)] for i in range(1,6))==x["voters"] for x in d["items"])
        assert client.get("works/3").json()["reference"]==original

    board([])
    assert client.post("works/1/rating",headers=a,json={"stars":4}).status_code==201
    assert client.post(path,headers=a,json={"stars":5}).status_code==201
    board([(1,3,5,1),(2,1,4,1)])
    assert client.post(path,headers=b,json={"stars":3}).status_code==201
    board([(1,3,4,2),(2,1,4,1)])
    assert client.patch(path,headers=b,json={"stars":1}).status_code==200
    board([(1,1,4,1),(2,3,3,2)])
    assert client.delete(path,headers=b).status_code==204
    board([(1,3,5,1),(2,1,4,1)])
    assert client.patch(path,headers=a,json={"stars":4}).status_code==200
    board([(1,1,4,1),(1,3,4,1)])
    assert client.delete(path,headers=a).status_code==204
    board([(1,1,4,1)])
    assert client.delete("works/1/rating",headers=a).status_code==204
    board([])
