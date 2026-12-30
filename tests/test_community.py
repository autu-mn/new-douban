def test_list_atomicity(client, user, db):
    uid, a = user("alice")
    _, b = user("bob")
    data = {"name": "放映室", "description": "本周电影", "kind": "movie"}
    created = client.post("lists", json=data, headers=a)
    assert created.status_code == 201
    url = f"lists/{created.json()['id']}"
    movies = [{"work_id": 1, "note": "同名电影"}, {"work_id": 3}]
    for last, code in [(2, 422), (99999, 404), (1, 409)]:
        reply = client.post(
            url + "/items", headers=a, json={"items": [movies[0], {"work_id": last}]}
        )
        assert reply.status_code == code, reply.text
        assert client.get(url).json()["total"] == 0
    assert client.post(url + "/items", headers=b, json={"items": movies}).status_code == 403
    assert client.post(url + "/items", headers=a, json={"items": movies}).json()["added"] == 2
    assert client.get(url).json()["items"][0]["note"] == "同名电影"
    assert client.get(f"users/{uid}/lists").json() == client.get("me/lists", headers=a).json()
    assert client.delete(url + "/items/1", headers=b).status_code == 403
    assert client.delete(url + "/items/1", headers=a).status_code == 204
    assert client.delete(url, headers=b).status_code == 403
    assert client.delete(url, headers=a).status_code == 204
    assert client.get(url).status_code == 404
    with db, db.cursor() as c:
        c.execute("SELECT count(*) FROM collection_item")
        assert c.fetchone() == (0,)
    book = client.post("lists", json=dict(data, kind="book"), headers=a).json()
    assert (
        client.post(
            f"lists/{book['id']}/items", json={"items": [{"work_id": 2}]}, headers=a
        ).status_code
        == 201
    )


def test_likes(client, user, db):
    _, a = user("alice")
    _, b = user("bob")
    rid = client.post("works/1/reviews", headers=a, json={"body": "测试短评"}).json()["id"]
    url = f"reviews/{rid}/like"
    assert client.post(url, headers=a).status_code == 422
    assert client.post(url, headers=b).status_code == 201
    assert client.post(url, headers=b).status_code == 409
    item = client.get("works/1/reviews?sort=useful").json()["items"][0]
    assert item["id"] == rid and item["likes"] == 1
    assert client.delete(url, headers=b).status_code == 204
    assert client.get("me/reviews", headers=a).json()["items"][0]["likes"] == 0
    assert client.post(url, headers=b).status_code == 201
    assert client.delete(f"reviews/{rid}", headers=a).status_code == 204
    with db, db.cursor() as c:
        c.execute("SELECT count(*) FROM review_like")
        assert c.fetchone() == (0,)


def test_follow_and_feed(client, user):
    aid, a = user("alice")
    bid, b = user("bob")
    _, other = user("charlie")
    path = f"users/{bid}/follow"
    assert client.post(f"users/{aid}/follow", headers=a).status_code == 422
    assert client.post(path, headers=a).status_code == 201
    assert client.post(path, headers=a).status_code == 409
    assert client.get("me/following", headers=a).json()["items"][0]["id"] == bid
    assert client.get("me/followers", headers=b).json()["items"][0]["id"] == aid
    for h in (b, other):
        assert client.post("works/1/rating", headers=h, json={"stars": 3}).status_code == 201
        assert client.post("works/1/reviews", headers=h, json={"body": "动态"}).status_code == 201
    assert client.patch("works/1/rating", headers=b, json={"stars": 4}).status_code == 200
    feed = client.get("me/feed", headers=a).json()
    assert feed["total"] == 2 and all(r["actor_id"] == bid for r in feed["items"])
    assert [r["event_type"] for r in feed["items"]] == ["review", "rating"]
    assert feed["items"][1]["stars"] == 4
    assert client.delete(path, headers=a).status_code == 204
    assert client.get("me/feed", headers=a).json()["total"] == 0
