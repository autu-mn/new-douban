from concurrent.futures import ThreadPoolExecutor
from threading import Barrier


def test_marks_and_auth(client, user):
    _, h = user("a")
    path = "works/1/mark"
    assert client.put(path, json={"state": "wish"}).status_code == 401
    assert client.put(path, json={"state": "other"}, headers=h).status_code == 422
    for value in ("wish", "doing", "done"):
        assert client.put(path, json={"state": value}, headers=h).status_code == 200
    result = client.get("me/marks", headers=h).json()
    assert result["total"] == 1 and result["items"][0]["state"] == "done"
    assert client.delete(path, headers=h).status_code == 204
    assert client.get("me", headers=h).json()["marks"] == 0
    assert client.post("works/9999/rating", json={"stars": 4}, headers=h).status_code == 404


def test_rating_lifecycle(client, user):
    _, a = user("a")
    _, b = user("b")

    def stats(n, mean, counts):
        d = client.get("works/1").json()
        assert (d["voters"], d["mean_stars"]) == (n, mean)
        assert [d["star" + str(i)] for i in range(1, 6)] == counts
        assert d["source_score"] == 9.3

    path = "works/1/rating"
    for stars in (0, 6, True, 3.5, "4"):
        assert client.post(path, headers=a, json={"stars": stars}).status_code == 422
    assert client.post(path, headers=a, json={"stars": 5, "user_id": 2}).status_code == 422
    assert client.post(path, headers=a, json={"stars": 5}).status_code == 201
    assert client.post(path, headers=a, json={"stars": 3}).status_code == 409
    assert client.patch(path, headers=b, json={"stars": 1}).status_code == 404
    assert client.post(path, headers=b, json={"stars": 3}).status_code == 201
    stats(2, 4, [0, 0, 1, 0, 1])
    assert client.patch(path, headers=a, json={"stars": 2}).status_code == 200
    stats(2, 2.5, [0, 1, 1, 0, 0])
    assert client.get("me/ratings", headers=a).json()["items"][0]["stars"] == 2
    assert client.post("works/2/rating", headers=b, json={"stars": 5}).status_code == 201
    assert [r["work_id"] for r in client.get("rankings").json()["items"]] == [2, 1]
    assert client.get("rankings?min_votes=2").json()["total"] == 1
    assert client.delete(path, headers=a).status_code == 204
    stats(1, 3, [0, 0, 1, 0, 0])
    assert client.delete(path, headers=b).status_code == 204
    stats(0, None, [0] * 5)


def test_review_access(client, user):
    _, a = user("a")
    _, b = user("b")
    path = "works/1/reviews"
    source = client.get(path).json()["items"][0]["id"]
    assert client.delete(f"reviews/{source}", headers=a).status_code == 403
    assert client.post(path, headers=a, json={"body": "　 "}).status_code == 422
    for text in ("短评一", "短评二"):
        r = client.post(path, headers=a, json={"body": text})
        assert r.status_code == 201
    url = "reviews/" + str(r.json()["id"])
    assert client.patch(url, headers=b, json={"body": "替换"}).status_code == 403
    assert client.delete(url, headers=b).status_code == 403
    assert client.patch(url, headers=a, json={"body": "更新"}).json()["body"] == "更新"
    assert client.get("me/reviews", headers=a).json()["total"] == 2
    assert client.delete(url, headers=a).status_code == 204
    assert client.get(path + "?origin=local").json()["total"] == 1
    assert client.get(path + "?origin=source").json()["total"] == 12


def test_two_http_requests_one_vote(client, user):
    _, h = user("race")
    barrier = Barrier(2)

    def submit(s):
        barrier.wait(timeout=5)
        return client.post("works/1/rating", json={"stars": s}, headers=h).status_code

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(submit, [2, 5])) == [201, 409]
    assert client.get("works/1").json()["voters"] == 1
