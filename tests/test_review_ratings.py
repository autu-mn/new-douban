"""A review shows the live vote for exactly its author and work."""
def test_review_stars_are_current_and_do_not_multiply_rows(client, user):
    uid, author = user("writer")
    viewer_id, viewer = user("viewer")
    assert client.post(f"users/{uid}/follow", headers=viewer).status_code == 201
    for work in (1, 1, 2):
        assert client.post(f"works/{work}/reviews", headers=author, json={"body": "短评"}).status_code == 201
    assert client.post("works/1/reviews", headers=viewer, json={"body": "另一位作者"}).status_code == 201
    assert client.post("works/1/rating", headers=viewer, json={"stars": 2}).status_code == 201
    assert client.post("works/2/rating", headers=author, json={"stars": 3}).status_code == 201

    def check(value):
        data = client.get("works/1/reviews?origin=local").json()
        assert data["total"] == len(data["items"]) == 3
        for r in data["items"]:
            assert r["author_stars"] == (2 if r["author_id"] == viewer_id else value)
            assert r["source_stars"] is None
        mine = client.get("me/reviews", headers=author).json()
        assert mine["total"] == 3
        for r in mine["items"]:
            assert r["author_stars"] == (value if r["work_id"] == 1 else 3)
        feed = client.get("me/feed", headers=viewer).json()["items"]
        assert len([r for r in feed if r["event_type"] == "review"]) == 3
        for r in feed:
            if r["event_type"] == "review":
                assert r["stars"] is None
                assert r["author_stars"] == (value if r["work_id"] == 1 else 3)
            else:
                assert r["author_stars"] is None

    check(None)
    assert client.post("works/1/rating", headers=author, json={"stars": 5}).status_code == 201
    check(5)
    assert client.patch("works/1/rating", headers=author, json={"stars": 1}).status_code == 200
    check(1)
    assert client.delete("works/1/rating", headers=author).status_code == 204
    check(None)
    imported = client.get("works/1/reviews?origin=source", headers=viewer).json()["items"]
    assert len(imported) == 12
    assert all(x["author_stars"] is None and x["source_stars"] in range(1, 6) for x in imported)
